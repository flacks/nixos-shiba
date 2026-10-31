#define _GNU_SOURCE
#include <assert.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

static int watched_input = -1, barrier_output = -1, notified;
ssize_t receive_test_read(int fd, void *buffer, size_t bytes);
#define read receive_test_read
#include "../tools/shiba-ufs-receive-core.c"
#undef read

ssize_t receive_test_read(int fd, void *buffer, size_t bytes)
{
	if (fd == watched_input && bytes == 1 && !notified) {
		notified = 1;
		assert(write(barrier_output, "E", 1) == 1);
	}
	return read(fd, buffer, bytes);
}

static void write_all(int fd, const void *buffer, size_t bytes)
{
	size_t done = 0;
	while (done < bytes) {
		ssize_t n = write(fd, (const char *)buffer + done, bytes - done);
		assert(n > 0);
		done += (size_t)n;
	}
}

static void absent(int directory, const char *name)
{
	struct stat s;
	assert(fstatat(directory, name, &s, AT_SYMLINK_NOFOLLOW) < 0 && errno == ENOENT);
}

int main(void)
{
	unsigned char zero[65536] = {0}, digest[32];
	unsigned int length;
	EVP_MD_CTX *ctx = EVP_MD_CTX_new();
	assert(ctx && EVP_DigestInit_ex(ctx, EVP_sha256(), NULL) == 1);
	for (unsigned int i = 0; i < 1024; i++) assert(EVP_DigestUpdate(ctx, zero, sizeof(zero)) == 1);
	assert(EVP_DigestFinal_ex(ctx, digest, &length) == 1 && length == 32);
	EVP_MD_CTX_free(ctx);
	assert(signal(SIGTERM, SIG_DFL) != SIG_ERR);
	for (int terminate = 0; terminate <= 1; terminate++) {
		char path[] = "/dev/shm/shiba-image-eof-XXXXXX", header[65], checkpoint;
		int upload[2], barrier[2], status;
		struct stat s;
		assert(mkdtemp(path));
		int directory = open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
		assert(directory >= 0 && !pipe(upload) && !pipe(barrier));
		memset(header, '-', 64); header[64] = '\n';
		pid_t child = fork();
		assert(child >= 0);
		if (!child) {
			struct image_receive_result r;
			close(upload[1]); close(barrier[0]);
			watched_input = upload[0]; barrier_output = barrier[1];
			int ok = image_receive_at(directory, upload[0], geteuid(), digest, &r);
			_exit(ok ? 0 : 1);
		}
		assert(!close(upload[0]) && !close(barrier[1]));
		write_all(upload[1], header, sizeof(header));
		for (unsigned int i = 0; i < 1024; i++) write_all(upload[1], zero, sizeof(zero));
		assert(read(barrier[0], &checkpoint, 1) == 1 && checkpoint == 'E');
		assert(!fstatat(directory, "boot-a.incoming", &s, AT_SYMLINK_NOFOLLOW));
		assert(s.st_size == IMAGE_RECEIVE_BYTES && (s.st_mode & 0777) == 0600);
		absent(directory, "ready"); absent(directory, "boot-a.original");
		assert(waitpid(child, &status, WNOHANG) == 0);
		/* Concurrent reception fails before reading even one byte. */
		int second = openat(directory, "second-input", O_CREAT | O_EXCL | O_RDWR, 0600);
		assert(second >= 0 && write(second, "bad", 3) == 3 && !lseek(second, 0, SEEK_SET));
		struct image_receive_result r;
		assert(!image_receive_at(directory, second, geteuid(), digest, &r));
		assert(!lseek(second, 0, SEEK_CUR) && !close(second));
		if (terminate) assert(!kill(child, SIGTERM));
		assert(!close(upload[1]));
		assert(waitpid(child, &status, 0) == child);
		if (terminate) {
			assert(WIFSIGNALED(status) && WTERMSIG(status) == SIGTERM);
			absent(directory, "ready"); absent(directory, "boot-a.original");
		} else {
			assert(WIFEXITED(status) && !WEXITSTATUS(status));
			assert(!fstatat(directory, "ready", &s, AT_SYMLINK_NOFOLLOW));
			assert(s.st_size == sizeof(IMAGE_RECEIVE_READY) - 1 && (s.st_mode & 0777) == 0400);
		}
		assert(!close(barrier[0]));
		DIR *d = fdopendir(dup(directory));
		struct dirent *entry;
		assert(d);
		while ((entry = readdir(d))) {
			if (!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..")) continue;
			assert(!unlinkat(directory, entry->d_name, 0));
		}
		assert(!closedir(d) && !close(directory) && !rmdir(path));
	}
	puts("actual RAM receiver: open EOF blocks readiness; concurrent reception refused; SIGTERM before EOF leaves no ready");
	return 0;
}
