// SPDX-License-Identifier: GPL-2.0-only
/* Development USB boots only. The kernel admits this application's wire
 * requests in place of the disposable client. No arbitrary key export.
 */
#define SHIBA_ROOT_CLIENT
#include "shiba-keymint-wire.h"
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/wait.h>

#define ROOT_PART "/dev/sda35"
#define WORK "/run/shiba-keymint-root"
#define ENVELOPE WORK "/envelope"

enum action { ADD, CHECK_SLOT, OPEN_ROOT };

static bool root_device(void)
{
	struct stat dev, label, dir;
	struct statfs fs;
	CHECK(!lstat(ROOT_PART, &dev) && S_ISBLK(dev.st_mode));
	CHECK(!stat("/dev/disk/by-partlabel/nixos-root", &label) &&
	      S_ISBLK(label.st_mode) && dev.st_rdev == label.st_rdev);
	CHECK(!lstat(WORK, &dir) && S_ISDIR(dir.st_mode) && !dir.st_uid &&
	      (dir.st_mode & 0777) == 0700);
	CHECK(!statfs(WORK, &fs) && fs.f_type == 0x01021994);
	CHECK(lstat("/dev/mapper/mobile-root", &dev) && errno == ENOENT);
	return true;
}

/* Leave the controlling terminal to cryptsetup for the existing passphrase.
 * Only the random slot 1 input travels down the anonymous pipe. */
static bool crypt_action(enum action action, const byte input[TEXT])
{
	int pipefd[2], status;
	char path[48];
	CHECK(!pipe(pipefd));
	ssize_t sent = write(pipefd[1], input, TEXT);
	close(pipefd[1]);
	if (sent != TEXT) {
		close(pipefd[0]);
		return false;
	}
	snprintf(path, sizeof(path), "/proc/self/fd/%d", pipefd[0]);
	pid_t pid = fork();
	if (!pid) {
		if (action == ADD)
			execlp("cryptsetup", "cryptsetup", "luksAddKey", "--type", "luks2",
			       "--key-slot", "0", "--new-key-slot", "1", "--tries", "1",
			       "--pbkdf", "argon2id", "--pbkdf-memory", "65536",
			       "--pbkdf-parallel", "1", "--pbkdf-force-iterations", "4",
			       "--new-keyfile", path, "--new-keyfile-size", "32",
			       ROOT_PART, (char *)NULL);
		else if (action == CHECK_SLOT)
			execlp("cryptsetup", "cryptsetup", "open", "--test-passphrase",
			       "--type", "luks2", "--key-slot", "1", "--key-file", path,
			       ROOT_PART, (char *)NULL);
		else
			execlp("cryptsetup", "cryptsetup", "open", "--type", "luks2",
			       "--key-slot", "1", "--key-file", path, ROOT_PART,
			       "mobile-root", (char *)NULL);
		_exit(127);
	}
	close(pipefd[0]);
	CHECK(pid > 0);
	pid_t result;
	do {
		result = waitpid(pid, &status, 0);
	} while (result < 0 && errno == EINTR);
	return result == pid && WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

static bool seal_and_check(int fd, struct envelope *e, byte key[TEXT])
{
	byte recovered[TEXT] = { 0 };
	struct envelope saved = { 0 };
	bool ok = getrandom(key, TEXT, 0) == TEXT && create(fd, e) &&
		  transfer(fd, e, true, false, key) && store(ENVELOPE, e) &&
		  load(ENVELOPE, &saved) && transfer(fd, &saved, false, false, recovered) &&
		  !memcmp(recovered, key, TEXT);
	explicit_bzero(recovered, sizeof(recovered));
	explicit_bzero(&saved, sizeof(saved));
	return ok;
}

int main(int argc, char **argv)
{
	struct rlimit zero = { 0, 0 };
	struct envelope e = { 0 };
	byte key[TEXT] = { 0 };
	if (argc != 2 || (strcmp(argv[1], "--open") && strcmp(argv[1], "--enroll")))
		return 2;
	bool enroll = !strcmp(argv[1], "--enroll");
	if (geteuid() || setrlimit(RLIMIT_CORE, &zero) || !root_device() ||
	    (enroll && !isatty(STDIN_FILENO)) || mlockall(MCL_CURRENT))
		return 1;
	umask(077);
	alarm(30);
	int fd = open(IPC_DEVICE, O_RDWR | O_CLOEXEC);
	bool ok = fd >= 0 && !ioctl(fd, TIPC_IOC_CONNECT, IPC_SERVICE);
	if (ok)
		ok = enroll ? seal_and_check(fd, &e, key) :
			load(ENVELOPE, &e) && transfer(fd, &e, false, false, key);
	if (fd >= 0)
		close(fd);
	explicit_bzero(&e, sizeof(e));
	alarm(0);
	ok = ok && root_device();
	if (ok && enroll) {
		fputs("KeyMint round trip passed. Enter the existing slot 0 passphrase.\n", stderr);
		ok = crypt_action(ADD, key) && crypt_action(CHECK_SLOT, key);
	} else if (ok) {
		ok = crypt_action(OPEN_ROOT, key);
	}
	explicit_bzero(key, sizeof(key));
	return ok ? 0 : 1;
}
