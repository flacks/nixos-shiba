// SPDX-License-Identifier: GPL-2.0-only
/* Disposable Shiba diagnostic only. No HAL provisioning or physical volumes. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/sysmacros.h>
#include <unistd.h>

#define CHECK(expr) do { if (!(expr)) return false; } while (0)
#define TIPC_IOC_CONNECT _IOW('r', 0x80, char *)
#define IPC_SERVICE "com.android.trusty.keymint"
#define IPC_DEVICE "/dev/trusty-ipc-dev0"
#ifndef REPLY_TIMEOUT_MS
#define REPLY_TIMEOUT_MS 12000
#endif

_Static_assert(sizeof(void *) == 8, "64-bit Trusty IPC required");
typedef uint8_t byte;
static const byte application[] = "shiba-disposable-v1";
static const byte message[] = "Shiba AES-GCM disposable test v1";
static const byte magic[] = "SHIBAG01";
enum { TEXT = 32, TAG = 16, NONCE = 12, MAX_BLOB = 1024, MIN_BLOB = 24 };
_Static_assert(sizeof(message) - 1 == TEXT, "fixed public test input");

/* Android system/keymint wire/src/{types,keymint}.rs. */
enum operation { GENERATE = 0x13, BEGIN = 0x1a, FINISH = 0x33 };
enum param {
	PURPOSE = 536870913, ALGORITHM = 268435458, KEY_SIZE = 805306371,
	BLOCK_MODE = 536870916, PADDING = 536870918, MIN_MAC = 805306376,
	NO_AUTH = 1879048695, APP_ID = -1879047591, IV = -1879047191,
	MAC_BITS = 805307371, ORIGIN = 268436158, OS_VERSION = 805307073,
	OS_PATCH = 805307074, VENDOR_PATCH = 805307086, BOOT_PATCH = 805307087,
};

struct envelope {
	byte nonce[NONCE], ciphertext[TEXT + TAG], blob[MAX_BLOB];
	size_t size;
};

struct packet {
	byte data[4096];
	size_t n;
};

struct cursor {
	const byte *p;
	size_t left;
};

/* Only definite lengths and canonical signed integers are needed. */
static bool put(struct packet *m, const void *data, size_t n)
{
	CHECK(n <= sizeof(m->data) - m->n);
	memcpy(m->data + m->n, data, n);
	m->n += n;
	return true;
}

static bool octet(struct packet *m, byte x)
{
	return put(m, &x, 1);
}

static bool head(struct packet *m, byte kind, uint64_t n)
{
	if (n < 24)
		return octet(m, kind | n);
	unsigned int i = n <= UINT8_MAX ? 0 : n <= UINT16_MAX ? 1 : n <= UINT32_MAX ? 2 : 3;
	CHECK(octet(m, kind | (24 + i)));
	for (unsigned int j = 1u << i; j; j--)
		CHECK(octet(m, n >> ((j - 1) * 8)));
	return true;
}

static bool integer(struct packet *m, int64_t n)
{
	return n < 0 ? head(m, 0x20, -(n + 1)) : head(m, 0, n);
}

static bool bytes(struct packet *m, const byte *p, size_t n)
{
	return head(m, 0x40, n) && put(m, p, n);
}

static bool tag(struct packet *m, int32_t id)
{
	return octet(m, 0x82) && integer(m, id);
}

static bool param(struct packet *m, int32_t id, int value)
{
	return tag(m, id) && integer(m, value);
}

static bool app_id(struct packet *m)
{
	return tag(m, APP_ID) && bytes(m, application, sizeof(application) - 1);
}

static bool start(struct packet *m, enum operation op, byte fields)
{
	m->n = 0;
	return octet(m, 0x82) && integer(m, op) && octet(m, 0x80 + fields);
}

static bool generate_request(struct packet *m)
{
	return start(m, GENERATE, 2) && octet(m, 0x89) &&
		param(m, PURPOSE, 0) && param(m, PURPOSE, 1) &&
		param(m, ALGORITHM, 32) && param(m, KEY_SIZE, 256) &&
		param(m, BLOCK_MODE, 32) && param(m, PADDING, 1) &&
		param(m, MIN_MAC, 128) && tag(m, NO_AUTH) && octet(m, 0xf5) &&
		app_id(m) && octet(m, 0x80);
}

