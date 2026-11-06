/* Fixed original-GPT stdin delivery. No device or grant operations. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <linux/magic.h>
#include <openssl/evp.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/utsname.h>
#include <sys/vfs.h>
#include <time.h>
#include <unistd.h>

#define GPT_RECEIVE_PRIMARY 24576U
#define GPT_RECEIVE_BACKUP 20480U
#define GPT_RECEIVE_BYTES (GPT_RECEIVE_PRIMARY + GPT_RECEIVE_BACKUP)

struct gpt_receive_result {
	const char *gate;
	unsigned bytes;
	int authenticated, publication_attempted, published;
};
static volatile sig_atomic_t gpt_receive_abort;

static void gpt_receive_signal(int number)
{
	(void)number;
	gpt_receive_abort = 1;
}

static int64_t gpt_receive_milliseconds(void)
{
	struct timespec now;
	if (clock_gettime(CLOCK_MONOTONIC, &now)) return -1;
	return (int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static int gpt_receive_stream(int input, unsigned char raw[GPT_RECEIVE_BYTES],
			      int timeout_ms, struct gpt_receive_result *r)
{
	unsigned char extra;
	struct pollfd wait = {.fd = input, .events = POLLIN};
	int flags, ok = 0;
	int64_t now = gpt_receive_milliseconds(), deadline;
	if (now < 0 || timeout_ms <= 0 || timeout_ms > 30000) return 0;
	deadline = now + timeout_ms;
	flags = fcntl(input, F_GETFL);
	if (flags < 0 || fcntl(input, F_SETFL, flags | O_NONBLOCK)) return 0;
	while (!gpt_receive_abort) {
		ssize_t count;
		int ready;
		now = gpt_receive_milliseconds();
		if (now < 0 || now >= deadline) break;
		ready = poll(&wait, 1, (int)(deadline - now));
		if (ready < 0 && errno == EINTR) continue;
		if (ready <= 0 || (wait.revents & POLLNVAL)) break;
		now = gpt_receive_milliseconds();
		if (now < 0 || now >= deadline || gpt_receive_abort) break;
		count = read(input, r->bytes < GPT_RECEIVE_BYTES ? raw + r->bytes : &extra,
			     r->bytes < GPT_RECEIVE_BYTES ? GPT_RECEIVE_BYTES - r->bytes : 1);
		if (count < 0 && (errno == EINTR || errno == EAGAIN)) continue;
		if (count < 0) break;
		r->bytes += (unsigned)count;
		/* Readiness is not completion: scheduling or read/EOF can cross
		 * the input budget after poll returned. Re-sample before success.
		 */
		now = gpt_receive_milliseconds();
		if (now < 0 || now >= deadline) break;
		if (!count) { ok = r->bytes == GPT_RECEIVE_BYTES; break; }
		if (r->bytes > GPT_RECEIVE_BYTES) break;
	}
	if (fcntl(input, F_SETFL, flags)) ok = 0;
	return ok && !gpt_receive_abort;
}

static int gpt_receive_directory_ok(int directory, uid_t owner)
{
	struct stat s;
	struct statfs fs;
	return !fstat(directory, &s) && S_ISDIR(s.st_mode) && s.st_uid == owner &&
		(s.st_mode & 07777) == 0700 && !fstatfs(directory, &fs) &&
		(fs.f_type == TMPFS_MAGIC || fs.f_type == RAMFS_MAGIC);
}

static int gpt_receive_absent(int directory, const char *name)
{
	struct stat s;
	return fstatat(directory, name, &s, AT_SYMLINK_NOFOLLOW) < 0 && errno == ENOENT;
}

static int gpt_receive_digest(const unsigned char *raw, unsigned size,
			      const unsigned char expected[32])
{
	unsigned char digest[EVP_MAX_MD_SIZE];
	unsigned length = 0;
	return EVP_Digest(raw, size, digest, &length, EVP_sha256(), NULL) == 1 &&
		length == 32 && !memcmp(digest, expected, 32);
}

