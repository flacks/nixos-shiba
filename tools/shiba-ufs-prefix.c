/* One synchronous raw-SCSI producer for the approved boot_a prefix test. */
#define _GNU_SOURCE
#include "shiba-ufs-prefix-core.h"

#ifndef SHIBA_UFS_PREFIX_TEST
#include <errno.h>
#include <fcntl.h>
#include <linux/capability.h>
#include <linux/fs.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

/* Keep diagnostics out of the restoration path, including a full stdout pipe.
 * Seven synchronous commands is the maximum; these bounded records live in RAM.
 */
struct io_record {
	const char *phase;
	unsigned char cdb[16], sense[96];
	unsigned int cdb_len;
	sg_io_hdr_t completion;
	int rc, saved_errno;
};
static struct io_record io_records[7];
static unsigned int io_count;

static void request_abort(int signal_number)
{
	(void)signal_number;
	abort_requested = 1;
}

static int target_ready(void *context)
{
	int fd = *(int *)context, ro = 0, lbs = 0, pbs = 0;
	unsigned long long bytes = 0;
	struct timespec now;
	struct stat s;

	return !clock_gettime(CLOCK_BOOTTIME, &now) && now.tv_sec < 60 &&
		!fstat(fd, &s) && S_ISBLK(s.st_mode) && s.st_rdev == makedev(8, 0) &&
		!ioctl(fd, BLKROGET, &ro) && ro == 1 &&
		!ioctl(fd, BLKSSZGET, &lbs) && lbs == 4096 &&
		!ioctl(fd, BLKPBSZGET, &pbs) && pbs == 4096 &&
		!ioctl(fd, BLKGETSIZE64, &bytes) && bytes == 499490816ULL * 512;
}

static int submit_io(void *context, const char *phase, const unsigned char *cdb,
		     unsigned int cdb_len, int direction, void *buffer,
		     unsigned int bytes)
{
	unsigned char sense[96];
	sg_io_hdr_t h;
	int fd = *(int *)context, rc, saved_errno;
	struct io_record *record;

	if (io_count >= 7 || cdb_len > 16) return -1;
	prefix_prepare_io(&h, cdb, cdb_len, direction, buffer, bytes,
			  sense, sizeof(sense));
	errno = 0;
	/* blk_execute_rq waits for command/EH completion. No worker, alarm,
	 * userspace retry, close/reopen or concurrent recovery surrounds this.
	 */
	rc = ioctl(fd, SG_IO, &h);
	saved_errno = errno;
	record = &io_records[io_count++];
	record->phase = phase;
	record->cdb_len = cdb_len;
	memcpy(record->cdb, cdb, cdb_len);
	memcpy(record->sense, sense, sizeof(sense));
	record->completion = h;
	record->rc = rc;
	record->saved_errno = saved_errno;
	return prefix_completion_ok(rc, &h) ? 0 : -1;
}

static void print_io_records(void)
{
	unsigned int n, i;
	for (n = 0; n < io_count; n++) {
		const struct io_record *r = &io_records[n];
		const sg_io_hdr_t *h = &r->completion;
		printf("{\"kind\":\"sg-io\",\"phase\":\"%s\",\"cdb\":\"", r->phase);
		for (i = 0; i < r->cdb_len; i++) printf("%02x", r->cdb[i]);
		printf("\",\"ioctl_rc\":%d,\"errno\":%d,\"status\":%u,\"masked_status\":%u,"
		       "\"msg_status\":%u,\"host_status\":%u,\"driver_status\":%u,\"info\":%u,"
		       "\"residual\":%d,\"sense_bytes\":%u,\"duration_ms\":%u,\"sense\":\"",
		       r->rc, r->saved_errno, h->status, h->masked_status, h->msg_status,
		       h->host_status, h->driver_status, h->info, h->resid, h->sb_len_wr, h->duration);
		for (i = 0; i < h->sb_len_wr && i < sizeof(r->sense); i++) printf("%02x", r->sense[i]);
		printf("\",\"accepted\":%s}\n", prefix_completion_ok(r->rc, h) ? "true" : "false");
	}
}

