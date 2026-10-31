/* One fixed-target raw restore stream; no caller-selected device or image. */
#define _GNU_SOURCE
#include "shiba-ufs-image-core.h"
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

#define IMAGE_IO_RECORDS (3 * IMAGE_RESTORE_CHUNKS + 1)
struct image_context { int fd; };
struct image_io_record {
	const char *phase;
	unsigned char cdb[16], sense[96];
	unsigned int cdb_len;
	sg_io_hdr_t completion;
	int rc, saved_errno;
};
static struct image_io_record image_io_records[IMAGE_IO_RECORDS];
static unsigned int image_io_count;
static volatile sig_atomic_t image_abort;
static const unsigned char image_original_sha[32] = {
	0x1a,0x87,0x5b,0x0a,0x3f,0x9e,0xa9,0x33,0xdc,0x13,0x53,0xc1,0x3e,0xfc,0x22,0x21,
	0xfc,0xdd,0xe8,0x11,0x11,0xf5,0x95,0xd1,0x58,0xac,0xea,0x6b,0x84,0x6d,0xe4,0x78
};

static void image_request_abort(int signal_number)
{
	(void)signal_number;
	image_abort = 1;
}

static int image_stopping(void *context)
{
	(void)context;
	return !!image_abort;
}

static int image_run_preflight(void)
{
	pid_t child, result;
	int status;

	child = fork();
	if (child < 0)
		return 0;
	if (!child) {
		execl("/bin/busybox", "busybox", "sh",
		      "/libexec/ufs-image-restore-preflight.sh", (char *)NULL);
		_exit(127);
	}
	do {
		result = waitpid(child, &status, 0);
	} while (result < 0 && errno == EINTR);
	return result == child && WIFEXITED(status) && !WEXITSTATUS(status);
}

static int image_target_ready(void *context)
{
	int fd = ((struct image_context *)context)->fd, ro = 0, lbs = 0, pbs = 0;
	unsigned long long bytes = 0;
	struct timespec now;
	struct stat s;

	return !clock_gettime(CLOCK_BOOTTIME, &now) && now.tv_sec < 600 &&
		!fstat(fd, &s) && S_ISBLK(s.st_mode) && s.st_rdev == makedev(8, 0) &&
		!ioctl(fd, BLKROGET, &ro) && ro == 1 &&
		!ioctl(fd, BLKSSZGET, &lbs) && lbs == 4096 &&
		!ioctl(fd, BLKPBSZGET, &pbs) && pbs == 4096 &&
		!ioctl(fd, BLKGETSIZE64, &bytes) && bytes == 499490816ULL * 512 &&
		image_run_preflight() && !clock_gettime(CLOCK_BOOTTIME, &now) &&
		now.tv_sec < 600;
}

static int image_submit(void *context, const char *phase, const unsigned char *cdb,
			unsigned int cdb_len, int direction, void *buffer,
			unsigned int bytes)
{
	struct image_io_record *r;
	sg_io_hdr_t h = {0};
	unsigned char sense[96] = {0};
	int rc, saved_errno;

	if (image_io_count >= IMAGE_IO_RECORDS || cdb_len > 16)
		return -1;
	h.interface_id = 'S';
	h.cmdp = (unsigned char *)cdb;
	h.cmd_len = (unsigned char)cdb_len;
	h.dxfer_direction = direction;
	h.dxferp = buffer;
	h.dxfer_len = bytes;
	h.sbp = sense;
	h.mx_sb_len = sizeof(sense);
	h.timeout = 10000;
	errno = 0;
	/* The pinned sg_io path waits in blk_execute_rq and retires/unmaps the
	 * request before returning. No alarm, retry, worker or close/reopen.
	 * Buffer diagnostics in RAM: output cannot block the restoration stream.
	 */
	rc = ioctl(((struct image_context *)context)->fd, SG_IO, &h);
	saved_errno = errno;
	r = &image_io_records[image_io_count++];
	r->phase = phase;
	r->cdb_len = cdb_len;
	memcpy(r->cdb, cdb, cdb_len);
	memcpy(r->sense, sense, sizeof(sense));
	r->completion = h;
	r->rc = rc;
	r->saved_errno = saved_errno;
	return !rc && !saved_errno && !h.status && !h.masked_status &&
		!h.msg_status && !h.host_status && !h.driver_status && !h.info &&
		!h.resid && !h.sb_len_wr ? 0 : -1;
}

