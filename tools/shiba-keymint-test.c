// SPDX-License-Identifier: GPL-2.0-only
/* Disposable Shiba diagnostic only. No HAL provisioning or physical volumes. */
#include "shiba-keymint-wire.h"
static const byte message[] = "Shiba AES-GCM disposable test v1";
_Static_assert(sizeof(message) - 1 == TEXT, "fixed public test input");

static bool generate_discard(int fd)
{
	struct envelope e = { 0 };
	bool ok = create(fd, &e);
	explicit_bzero(&e, sizeof(e));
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
