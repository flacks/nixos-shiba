/* Fixed original-GPT experiment. Original bytes are supplied privately in RAM. */
#define _GNU_SOURCE
#include "shiba-ufs-gpt-core.h"
#include <errno.h>
#include <fcntl.h>
#include <linux/capability.h>
#include <linux/fs.h>
#include <linux/magic.h>
#include <signal.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/utsname.h>
#include <sys/vfs.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define GPT_GRANT "/sys/class/block/sda/device/scsi_disk/0:0:0:0/shiba_gpt_write"
#define GPT_RAM_DIRECTORY "/run/shiba-gpt-original"

struct gpt_io_record {
	const char *phase;
	unsigned char cdb[16], sense[96];
	unsigned int cdb_len;
	sg_io_hdr_t completion;
	int rc, saved_errno;
};
struct gpt_context {
	int fd;
	unsigned int io_count;
	struct gpt_io_record records[22];
};
static volatile sig_atomic_t gpt_abort_requested;

static void gpt_request_abort(int number)
{
	(void)number;
	gpt_abort_requested = 1;
}
static int gpt_stop_requested(void *context)
{
	(void)context;
	return !!gpt_abort_requested;
}
static int gpt_completion_ok(int rc, int saved_errno, const sg_io_hdr_t *h)
{
	return !rc && !saved_errno && !h->status && !h->masked_status &&
		!h->msg_status && !h->host_status && !h->driver_status &&
		!h->info && !h->resid && !h->sb_len_wr;
}
static int gpt_submit_io(void *context, const char *phase, const unsigned char *cdb,
			 unsigned int n, int direction, void *buffer, unsigned int bytes)
{
	struct gpt_context *c = context;
	struct gpt_io_record *record;
	unsigned char sense[96] = {0};
	sg_io_hdr_t h = {0};
	int rc, saved_errno;

	if (c->io_count >= 22 || !n || n > 16 || bytes > GPT_PRIMARY_BYTES) return -1;
	h.interface_id = 'S'; h.cmdp = (unsigned char *)cdb; h.cmd_len = (unsigned char)n;
	h.dxfer_direction = direction; h.dxferp = buffer; h.dxfer_len = bytes;
	h.sbp = sense; h.mx_sb_len = sizeof(sense); h.timeout = 10000;
	if (gpt_abort_requested) return -1;
	errno = 0;
	/* One synchronous ioctl. No alarm, child timeout, retry, output or
	 * descriptor replacement can start another request before it retires.
	 */
	rc = ioctl(c->fd, SG_IO, &h);
	saved_errno = errno;
	record = &c->records[c->io_count++];
	record->phase = phase; record->cdb_len = n;
	memcpy(record->cdb, cdb, n); memcpy(record->sense, sense, sizeof(sense));
	record->completion = h; record->rc = rc; record->saved_errno = saved_errno;
	return gpt_completion_ok(rc, saved_errno, &h) ? 0 : -1;
}

static int gpt_ram_directory_ok(int fd, uid_t owner)
{
	struct stat s;
	struct statfs fs;
	return !fstat(fd, &s) && S_ISDIR(s.st_mode) && s.st_uid == owner &&
		(s.st_mode & 0777) == 0700 && !fstatfs(fd, &fs) &&
		(fs.f_type == TMPFS_MAGIC || fs.f_type == RAMFS_MAGIC);
}

static int gpt_read_originals(int directory, unsigned char *raw, uid_t owner)
{
	struct stat before, after;
	struct statfs fs;
	unsigned char extra;
	const unsigned bytes = GPT_PRIMARY_BYTES + GPT_BACKUP_BYTES;
	char path[64];
	size_t done = 0;
	int metadata = -1, fd = -1, ok = 0;

	if (!gpt_ram_directory_ok(directory, owner)) goto out;
	metadata = openat(directory, "originals.bin", O_PATH | O_NOFOLLOW | O_CLOEXEC);
	if (metadata < 0 || fstat(metadata, &before) || !S_ISREG(before.st_mode) ||
	    before.st_uid != owner || (before.st_mode & 0777) != 0400 ||
	    before.st_nlink != 1 || before.st_size != bytes) goto out;
	if (snprintf(path, sizeof(path), "/proc/self/fd/%d", metadata) >= (int)sizeof(path)) goto out;
	fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0 || fstatfs(fd, &fs) || (fs.f_type != TMPFS_MAGIC && fs.f_type != RAMFS_MAGIC)) goto out;
	while (done < bytes) {
		ssize_t count = read(fd, raw + done, bytes - done);
		if (count <= 0) goto out;
		done += (size_t)count;
	}
	if (read(fd, &extra, 1) != 0 || fstat(fd, &after)) goto out;
	ok = before.st_dev == after.st_dev && before.st_ino == after.st_ino &&
		before.st_size == after.st_size && before.st_nlink == after.st_nlink &&
		before.st_mode == after.st_mode && before.st_uid == after.st_uid &&
		before.st_mtim.tv_sec == after.st_mtim.tv_sec && before.st_mtim.tv_nsec == after.st_mtim.tv_nsec &&
		before.st_ctim.tv_sec == after.st_ctim.tv_sec && before.st_ctim.tv_nsec == after.st_ctim.tv_nsec;