int main(int argc, char **argv)
{
	unsigned char original[PREFIX_BYTES], extra;
	struct prefix_result r;
	struct stat s;
	struct utsname u;
	struct sigaction action = {0};
	struct __user_cap_header_struct cap_header = { .version = _LINUX_CAPABILITY_VERSION_3 };
	struct __user_cap_data_struct caps[2] = {{0}};
	const char *trial = getenv("SHIBA_DEBUG_TRIAL");
	const char *gate = "cohort";
	int fd = -1, asset = -1, lease = -1, exit_status = 1;
	size_t done = 0;
	struct prefix_transport t = { .submit = submit_io, .context = &fd,
				      .can_begin = target_ready };

	(void)argv;
	if (argc != 1 || !trial || strcmp(trial, "mainline-ufs-bounded-write-73") ||
	    geteuid() || uname(&u) || strcmp(u.release, "7.3.0-rc7-shiba-ufs-prefix1")) goto failed;
	gate = "capability";
	if (syscall(SYS_capget, &cap_header, caps) ||
	    !(caps[CAP_SYS_RAWIO / 32].effective & (1U << (CAP_SYS_RAWIO % 32)))) goto failed;
	gate = "handlers";
	action.sa_handler = request_abort;
	sigemptyset(&action.sa_mask);
	if (sigaction(SIGHUP, &action, NULL) || sigaction(SIGTERM, &action, NULL) ||
	    sigaction(SIGINT, &action, NULL)) goto failed;
	action.sa_handler = SIG_IGN;
	if (sigaction(SIGPIPE, &action, NULL)) goto failed;
	gate = "one-use";
	lease = open("/run/ufs-prefix/transport-once", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (lease < 0) goto failed;
	if (close(lease)) goto failed;
	lease = -1;
	gate = "original";
	asset = open("/etc/shiba/boot-a.prefix", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
	if (asset < 0 || fstat(asset, &s) || !S_ISREG(s.st_mode) ||
	    s.st_uid != 0 || (s.st_mode & 0222) || s.st_size != PREFIX_BYTES) goto failed;
	while (done < PREFIX_BYTES) {
		ssize_t n = read(asset, original + done, PREFIX_BYTES - done);
		if (n <= 0) goto failed;
		done += (size_t)n;
	}
	if (read(asset, &extra, 1) != 0) goto failed;
	if (close(asset)) goto failed;
	asset = -1;
	gate = "read-only-lun";
	fd = open("/dev/sda", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
	if (fd < 0 || !target_ready(&fd)) goto failed;
	prefix_transaction(&t, original, &r);
	print_io_records();
	printf("{\"kind\":\"transaction\",\"partition\":\"boot_a\",\"native_lba\":153478,"
	       "\"native_blocks\":16,\"bytes\":65536,\"original_matches\":%d,\"write_attempted\":%d,"
	       "\"pattern_written\":%d,\"pattern_flushed\":%d,\"pattern_matches\":%d,"
	       "\"restore_written\":%d,\"restore_flushed\":%d,\"restore_matches\":%d,"
	       "\"interrupted\":%d,\"accepted\":%s}\n",
	       r.original_matches, r.write_attempted, r.pattern_written, r.pattern_flushed,
	       r.pattern_matches, r.restore_written, r.restore_flushed, r.restore_matches,
	       r.interrupted, r.accepted ? "true" : "false");
	exit_status = r.accepted ? 0 : 1;
	goto out;
failed:
	printf("{\"kind\":\"transaction\",\"phase\":\"preflight\",\"gate\":\"%s\","
	       "\"accepted\":false,\"write_attempted\":0}\n", gate);
out:
	if (asset >= 0) close(asset);
	if (lease >= 0) close(lease);
	/* Retain this same open description through the entire transaction. */
	if (fd >= 0) close(fd);
	return exit_status;
}
#endif
