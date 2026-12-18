// SPDX-License-Identifier: GPL-2.0-only
/*
 * Standalone diagnostic for the 64-bit Android Trusty IPC ABI. Only send
 * DeviceGetHardwareInfo. Do not run HAL initialization or touch a key.
 * Wire references and scope are in docs/handheld.md.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <poll.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

#define TIPC_IOC_CONNECT _IOW('r', 0x80, char *)
#define IPC_DEVICE "/dev/trusty-ipc-dev0"
#define IPC_SERVICE "com.android.trusty.keymint"
#define QUERY_TIMEOUT_MS 2000

_Static_assert(sizeof(void *) == 8, "requires a 64-bit Trusty client");

struct info {
	uint32_t version;
	bool timestamp_required;
};

/* Accept only the short definite-length unsigned integers and text fields
 * used in the hardware-info response. Never copy names into the log.
 */
static bool field(const uint8_t **pos, const uint8_t *end, uint8_t type,
		  uint32_t *value)
{
	if (*pos == end || (**pos & 0xe0) != type)
		return false;
	unsigned int n = *(*pos)++ & 31;
	if (n < 24) {
		*value = n;
		return true;
	}
	if (n > 26)
		return false;
	unsigned int bytes = 1u << (n - 24);
	if ((size_t)(end - *pos) < bytes)
		return false;
	*value = 0;
	for (unsigned int i = 0; i < bytes; i++)
		*value = (*value << 8) | *(*pos)++;
	return *value >= (bytes == 1 ? 24u : bytes == 2 ? 256u : 65536u);
}

static bool decode(const uint8_t *buf, size_t len, struct info *out)
{
	/* Last TIPC fragment, then CBOR [0, [[0x11, [[version, level,
	 * implementation, author, timestamp_required]]]]].
	 */
	static const uint8_t header[] = { 0, 0x82, 0, 0x81, 0x82, 0x11, 0x81, 0x85 };
	uint32_t version;

	if (len < sizeof(header) || memcmp(buf, header, sizeof(header)))
		return false;
	const uint8_t *p = buf + sizeof(header), *end = buf + len;
	if (!field(&p, end, 0, &version) || !version || version > INT32_MAX)
		return false;
	if (p == end || *p++ != 1) /* SecurityLevel::TrustedEnvironment */
		return false;
	for (unsigned int i = 0; i < 2; i++) {
		uint32_t size;

		if (!field(&p, end, 0x60, &size) || !size || size > 128 ||
		    size > (size_t)(end - p))
			return false;
		for (uint32_t j = 0; j < size; j++)
			if (p[j] < 0x20 || p[j] > 0x7e)
				return false;
		p += size;
	}
	if (end - p != 1 || (*p != 0xf4 && *p != 0xf5))
		return false;
	*out = (struct info){ version, *p == 0xf5 };
	return true;
}

static int query(int fd, int timeout_ms, struct info *out)
{
	/* PerformOpReq::DeviceGetHardwareInfo([0x11, []]). */
	static const uint8_t request[] = { 0x82, 0x11, 0x80 };
	uint8_t reply[4096];
	struct pollfd pollfd = { .fd = fd, .events = POLLIN };

	if (write(fd, request, sizeof(request)) != (ssize_t)sizeof(request))
		return -EIO;
	int ready = poll(&pollfd, 1, timeout_ms);
	if (!ready)
		return -ETIMEDOUT;
	if (ready < 0 || pollfd.revents != POLLIN)
		return -EIO;
	ssize_t got = read(fd, reply, sizeof(reply));
	if (got <= 0)
		return -EIO;
	return decode(reply, (size_t)got, out) ? 0 : -EPROTO;
}

int main(int argc, char **argv)
{
	struct stat st;
	struct info info;

	if (argc != 2 || strcmp(argv[1], "--get-hardware-info")) {
		fputs("usage: shiba-keymint-info --get-hardware-info\n", stderr);
		return 2;
	}
	/* Bound connect and blocking driver operations, in addition to poll. */
	alarm(10);
	int fd = open(IPC_DEVICE, O_CLOEXEC | O_RDWR | O_NOFOLLOW);
	if (fd < 0) {
		perror(IPC_DEVICE);
		return 1;
	}
	if (fstat(fd, &st) || !S_ISCHR(st.st_mode)) {
		fputs("Trusty IPC device unavailable\n", stderr);
		close(fd);
		return 1;
	}
	if (ioctl(fd, TIPC_IOC_CONNECT, IPC_SERVICE)) {
		perror("Trusty KeyMint service unavailable");
		close(fd);
		return 1;
	}
	int rc = query(fd, QUERY_TIMEOUT_MS, &info);
	close(fd);
	alarm(0);
	if (rc) {
		fprintf(stderr, "No verified TEE hardware-info reply (%s)\n", strerror(-rc));
		return 1;
	}
	printf("keymint_version=%" PRIu32 " reported_level=tee timestamp_required=%s\n",
	       info.version, info.timestamp_required ? "yes" : "no");
	return 0;
}