static bool begin_request(struct packet *m, const struct envelope *e, bool encrypt)
{
	CHECK(e->size >= MIN_BLOB && e->size <= MAX_BLOB);
	CHECK(start(m, BEGIN, 4) && integer(m, encrypt ? 0 : 1) &&
	      bytes(m, e->blob, e->size) && octet(m, encrypt ? 0x84 : 0x85) &&
	      param(m, BLOCK_MODE, 32) && param(m, PADDING, 1) &&
	      param(m, MAC_BITS, 128) && app_id(m));
	if (!encrypt)
		CHECK(tag(m, IV) && bytes(m, e->nonce, NONCE));
	return octet(m, 0x80);
}

static bool finish_request(struct packet *m, const struct envelope *e, bool encrypt,
			   int64_t handle, const byte plain[TEXT])
{
	CHECK(start(m, FINISH, 6) && integer(m, handle) && octet(m, 0x81));
	CHECK(encrypt ? bytes(m, plain, TEXT) : bytes(m, e->ciphertext, TEXT + TAG));
	for (int i = 0; i < 4; i++)
		CHECK(octet(m, 0x80));
	return true;
}

static bool take(struct cursor *c, byte x)
{
	CHECK(c->left && *c->p == x);
	c->p++;
	c->left--;
	return true;
}

static bool value(struct cursor *c, byte kind, uint64_t *out)
{
	CHECK(c->left && (*c->p & 0xe0) == kind);
	unsigned int ai = *c->p++ & 31;
	c->left--;
	if (ai < 24) {
		*out = ai;
		return true;
	}
	CHECK(ai <= 27);
	unsigned int n = 1u << (ai - 24);
	CHECK(c->left >= n);
	c->left -= n;
	uint64_t v = 0;
	for (unsigned int i = 0; i < n; i++)
		v = (v << 8) | *c->p++;
	CHECK(v >= (n == 1 ? 24 : UINT64_C(1) << (n * 4)));
	*out = v;
	return true;
}

static bool number(struct cursor *c, int64_t *out)
{
	uint64_t n;
	CHECK(c->left && *c->p < 0x40);
	bool neg = *c->p >= 0x20;
	CHECK(value(c, neg ? 0x20 : 0, &n) && n <= INT64_MAX);
	*out = neg ? -1 - (int64_t)n : (int64_t)n;
	return true;
}

static bool expect(struct cursor *c, int64_t want)
{
	int64_t n;
	return number(c, &n) && n == want;
}

static bool read_bytes(struct cursor *c, byte *p, size_t min, size_t max, size_t *size)
{
	uint64_t n;
	CHECK(value(c, 0x40, &n) && n >= min && n <= max && n <= c->left);
	memcpy(p, c->p, n);
	c->p += n;
	c->left -= n;
	if (size)
		*size = n;
	return true;
}

static bool response(struct cursor *c, enum operation op, int *status)
{
	int64_t n;
	CHECK(take(c, 0) && take(c, 0x82) && number(c, &n) && n >= INT32_MIN && n <= 0);
	*status = n;
	if (n)
		return take(c, 0x80) && !c->left;
	return take(c, 0x81) && take(c, 0x82) && expect(c, op) && take(c, 0x81);
}

/* Check the TEE characteristics and report only which version tags exist. */
static bool generated(struct cursor *c, struct envelope *e, unsigned int *versions)
{
	uint64_t lists, count;
	unsigned int flags = 0;

	CHECK(take(c, 0x83) && read_bytes(c, e->blob, MIN_BLOB, MAX_BLOB, &e->size));
	CHECK(value(c, 0x80, &lists) && lists >= 1 && lists <= 2);
	*versions = 0;
	for (unsigned int j = 0; j < lists; j++) {
		int64_t level;
		CHECK(take(c, 0x82) && number(c, &level) && (level == 1 || level == 100 || level == 0));
		CHECK(value(c, 0x80, &count) && count <= 32);
		for (unsigned int k = 0; k < count; k++) {
			int64_t id, n;
			CHECK(take(c, 0x82) && number(c, &id));
			if (id == NO_AUTH) {
				CHECK(take(c, 0xf5));
				if (level == 1)
					flags |= 256;
				continue;
			}
			CHECK(number(c, &n) && n >= 0);
			if (level != 1)
				continue;
			switch (id) {
			case PURPOSE: CHECK(n <= 1); flags |= 1u << n; break;
			case ALGORITHM: CHECK(n == 32); flags |= 4; break;
			case KEY_SIZE: CHECK(n == 256); flags |= 8; break;
			case BLOCK_MODE: CHECK(n == 32); flags |= 16; break;
			case PADDING: CHECK(n == 1); flags |= 32; break;
			case MIN_MAC: CHECK(n == 128); flags |= 64; break;
			case ORIGIN: CHECK(!n); flags |= 128; break;
			case OS_VERSION: *versions |= 1; break;
			case OS_PATCH: *versions |= 2; break;
			case VENDOR_PATCH: *versions |= 4; break;
			case BOOT_PATCH: *versions |= 8; break;
			default: return false;
			}
		}
	}
	return flags == 511 && take(c, 0x80) && !c->left;
}

