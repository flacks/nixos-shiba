// SPDX-License-Identifier: GPL-2.0-only
/* Host socket only. Reuse the diagnostic clients and the kernel packet policy. */
#define main info_main
#include "../../tools/shiba-keymint-info.c"
#undef main
#define main disposable_main
#include "../../tools/shiba-keymint-test.c"
#undef main
#include <assert.h>
#include <sys/socket.h>

typedef uint8_t u8;
#include "shiba-keymint-test.h"
static struct shiba_km_test filter;

ssize_t __wrap_write(int fd, const void *data, size_t size)
{
	static const byte info[] = { 0x82, 0x11, 0x80 };

	assert(fd == STDIN_FILENO && size <= KM_TEST_MAX);
	if (size != sizeof(info) || memcmp(info, data, size))
		assert(km_test_allow(&filter, data, size));
	return send(fd, data, size, 0);
}

ssize_t __wrap_read(int fd, void *data, size_t size)
{
	assert(fd == STDIN_FILENO);
	ssize_t n = recv(fd, data, size, 0);

	assert(n > 0);
	km_test_reply(&filter, data, n);
	return n;
}

int main(int argc, char **argv)
{
	struct info hw;
	struct envelope e = { 0 };
	struct packet m;
	struct cursor reply;
	unsigned int versions;
	int fd = STDIN_FILENO;

	assert(argc == 2);
	assert(!query(fd, QUERY_TIMEOUT_MS, &hw) && hw.version == 3);
	assert(generate_request(&m));
	if (!strcmp(argv[1], "no-boot")) {
		assert(exchange(fd, &m, GENERATE, &reply, -85)); /* HARDWARE_NOT_YET_AVAILABLE */
	} else if (!strcmp(argv[1], "storage-error")) {
		assert(exchange(fd, &m, GENERATE, &reply, -49)); /* SECURE_HW_COMMUNICATION_FAILED */
	} else {
		assert(exchange(fd, &m, GENERATE, &reply, 0));
		assert(generated(&reply, &e, &versions));
		assert(!strcmp(argv[1], "boot-only") || !strcmp(argv[1], "with-hal") ||
		       !strcmp(argv[1], "read-error"));
		assert(versions == (!strcmp(argv[1], "with-hal") ? 15u : 8u));
		assert(crypt_test(fd, &e, true, false));
		/* The host replaces the TA after the first Finish. */
		if (!strcmp(argv[1], "read-error")) {
			assert(begin_request(&m, &e, false));
			assert(exchange(fd, &m, BEGIN, &reply, -49));
		} else {
			assert(verify(fd, &e));
		}
	}
	assert(!query(fd, QUERY_TIMEOUT_MS, &hw) && hw.version == 3);
	return 0;
}
