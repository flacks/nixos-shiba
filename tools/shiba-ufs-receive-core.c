/* No device operations: stdio packet -> private RAM original and readiness. */
#define _GNU_SOURCE
#include "shiba-ufs-receive-core.h"
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <linux/magic.h>
#include <openssl/evp.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/vfs.h>
#include <unistd.h>

static ssize_t receive_read(int fd, void *buffer, size_t bytes)
{
	ssize_t n;
	do { n = read(fd, buffer, bytes); } while (n < 0 && errno == EINTR);
	return n;
}

static int receive_read_exact(int fd, void *buffer, size_t bytes)
{
	size_t done = 0;
	while (done < bytes) {
		ssize_t n = receive_read(fd, (unsigned char *)buffer + done, bytes - done);
		if (n <= 0) return 0;
		done += (size_t)n;
	}
	return 1;
}

static int receive_write_exact(int fd, const void *buffer, size_t bytes)
{
	size_t done = 0;
	while (done < bytes) {
		ssize_t n = write(fd, (const unsigned char *)buffer + done, bytes - done);
		if (n < 0 && errno == EINTR) continue;
		if (n <= 0) return 0;
		done += (size_t)n;
	}
	return 1;
}

static int receive_evidence_status(const unsigned char line[IMAGE_RECEIVE_HEADER])
{
	unsigned int hex = 0, missing = 0;
	if (line[64] != '\n') return -1;
	for (unsigned int i = 0; i < 64; i++) {
		hex += (line[i] >= '0' && line[i] <= '9') ||
			(line[i] >= 'a' && line[i] <= 'f');
		missing += line[i] == '-';
	}
	return hex == 64 ? 1 : missing == 64 ? 0 : -1;
}

int image_receive_stream(int input, int output,
			 const unsigned char original_sha[32],
			 struct image_receive_result *r)
{
	unsigned char buffer[65536], extra;
	unsigned int digest_bytes = 0;
	EVP_MD_CTX *ctx = NULL;
	int accepted = 0;
	memset(r, 0, sizeof(*r));
	r->expected_status = -1;
	r->gate = "header";
	if (!receive_read_exact(input, r->expected_line, IMAGE_RECEIVE_HEADER)) goto out;
	r->expected_status = receive_evidence_status(r->expected_line);
	r->gate = "stream";
	ctx = EVP_MD_CTX_new();
	if (!ctx || EVP_DigestInit_ex(ctx, EVP_sha256(), NULL) != 1) goto out;
	while (r->bytes < IMAGE_RECEIVE_BYTES) {
		size_t remaining = IMAGE_RECEIVE_BYTES - (size_t)r->bytes;
		ssize_t n = receive_read(input, buffer, remaining < sizeof(buffer) ? remaining : sizeof(buffer));
		if (n <= 0) goto out;
		r->bytes += (size_t)n;
		if (!receive_write_exact(output, buffer, (size_t)n) ||
		    EVP_DigestUpdate(ctx, buffer, (size_t)n) != 1) goto out;
	}
	/* One-byte EOF probe bounds excess input and keeps partial/overlong packets
	 * private. A stalled sender cannot publish readiness just by sending64MiB.
	 */
	r->gate = "eof";
	if (receive_read(input, &extra, 1) != 0) goto out;
	r->gate = "sha256";
	if (EVP_DigestFinal_ex(ctx, r->original_sha, &digest_bytes) != 1 || digest_bytes != 32)
		goto out;
	r->original_verified = !memcmp(r->original_sha, original_sha, 32);
	accepted = r->original_verified;
out:
	EVP_MD_CTX_free(ctx);
	return accepted;
}

static int receive_directory_ok(int directory, uid_t owner)
{
	struct stat s;
	struct statfs fs;
	return !fstat(directory, &s) && S_ISDIR(s.st_mode) && s.st_uid == owner &&
		(s.st_mode & 0777) == 0700 && !fstatfs(directory, &fs) && fs.f_type == TMPFS_MAGIC;
}

static int receive_name_absent(int directory, const char *name)
{
	struct stat s;
	return fstatat(directory, name, &s, AT_SYMLINK_NOFOLLOW) < 0 && errno == ENOENT;
}

/* Consumes fd exactly once. Failure retains the private incoming file; there
 * is no overwrite, retry or cleanup that could disturb a published asset.
 */
static int receive_commit(int directory, int fd, const char *incoming,
			  const char *published, size_t bytes, uid_t owner)
{
	struct stat s;
	struct statfs fs;
	int ok = !fsync(fd) && !fstat(fd, &s) && S_ISREG(s.st_mode) &&
		s.st_uid == owner && s.st_nlink == 1 && (s.st_mode & 0777) == 0600 &&
		s.st_size == (off_t)bytes && !fstatfs(fd, &fs) && fs.f_type == TMPFS_MAGIC &&
		!fchmod(fd, 0400);
	if (close(fd)) ok = 0;
	return ok && !renameat2(directory, incoming, directory, published, RENAME_NOREPLACE);
}

static int receive_small_asset(int directory, const char *incoming,
			      const char *published, const void *buffer,
			      size_t bytes, uid_t owner)
{
	int fd = openat(directory, incoming,
		O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (fd < 0) return 0;
	if (!receive_write_exact(fd, buffer, bytes)) {
		close(fd);
		return 0;
	}
	return receive_commit(directory, fd, incoming, published, bytes, owner);
}

int image_receive_at(int directory, int input, uid_t owner,
		     const unsigned char original_sha[32], struct image_receive_result *r)
{
	const char *names[] = {"receive-once", "boot-a.incoming", "boot-a.original",
		"ciphertext.incoming", "ciphertext.sha256", "ready.incoming", "ready"};
	int lease = -1, output = -1, ok = 0;
	memset(r, 0, sizeof(*r));
	r->expected_status = -1;
	r->gate = "private-tmpfs-directory";
	if (!receive_directory_ok(directory, owner)) goto out;
	r->gate = "occupied-name";
	for (unsigned int i = 0; i < sizeof(names) / sizeof(names[0]); i++)
		if (!receive_name_absent(directory, names[i])) goto out;
	r->gate = "one-use";
	lease = openat(directory, "receive-once",
		O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (lease < 0) goto out;
	int closed = close(lease);
	lease = -1;
	if (closed) goto out;
	r->gate = "incoming-original";
	output = openat(directory, "boot-a.incoming",
		O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (output < 0 || !image_receive_stream(input, output, original_sha, r)) goto out;
	r->gate = "publish-original";
	int committed = receive_commit(directory, output, "boot-a.incoming", "boot-a.original",
		IMAGE_RECEIVE_BYTES, owner);
	output = -1;
	if (!committed) goto out;
	r->original_published = 1;
	/* Evidence affects persistence proof, never admission of a valid original.
	 * Even an optional publication error cannot prevent recovery readiness.
	 */
	if (r->expected_status == 1)
		r->expected_published = receive_small_asset(directory, "ciphertext.incoming",
			"ciphertext.sha256", r->expected_line, IMAGE_RECEIVE_HEADER, owner);
	r->gate = "publish-ready";
	if (!receive_small_asset(directory, "ready.incoming", "ready", IMAGE_RECEIVE_READY,
		sizeof(IMAGE_RECEIVE_READY) - 1, owner)) goto out;
	r->ready_published = 1;
	r->gate = "complete";
	ok = 1;
out:
	if (output >= 0) close(output);
	if (lease >= 0) close(lease);
	return ok;
}