static bool begun(struct cursor *c, struct envelope *e, bool encrypt, int64_t *handle)
{
	int64_t challenge;
	CHECK(take(c, 0x83) && number(c, &challenge));
	if (encrypt) {
		CHECK(take(c, 0x81) && take(c, 0x82) && expect(c, IV));
		CHECK(read_bytes(c, e->nonce, NONCE, NONCE, NULL));
	} else {
		CHECK(take(c, 0x80));
	}
	return number(c, handle) && !c->left;
}

/* Keep the request, response and operation handle in process memory only. */
static bool exchange(int fd, struct packet *m, enum operation op, struct cursor *c, int expected)
{
	struct pollfd pfd = { .fd = fd, .events = POLLIN };
	int status;
	if (write(fd, m->data, m->n) != (ssize_t)m->n) {
		perror("Trusty write");
		return false;
	}
	int ready = poll(&pfd, 1, REPLY_TIMEOUT_MS);
	if (ready != 1 || pfd.revents != POLLIN) {
		fprintf(stderr, "KeyMint op=%#x %s events=%#x\n", op,
			ready == 0 ? "reply timeout" : "poll failure", (unsigned int)pfd.revents);
		return false;
	}
	ssize_t n = read(fd, m->data, sizeof(m->data));
	if (n <= 0) {
		fprintf(stderr, "KeyMint op=%#x empty or unreadable response\n", op);
		return false;
	}
	*c = (struct cursor){ m->data, (size_t)n };
	if (!response(c, op, &status)) {
		fprintf(stderr, "KeyMint op=%#x invalid response framing\n", op);
		return false;
	}
	if (status != expected) {
		fprintf(stderr, "KeyMint op=%#x status=%d expected=%d\n", op, status, expected);
		return false;
	}
	return true;
}

static bool create(int fd, struct envelope *e)
{
	struct packet m;
	struct cursor c;
	unsigned int versions;
	CHECK(generate_request(&m) && exchange(fd, &m, GENERATE, &c, 0));
	if (!generated(&c, e, &versions)) {
		fputs("KeyMint generation reply failed authorization or format checks\n", stderr);
		return false;
	}
	printf("TEE AES-256-GCM generated. Version tags os=%u patch=%u vendor=%u boot=%u\n",
	       versions & 1, (versions >> 1) & 1, (versions >> 2) & 1, (versions >> 3) & 1);
	return true;
}

static bool generate_discard(int fd)
{
	struct envelope e = { 0 };
	bool ok = create(fd, &e);
	explicit_bzero(&e, sizeof(e));
	return ok;
}

static bool transfer(int fd, struct envelope *e, bool encrypt, bool damaged, byte plain[TEXT])
{
	struct packet m;
	struct cursor c;
	int64_t handle;
	CHECK(begin_request(&m, e, encrypt) && exchange(fd, &m, BEGIN, &c, 0));
	CHECK(begun(&c, e, encrypt, &handle));
	bool ok = finish_request(&m, e, encrypt, handle, plain) &&
		  exchange(fd, &m, FINISH, &c, damaged ? -30 : 0);
	if (ok && !damaged)
		ok = read_bytes(&c, encrypt ? e->ciphertext : plain, encrypt ? TEXT + TAG : TEXT,
				encrypt ? TEXT + TAG : TEXT, NULL) && !c.left;
	explicit_bzero(&m, sizeof(m));
	return ok;
}

static bool crypt_test(int fd, struct envelope *e, bool encrypt, bool damaged)
{
	byte plain[TEXT];
	memcpy(plain, message, TEXT);
	return transfer(fd, e, encrypt, damaged, plain) &&
	       (encrypt || damaged || !memcmp(plain, message, TEXT));
}