out:
	if (fd >= 0 && close(fd)) ok = 0;
	if (metadata >= 0 && close(metadata)) ok = 0;
	return ok;
}

static int gpt_preflight(void)
{
	pid_t child, result;
	int status;
	child = fork();
	if (child < 0) return 0;
	if (!child) {
		execl("/bin/busybox", "busybox", "sh", "/libexec/ufs-gpt-preflight.sh", (char *)NULL);
		_exit(127);
	}
	do { result = waitpid(child, &status, 0); } while (result < 0 && errno == EINTR);
	return result == child && WIFEXITED(status) && !WEXITSTATUS(status);
}

static int gpt_target_ready(void *context)
{
	struct gpt_context *c = context;
	struct stat s;
	struct timespec now;
	unsigned long long bytes = 0;
	int ro = 0, logical = 0, physical = 0;
	if (!(!clock_gettime(CLOCK_BOOTTIME, &now) && now.tv_sec < 300 &&
		!fstat(c->fd, &s) && S_ISBLK(s.st_mode) && s.st_rdev == makedev(8, 0) &&
		!ioctl(c->fd, BLKROGET, &ro) && ro == 1 &&
		!ioctl(c->fd, BLKSSZGET, &logical) && logical == 4096 &&
		!ioctl(c->fd, BLKPBSZGET, &physical) && physical == 4096 &&
		!ioctl(c->fd, BLKGETSIZE64, &bytes) && bytes == 499490816ULL * 512)) return 0;
	if (!gpt_preflight()) return 0;
	return !clock_gettime(CLOCK_BOOTTIME, &now) && now.tv_sec < 300;
}

static int gpt_sysfs_fd(int flags)
{
	struct stat s;
	struct statfs fs;
	int fd = open(GPT_GRANT, flags | O_NOFOLLOW | O_CLOEXEC);
	if (fd < 0) return -1;
	if (fstat(fd, &s) || !S_ISREG(s.st_mode) || s.st_uid ||
	    fstatfs(fd, &fs) || fs.f_type != SYSFS_MAGIC) {
		close(fd);
		return -1;
	}
	return fd;
}

static int gpt_set_grant(void *context, int enabled)
{
	char state[3], extra;
	const char *request = enabled ? "1\n" : "0\n";
	int fd, ok;
	(void)context;
	fd = gpt_sysfs_fd(O_WRONLY);
	if (fd < 0) return -1;
	ok = write(fd, request, 2) == 2;
	if (close(fd)) ok = 0;
	if (!ok) return -1;
	fd = gpt_sysfs_fd(O_RDONLY);
	if (fd < 0) return -1;
	ok = read(fd, state, sizeof(state)) == 2 && !memcmp(state, request, 2) && read(fd, &extra, 1) == 0;
	if (close(fd)) ok = 0;
	return ok ? 0 : -1;
}

static int gpt_parse_sha(const char *text, unsigned char out[32])
{
	const char *hex = "0123456789abcdef";
	if (strlen(text) != 64) return 0;
	for (unsigned i = 0; i < 32; i++) {
		const char *a = strchr(hex, text[2 * i]), *b = strchr(hex, text[2 * i + 1]);
		if (!a || !b) return 0;
		out[i] = (unsigned char)(((a - hex) << 4) | (b - hex));
	}
	return 1;
}

static void gpt_print_records(const struct gpt_context *c)
{
	for (unsigned n = 0; n < c->io_count; n++) {
		const struct gpt_io_record *r = &c->records[n];
		const sg_io_hdr_t *h = &r->completion;
		printf("{\"kind\":\"gpt sg io\",\"phase\":\"%s\",\"cdb\":\"", r->phase);
		for (unsigned i = 0; i < r->cdb_len; i++) printf("%02x", r->cdb[i]);
		printf("\",\"rc\":%d,\"errno\":%d,\"status\":%u,\"masked_status\":%u,\"msg_status\":%u,"
		       "\"host_status\":%u,\"driver_status\":%u,\"info\":%u,\"residual\":%d,\"sense_bytes\":%u,\"accepted\":%s}\n",
		       r->rc, r->saved_errno, h->status, h->masked_status, h->msg_status,
		       h->host_status, h->driver_status, h->info, h->resid, h->sb_len_wr,
		       gpt_completion_ok(r->rc, r->saved_errno, h) ? "true" : "false");
	}
}