static int image_parse_sha(const unsigned char *line, size_t bytes, unsigned char out[32])
{
	unsigned int i, n;

	if (bytes != 65 || line[64] != '\n')
		return 0;
	for (i = 0; i < 64; i++) {
		if (line[i] >= '0' && line[i] <= '9') n = line[i] - '0';
		else if (line[i] >= 'a' && line[i] <= 'f') n = line[i] - 'a' + 10;
		else return 0;
		if (!(i % 2)) out[i / 2] = (unsigned char)(n << 4);
		else out[i / 2] |= (unsigned char)n;
	}
	return 1;
}

static int image_asset_ok(int fd, size_t bytes)
{
	struct stat s;
	struct statfs fs;

	return !fstat(fd, &s) && S_ISREG(s.st_mode) && !s.st_uid && s.st_nlink == 1 &&
		(s.st_mode & 0777) == 0400 && s.st_size == (off_t)bytes &&
		!fstatfs(fd, &fs) && fs.f_type == TMPFS_MAGIC;
}

static int image_read_exact(int fd, unsigned char *buffer, size_t bytes)
{
	size_t done = 0;
	unsigned char extra;

	while (done < bytes) {
		ssize_t count = read(fd, buffer + done, bytes - done);
		if (count <= 0)
			return 0;
		done += (size_t)count;
	}
	return read(fd, &extra, 1) == 0;
}

/* Missing or malformed persistence evidence cannot suppress restoration of a
 * valid original; the transaction then reports persistence/acceptance false.
 */