static bool verify(int fd, struct envelope *e)
{
	CHECK(crypt_test(fd, e, false, false));
	puts("Recovered the fixed 32-byte test message");
	e->ciphertext[TEXT + TAG - 1] ^= 1;
	bool rejected = crypt_test(fd, e, false, true);
	e->ciphertext[TEXT + TAG - 1] ^= 1;
	CHECK(rejected);
	puts("Modified tag rejected with VERIFICATION_FAILED");
	return true;
}

static bool store(const char *path, const struct envelope *e)
{
	struct packet m = { .n = 0 };
	CHECK(e->size >= MIN_BLOB && e->size <= MAX_BLOB);
	CHECK(put(&m, magic, sizeof(magic) - 1) && put(&m, e->nonce, NONCE) &&
	      put(&m, e->ciphertext, TEXT + TAG) && put(&m, e->blob, e->size));
	int fd = open(path, O_CLOEXEC | O_NOFOLLOW | O_WRONLY | O_CREAT | O_EXCL, 0600);
	CHECK(fd >= 0);
	bool ok = write(fd, m.data, m.n) == (ssize_t)m.n;
	return close(fd) == 0 && ok;
}

static bool load(const char *path, struct envelope *e)
{
	struct stat st;
	enum { HEADER = sizeof(magic) - 1 + NONCE + TEXT + TAG };
	byte buf[HEADER + MAX_BLOB + 1];
	int fd = open(path, O_CLOEXEC | O_NOFOLLOW | O_RDONLY | O_NONBLOCK);
	CHECK(fd >= 0);
	bool ok = !fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_nlink == 1 &&
		st.st_uid == geteuid() && !(st.st_mode & 077) &&
		st.st_size >= HEADER + MIN_BLOB && st.st_size <= HEADER + MAX_BLOB &&
		read(fd, buf, sizeof(buf)) == st.st_size;
	CHECK(!close(fd) && ok && !memcmp(buf, magic, sizeof(magic) - 1));
	e->size = st.st_size - HEADER;
	memcpy(e->nonce, buf + sizeof(magic) - 1, NONCE);
	memcpy(e->ciphertext, buf + HEADER - TEXT - TAG, TEXT + TAG);
	memcpy(e->blob, buf + HEADER, e->size);
	return true;
}

#define RAM_DIR "/run/shiba-km-ram"
#define RAM_LOOP "/dev/loop0"
#define RAM_NAME "shiba-km-ram"
#define RAM_CHANNEL 8

/* The test harness owns a fresh private tmpfs directory and the only
 * connection. Recheck the loop identity before each cryptsetup exec.
 */
static bool ram_device(void)
{
	struct stat st;
	struct statfs fs;
	char path[128];
	CHECK(!lstat(RAM_DIR, &st) && S_ISDIR(st.st_mode) && !st.st_uid &&
	      (st.st_mode & 0777) == 0700);
	CHECK(!statfs(RAM_DIR, &fs) && fs.f_type == 0x01021994); /* TMPFS_MAGIC */
	CHECK(!lstat(RAM_DIR "/backing.luks", &st) && S_ISREG(st.st_mode) &&
	      !st.st_uid && st.st_nlink == 1 && (st.st_mode & 0777) == 0600 &&
	      st.st_size == 67108864);
	CHECK(!lstat(RAM_LOOP, &st) && S_ISBLK(st.st_mode) && st.st_rdev == makedev(7, 0));
	CHECK(lstat("/dev/mapper/mobile-root", &st) && errno == ENOENT);
	CHECK(lstat("/dev/mapper/" RAM_NAME, &st) && errno == ENOENT);
	int fd = open("/sys/block/loop0/loop/backing_file", O_RDONLY | O_CLOEXEC);
	CHECK(fd >= 0);
	ssize_t n = read(fd, path, sizeof(path));
	close(fd);
	static const char backing[] = RAM_DIR "/backing.luks\n";
	return n == sizeof(backing) - 1 && !memcmp(path, backing, n);
}

static bool ram_exchange(int fd, struct envelope *e, byte input[TEXT], bool enroll)
{
	if (enroll)
		return getrandom(input, TEXT, 0) == TEXT && create(fd, e) &&
		       transfer(fd, e, true, false, input);
	return transfer(fd, e, false, false, input);
}

/* Pass the complete binary input directly to cryptsetup. No caller-supplied
 * destination, stdout key stream, key argument or plaintext key file.
 */
