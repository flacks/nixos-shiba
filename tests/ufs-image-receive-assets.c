#define _GNU_SOURCE
#include <assert.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/vfs.h>
#include <unistd.h>

static int optional_failure, ready_failure, wrong_fs, optional_seen;
int receive_test_openat(int directory, const char *name, int flags, ...);
int receive_test_fstatfs(int fd, struct statfs *fs);
#define openat receive_test_openat
#define fstatfs receive_test_fstatfs
#include "../tools/shiba-ufs-receive-core.c"
#undef openat
#undef fstatfs

/* This declaration pins the wished-for publication interface for the RED. */
int image_receive_at(int directory, int input, uid_t owner,
		     const unsigned char original_sha[32], struct image_receive_result *r);

int receive_test_openat(int directory, const char *name, int flags, ...)
{
	mode_t mode = 0;
	if (flags & O_CREAT) {
		va_list args;
		va_start(args, flags); mode = va_arg(args, int); va_end(args);
	}
	assert(!strchr(name, '/'));
	if (optional_failure && !strcmp(name, "ciphertext.incoming")) {
		optional_seen++; errno = ENOSPC; return -1;
	}
	if (ready_failure && !strcmp(name, "ready.incoming")) {
		errno = ENOSPC; return -1;
	}
	return openat(directory, name, flags, mode);
}

int receive_test_fstatfs(int fd, struct statfs *fs)
{
	int rc = fstatfs(fd, fs);
	if (!rc && wrong_fs) fs->f_type = 0xef53;
	return rc;
}

static void zero_digest(unsigned char digest[32])
{
	unsigned char buffer[65536] = {0};
	unsigned int length = 0;
	EVP_MD_CTX *ctx = EVP_MD_CTX_new();
	assert(ctx && EVP_DigestInit_ex(ctx, EVP_sha256(), NULL) == 1);
	for (unsigned int i = 0; i < 1024; i++)
		assert(EVP_DigestUpdate(ctx, buffer, sizeof(buffer)) == 1);
	assert(EVP_DigestFinal_ex(ctx, digest, &length) == 1 && length == 32);
	EVP_MD_CTX_free(ctx);
}

static int exists(int directory, const char *name)
{
	struct stat s;
	if (!fstatat(directory, name, &s, AT_SYMLINK_NOFOLLOW)) return 1;
	assert(errno == ENOENT);
	return 0;
}

static void asset(int directory, const char *name, off_t bytes)
{
	struct stat s;
	assert(!fstatat(directory, name, &s, AT_SYMLINK_NOFOLLOW));
	assert(S_ISREG(s.st_mode) && s.st_uid == geteuid() && s.st_nlink == 1);
	assert((s.st_mode & 0777) == 0400 && s.st_size == bytes);
}