static int image_expected_before(int directory, unsigned char digest[32])
{
	unsigned char line[65];
	int fd, ok;

	fd = openat(directory, "ciphertext.sha256", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
	if (fd < 0)
		return errno == ENOENT ? 0 : -1;
	ok = image_asset_ok(fd, sizeof(line)) && image_read_exact(fd, line, sizeof(line)) &&
		image_parse_sha(line, sizeof(line), digest);
	if (close(fd))
		ok = 0;
	return ok ? 1 : -1;
}

static void image_print_records(void)
{
	unsigned int n, i;

	for (n = 0; n < image_io_count; n++) {
		const struct image_io_record *r = &image_io_records[n];
		const sg_io_hdr_t *h = &r->completion;
		printf("{\"kind\":\"sg-io\",\"phase\":\"%s\",\"cdb\":\"", r->phase);
		for (i = 0; i < r->cdb_len; i++) printf("%02x", r->cdb[i]);
		printf("\",\"ioctl_rc\":%d,\"errno\":%d,\"status\":%u,\"masked_status\":%u,"
		       "\"msg_status\":%u,\"host_status\":%u,\"driver_status\":%u,\"info\":%u,"
		       "\"residual\":%d,\"sense_bytes\":%u,\"duration_ms\":%u,\"sense\":\"",
		       r->rc, r->saved_errno, h->status, h->masked_status, h->msg_status,
		       h->host_status, h->driver_status, h->info, h->resid, h->sb_len_wr, h->duration);
		for (i = 0; i < h->sb_len_wr && i < sizeof(r->sense); i++) printf("%02x", r->sense[i]);
		printf("\"}\n");
	}
}

static void image_print_sha(const unsigned char digest[32])
{
	unsigned int i;
	for (i = 0; i < 32; i++) printf("%02x", digest[i]);
}

int main(int argc, char **argv)
{
	struct image_context context = { .fd = -1 };
	struct image_restore_result r;
	struct image_restore_transport t = { .submit = image_submit, .context = &context,
		.can_begin = image_target_ready, .stop_requested = image_stopping };
	struct __user_cap_header_struct cap_header = { .version = _LINUX_CAPABILITY_VERSION_3 };
	struct __user_cap_data_struct caps[2] = {{0}};
	struct sigaction action = {0};
	struct stat s;
	struct utsname u;
	unsigned char *original = NULL, expected[32];
	const char *trial = getenv("SHIBA_DEBUG_TRIAL"), *gate = "cohort";
	int directory = -1, asset = -1, lease = -1, expected_status = 0, exit_status = 1;

	(void)argv;
	/* This entry point never owns the PID1 watchdog capability. */
	close(3);
	umask(077);
	if (argc != 1 || !trial || strcmp(trial, "mainline-ufs-image-restore-v1") ||
	    geteuid() || uname(&u) || strcmp(u.release, "7.3.0-rc7-shiba-ufs-restore1")) goto failed;
	gate = "capability";
	if (syscall(SYS_capget, &cap_header, caps) ||
	    !(caps[CAP_SYS_RAWIO / 32].effective & (1U << (CAP_SYS_RAWIO % 32)))) goto failed;
	gate = "handlers";
	action.sa_handler = image_request_abort;
	sigemptyset(&action.sa_mask);
	if (sigaction(SIGHUP, &action, NULL) || sigaction(SIGINT, &action, NULL) ||
	    sigaction(SIGTERM, &action, NULL)) goto failed;
	action.sa_handler = SIG_IGN;
	if (sigaction(SIGPIPE, &action, NULL)) goto failed;
	gate = "private-ram-directory";
	directory = open("/run/ufs-image-restore", O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
	if (directory < 0 || fstat(directory, &s) || !S_ISDIR(s.st_mode) ||
	    s.st_uid || (s.st_mode & 0777) != 0700) goto failed;
	gate = "one-use";
	lease = openat(directory, "transport-once", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (lease < 0) goto failed;
	if (close(lease)) goto failed;
	lease = -1;
	gate = "original-asset";
	asset = openat(directory, "boot-a.original", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
	if (asset < 0 || !image_asset_ok(asset, IMAGE_RESTORE_BYTES)) goto failed;
	original = malloc(IMAGE_RESTORE_BYTES);
	if (!original || !image_read_exact(asset, original, IMAGE_RESTORE_BYTES)) goto failed;
	if (close(asset)) goto failed;
	asset = -1;
	expected_status = image_expected_before(directory, expected);
	gate = "read-only-lun";
	context.fd = open("/dev/sda", O_RDONLY | O_EXCL | O_NOFOLLOW | O_CLOEXEC);
	if (context.fd < 0) goto failed;
	image_restore_transaction(&t, original, image_original_sha,
		expected_status == 1 ? expected : NULL, &r);
	image_print_records();
	printf("{\"kind\":\"transaction\",\"partition\":\"boot_a\",\"native_lba\":153478,"
	       "\"bytes\":67108864,\"chunk_bytes\":65536,\"original_verified\":%d,"
	       "\"expected_status\":%d,\"before_read_ok\":%d,\"before_matches\":%d,"
	       "\"persistence_proven\":%d,\"write_commands\":%u,\"write_successes\":%u,"
	       "\"flush_ok\":%d,\"after_read_ok\":%d,\"after_matches\":%d,"
	       "\"restored\":%d,\"interrupted\":%d,\"before_sha256\":\"",
	       r.original_verified, expected_status, r.before_read_ok, r.before_matches,
	       r.persistence_proven, r.write_commands, r.write_successes, r.flush_ok,
	       r.after_read_ok, r.after_matches, r.restored, r.interrupted);
	image_print_sha(r.before_sha);
	printf("\",\"after_sha256\":\""); image_print_sha(r.after_sha);
	printf("\",\"accepted\":%s}\n", r.accepted ? "true" : "false");
	exit_status = r.accepted ? 0 : 1;
	goto out;
failed:
	printf("{\"kind\":\"transaction\",\"phase\":\"preflight\",\"gate\":\"%s\","
	       "\"accepted\":false,\"write_commands\":0}\n", gate);
out:
	if (asset >= 0) close(asset);
	if (lease >= 0) close(lease);
	if (directory >= 0) close(directory);
	/* The same target description stays open through all commands and hashes. */
	if (context.fd >= 0) close(context.fd);
	free(original);
	return exit_status;
}