static bool ram_stdin(byte input[TEXT])
{
	int fds[2];
	CHECK(!pipe(fds));
	bool ok = write(fds[1], input, TEXT) == TEXT;
	close(fds[1]);
	if (ok)
		ok = dup2(fds[0], STDIN_FILENO) == STDIN_FILENO;
	if (fds[0] != STDIN_FILENO)
		close(fds[0]);
	return ok;
}

static int ram_client(bool enroll, bool fresh_channel)
{
	struct envelope e = { 0 };
	struct stat st, dev;
	byte input[TEXT] = { 0 };
	alarm(25);
	if (!ram_device() || stat(IPC_DEVICE, &dev) || fstat(RAM_CHANNEL, &st) ||
	    !S_ISCHR(st.st_mode) || st.st_rdev != dev.st_rdev)
		return 1;
	if (!enroll && !load(RAM_DIR "/envelope", &e))
		return 1;
	if (fresh_channel && ioctl(RAM_CHANNEL, TIPC_IOC_CONNECT, IPC_SERVICE))
		return 1;

	bool ok = ram_exchange(RAM_CHANNEL, &e, input, enroll);
	close(RAM_CHANNEL);
	if (ok && enroll) {
		ok = store(RAM_DIR "/envelope", &e);
		e.ciphertext[TEXT + TAG - 1] ^= 1;
		ok = ok && store(RAM_DIR "/altered", &e);
	}
	explicit_bzero(&e, sizeof(e));
	ok = ok && ram_device() && ram_stdin(input);
	explicit_bzero(input, sizeof(input));
	if (!ok)
		return 1;
	if (enroll)
		execlp("cryptsetup", "cryptsetup", "luksAddKey", "--batch-mode",
		       "--pbkdf", "argon2id", "--pbkdf-memory", "32768",
		       "--pbkdf-parallel", "1", "--pbkdf-force-iterations", "4",
		       "--key-file", RAM_DIR "/recovery", "--new-key-slot", "1",
		       RAM_LOOP, "-", (char *)NULL);
	else
		execlp("cryptsetup", "cryptsetup", "open", "--type", "luks2",
		       "--key-slot", "1", "--key-file", "-", RAM_LOOP, RAM_NAME, (char *)NULL);
	return 1;
}

int main(int argc, char **argv)
{
	struct envelope e = { 0 };
	struct stat st;
	bool generate_only = argc == 2 && !strcmp(argv[1], "--generate-only");
	if (argc == 2 && !strcmp(argv[1], "--ram-enroll"))
		return ram_client(true, true);
	if (argc == 4 && !strcmp(argv[2], RAM_LOOP) && !strcmp(argv[3], RAM_NAME)) {
		if (!strcmp(argv[1], "--ram-open"))
			return ram_client(false, false);
		if (!strcmp(argv[1], "--ram-reopen"))
			return ram_client(false, true);
	}
	if (!generate_only && (argc != 3 || (strcmp(argv[1], "--create") && strcmp(argv[1], "--check")))) {
		fputs("usage: shiba-keymint-test --generate-only | --create|--check PRIVATE_TEST_FILE\n", stderr);
		return 2;
	}
	bool fresh = !strcmp(argv[1], "--create");
	alarm(25);
	if (!generate_only && (fresh ? (!lstat(argv[2], &st) || errno != ENOENT) : !load(argv[2], &e))) {
		fputs("Refusing existing output or invalid test file\n", stderr);
		return 1;
	}
	int fd = open(IPC_DEVICE, O_CLOEXEC | O_RDWR | O_NOFOLLOW);
	if (fd < 0 || fstat(fd, &st) || !S_ISCHR(st.st_mode)) {
		fputs("Diagnostic Trusty channel unavailable\n", stderr);
		return 1;
	}
	if (ioctl(fd, TIPC_IOC_CONNECT, IPC_SERVICE)) {
		perror("Trusty connect");
		close(fd);
		return 1;
	}
	setvbuf(stdout, NULL, _IOLBF, 0);
	if (generate_only) {
		bool ok = generate_discard(fd);
		close(fd);
		return ok ? 0 : 1;
	}
	const char *step = "generate";
	if (fresh) {
		if (!create(fd, &e))
			goto fail;
		step = "encrypt";
		if (!crypt_test(fd, &e, true, false))
			goto fail;
	}
	step = "verify";
	if (!verify(fd, &e))
		goto fail;
	close(fd);
	step = "save";
	if (fresh && !store(argv[2], &e))
		goto fail;
	return 0;
fail:
	fprintf(stderr, "Disposable test stopped at %s\n", step);
	return 1;
}