static int gpt_receive_at(int directory, int input, uid_t owner,
			  const unsigned char expected[2][32], int timeout_ms,
			  struct gpt_receive_result *r)
{
	struct stat s, created = {0};
	unsigned char *raw = NULL;
	unsigned written = 0;
	int lease = -1, output = -1, partial_owned = 0, ok = 0;
	if (!r) return 0;
	*r = (struct gpt_receive_result){.gate = "private RAM directory"};
	if (!expected || !gpt_receive_directory_ok(directory, owner)) goto out;
	r->gate = "input type";
	if (fstat(input, &s) || !(S_ISREG(s.st_mode) || S_ISFIFO(s.st_mode) || S_ISSOCK(s.st_mode))) goto out;
	r->gate = "unoccupied assets";
	if (!gpt_receive_absent(directory, "originals.bin") ||
	    !gpt_receive_absent(directory, "originals.partial") ||
	    !gpt_receive_absent(directory, "worker-once")) goto out;
	r->gate = "one receive";
	lease = openat(directory, "receive-once", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (lease < 0) goto out;
	if (close(lease)) { lease = -1; goto out; }
	lease = -1;
	r->gate = "exact input and EOF";
	raw = malloc(GPT_RECEIVE_BYTES);
	if (!raw || !gpt_receive_stream(input, raw, timeout_ms, r)) goto out;
	r->gate = "original authentication";
	if (!gpt_receive_digest(raw, GPT_RECEIVE_PRIMARY, expected[0]) ||
	    !gpt_receive_digest(raw + GPT_RECEIVE_PRIMARY, GPT_RECEIVE_BACKUP, expected[1]) ||
	    gpt_receive_abort) goto out;
	r->authenticated = 1;
	r->gate = "private RAM revalidation";
	if (!gpt_receive_directory_ok(directory, owner)) goto out;
	r->gate = "private staging";
	output = openat(directory, "originals.partial", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (output < 0 || fstat(output, &created)) goto out;
	partial_owned = 1;
	while (written < GPT_RECEIVE_BYTES && !gpt_receive_abort) {
		ssize_t count = write(output, raw + written, GPT_RECEIVE_BYTES - written);
		if (count < 0 && errno == EINTR) continue;
		if (count <= 0) goto out;
		written += (unsigned)count;
	}
	if (gpt_receive_abort || written != GPT_RECEIVE_BYTES || !gpt_receive_directory_ok(directory, owner) || fchmod(output, 0400) ||
	    fsync(output) || fstat(output, &s) || !S_ISREG(s.st_mode) ||
	    (s.st_mode & 07777) != 0400 || s.st_uid != owner || s.st_nlink != 1 ||
	    s.st_size != GPT_RECEIVE_BYTES) goto out;
	if (close(output)) { output = -1; goto out; }
	output = -1;
	r->gate = "publish without replacement";
	if (gpt_receive_abort) goto out;
	r->publication_attempted = 1;
	if (renameat2(directory, "originals.partial", directory, "originals.bin", RENAME_NOREPLACE)) goto out;
	r->published = 1; partial_owned = 0;
	r->gate = "RAM directory sync";
	if (fsync(directory)) goto out;
	r->gate = "complete";
	ok = 1;
out:
	if (output >= 0 && close(output)) ok = 0;
	if (lease >= 0 && close(lease)) ok = 0;
	if (partial_owned && !fstatat(directory, "originals.partial", &s, AT_SYMLINK_NOFOLLOW) &&
	    s.st_dev == created.st_dev && s.st_ino == created.st_ino)
		if (unlinkat(directory, "originals.partial", 0)) ok = 0;
	if (raw) { explicit_bzero(raw, GPT_RECEIVE_BYTES); free(raw); }
	return ok;
}

static const unsigned char gpt_receive_expected[2][32] = {
	{0x3b,0x97,0xfb,0xa5,0x22,0x5c,0x14,0x2f,0xcf,0x79,0x9b,0xee,0x71,0x20,0x76,0x7d,
	 0x1b,0x93,0x74,0x3e,0x8a,0x4c,0xe0,0x6b,0x4c,0x25,0x56,0x7d,0x88,0x74,0x48,0xa9},
	{0x34,0xac,0x32,0xe7,0x7f,0xb4,0x99,0xd8,0xd1,0x0d,0x5d,0x2a,0xcd,0xc5,0xfc,0x12,
	 0x79,0x51,0xaa,0xae,0x36,0x12,0x48,0xa9,0x66,0x35,0x08,0x86,0xef,0xc7,0x75,0xd7},
};

int main(int argc, char **argv)
{
	struct gpt_receive_result result = {.gate = "cohort"};
	struct sigaction action = {.sa_handler = gpt_receive_signal};
	struct utsname u;
	const char *trial = getenv("SHIBA_DEBUG_TRIAL");
	int directory = -1, accepted = 0;
	(void)argv;
	close(3); umask(077);
	if (argc != 1 || !trial || strcmp(trial, "mainline-gpt-original-v1") || geteuid() ||
	    uname(&u) || strcmp(u.release, "7.3.0-rc7-shiba-gpt-original1")) goto out;
	result.gate = "signals";
	sigemptyset(&action.sa_mask);
	if (sigaction(SIGTERM, &action, NULL) || sigaction(SIGINT, &action, NULL) ||
	    sigaction(SIGHUP, &action, NULL)) goto out;
	action.sa_handler = SIG_IGN;
	if (sigaction(SIGPIPE, &action, NULL)) goto out;
	result.gate = "private RAM directory";
	directory = open("/run/shiba-gpt-original", O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
	if (directory < 0) goto out;
	accepted = gpt_receive_at(directory, STDIN_FILENO, 0, gpt_receive_expected, 30000, &result);
out:
	if (directory >= 0 && close(directory)) accepted = 0;
	if (close(STDIN_FILENO)) accepted = 0;
	printf("{\"kind\":\"GPT original receive\",\"gate\":\"%s\",\"bytes\":%u,"
	       "\"authenticated\":%d,\"publication_attempted\":%d,\"published\":%d,\"accepted\":%s}\n",
	       result.gate, result.bytes, result.authenticated, result.publication_attempted,
	       result.published, accepted ? "true" : "false");
	return accepted ? 0 : 1;
}