int main(int argc, char **argv)
{
	struct gpt_context context = {.fd = -1};
	struct gpt_result result = {.gate = "cohort"};
	struct gpt_transport t = {.submit = gpt_submit_io, .can_begin = gpt_target_ready,
		.set_grant = gpt_set_grant, .stop_requested = gpt_stop_requested, .context = &context};
	struct __user_cap_header_struct header = {.version = _LINUX_CAPABILITY_VERSION_3};
	struct __user_cap_data_struct caps[2] = {{0}};
	struct utsname u;
	struct sigaction action = {.sa_handler = gpt_request_abort};
	unsigned char primary_sha[32], backup_sha[32], *originals = NULL;
	const char *trial = getenv("SHIBA_DEBUG_TRIAL");
	int directory = -1, lease = -1;
	(void)argv;
	umask(077);
	if (argc != 1 || !trial || strcmp(trial, "mainline-gpt-original-v1") || geteuid() ||
	    uname(&u) || strcmp(u.release, "7.3.0-rc7-shiba-gpt-original1")) goto out;
	result.gate = "capability";
	if (syscall(SYS_capget, &header, caps) ||
	    !(caps[CAP_SYS_RAWIO / 32].effective & (1U << (CAP_SYS_RAWIO % 32))) ||
	    !(caps[CAP_SYS_ADMIN / 32].effective & (1U << (CAP_SYS_ADMIN % 32)))) goto out;
	result.gate = "signals";
	sigemptyset(&action.sa_mask);
	if (sigaction(SIGTERM, &action, NULL) || sigaction(SIGINT, &action, NULL) || sigaction(SIGHUP, &action, NULL)) goto out;
	action.sa_handler = SIG_IGN;
	if (sigaction(SIGPIPE, &action, NULL)) goto out;
	result.gate = "private RAM directory";
	directory = open(GPT_RAM_DIRECTORY, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
	if (directory < 0 || !gpt_ram_directory_ok(directory, 0)) goto out;
	result.gate = "one use";
	lease = openat(directory, "worker-once", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (lease < 0) goto out;
	if (close(lease)) { lease = -1; goto out; }
	lease = -1;
	result.gate = "original assets";
	originals = malloc(GPT_PRIMARY_BYTES + GPT_BACKUP_BYTES);
	if (!originals || !gpt_read_originals(directory, originals, 0) ||
	    !gpt_parse_sha("3b97fba5225c142fcf799bee7120767d1b93743e8a4ce06b4c25567d887448a9", primary_sha) ||
	    !gpt_parse_sha("34ac32e77fb499d8d10d5d2acdc5fc127951aaae361248a966350886efc775d7", backup_sha)) goto out;
	result.gate = "exclusive LUN";
	context.fd = open("/dev/sda", O_RDONLY | O_EXCL | O_NOFOLLOW | O_CLOEXEC);
	if (context.fd < 0) goto out;
	gpt_transaction(&t, originals, originals + GPT_PRIMARY_BYTES, primary_sha, backup_sha, &result);
out:
	/* Retire the owned descriptors before any potentially blocked output. */
	if (context.fd >= 0 && close(context.fd)) { result.accepted = 0; result.needs_recovery = 1; }
	if (lease >= 0) close(lease);
	if (directory >= 0) close(directory);
	free(originals);
	gpt_print_records(&context);
	printf("{\"kind\":\"gpt original transaction\",\"gate\":\"%s\",\"original_verified\":%d,"
	       "\"before_matches\":%d,\"write_calls\":%u,\"flush_calls\":%u,\"completed_steps\":%u,"
	       "\"final_matches\":%d,\"grant_closed\":%d,\"interrupted\":%d,\"needs_recovery\":%d,\"accepted\":%s}\n",
	       result.gate, result.original_verified, result.before_matches, result.write_calls,
	       result.flush_calls, result.completed_steps, result.final_matches, result.grant_closed,
	       result.interrupted, result.needs_recovery, result.accepted ? "true" : "false");
	return result.accepted ? 0 : 1;
}