static void remove_contents(int fd)
{
	DIR *d = fdopendir(dup(fd));
	struct dirent *entry;
	assert(d);
	while ((entry = readdir(d))) {
		if (!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..")) continue;
		assert(!unlinkat(fd, entry->d_name, 0));
	}
	assert(!closedir(d));
}

int main(void)
{
	const char good[] = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\n";
	const char *cases[] = {"success", "short", "extra", "wrong-original", "no-evidence",
		"bad-evidence", "short-header", "stale-ready", "stale-original", "symlink",
		"bad-mode", "bad-owner", "wrong-fs", "optional-error", "ready-error"};
	char base[] = "/dev/shm/shiba-image-assets-XXXXXX";
	unsigned char digest[32];
	assert(mkdtemp(base));
	int parent = open(base, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
	assert(parent >= 0);
	zero_digest(digest);
	for (unsigned int test = 0; test < sizeof(cases) / sizeof(cases[0]); test++) {
		struct image_receive_result r;
		unsigned char expected[32], header[65];
		char name[32];
		memcpy(expected, digest, sizeof(expected));
		memcpy(header, good, sizeof(header));
		if (!strcmp(cases[test], "wrong-original")) expected[0] ^= 1;
		if (!strcmp(cases[test], "no-evidence")) memset(header, '-', 64);
		if (!strcmp(cases[test], "bad-evidence")) header[0] = 'G';
		snprintf(name, sizeof(name), "case-%u", test);
		assert(!mkdirat(parent, name, 0700));
		int directory = openat(parent, name, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
		int input = openat(parent, "packet", O_CREAT | O_TRUNC | O_RDWR | O_CLOEXEC, 0600);
		assert(directory >= 0 && input >= 0);
		assert(write(input, header, sizeof(header)) == sizeof(header));
		off_t size = 65 + IMAGE_RECEIVE_BYTES;
		if (!strcmp(cases[test], "short")) size--;
		if (!strcmp(cases[test], "extra")) size++;
		if (!strcmp(cases[test], "short-header")) size = 64;
		assert(!ftruncate(input, size) && !lseek(input, 0, SEEK_SET));
		if (!strcmp(cases[test], "stale-ready") || !strcmp(cases[test], "stale-original")) {
			const char *file = !strcmp(cases[test], "stale-ready") ? "ready" : "boot-a.original";
			int fd = openat(directory, file, O_CREAT | O_EXCL | O_WRONLY, 0600);
			assert(fd >= 0 && write(fd, "stale", 5) == 5 && !close(fd));
		}
		if (!strcmp(cases[test], "symlink"))
			assert(!symlinkat("../packet", directory, "boot-a.incoming"));
		if (!strcmp(cases[test], "bad-mode")) assert(!fchmod(directory, 0755));
		uid_t owner = geteuid() + !strcmp(cases[test], "bad-owner");
		wrong_fs = !strcmp(cases[test], "wrong-fs");
		optional_failure = !strcmp(cases[test], "optional-error");
		ready_failure = !strcmp(cases[test], "ready-error");
		optional_seen = 0;
		int accepted = image_receive_at(directory, input, owner, expected, &r);
		int wanted = !strcmp(cases[test], "success") || !strcmp(cases[test], "no-evidence") ||
			!strcmp(cases[test], "bad-evidence") || optional_failure;
		assert(accepted == wanted);
		if (wanted) {
			asset(directory, "boot-a.original", IMAGE_RECEIVE_BYTES);
			asset(directory, "ready", sizeof(IMAGE_RECEIVE_READY) - 1);
			assert(r.original_verified);
			assert(r.expected_status == (!strcmp(cases[test], "no-evidence") ? 0 :
				!strcmp(cases[test], "bad-evidence") ? -1 : 1));
			if (r.expected_status == 1 && !optional_failure)
				asset(directory, "ciphertext.sha256", 65);
			else assert(!exists(directory, "ciphertext.sha256"));
			if (optional_failure) assert(optional_seen == 1);
			/* A completed receipt is one-use, too. It cannot be overwritten. */
			assert(!lseek(input, 0, SEEK_SET));
			assert(!image_receive_at(directory, input, owner, expected, &r));
			assert(lseek(input, 0, SEEK_CUR) == 0);
			asset(directory, "boot-a.original", IMAGE_RECEIVE_BYTES);
		} else if (!strcmp(cases[test], "stale-ready")) {
			struct stat s;
			assert(!fstatat(directory, "ready", &s, AT_SYMLINK_NOFOLLOW) && s.st_size == 5);
		} else assert(!exists(directory, "ready"));
		if (ready_failure) asset(directory, "boot-a.original", IMAGE_RECEIVE_BYTES);
		assert(!close(input));
		wrong_fs = optional_failure = ready_failure = 0;
		remove_contents(directory);
		assert(!close(directory) && !unlinkat(parent, name, AT_REMOVEDIR));
	}
	assert(!unlinkat(parent, "packet", 0) && !close(parent) && !rmdir(base));
	puts("actual RAM receive publication:15 identity/packet/atomic/one-use cases passed; filesystem errors modeled");
	return 0;
}
