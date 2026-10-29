/* One synchronous producer for the separately approved boot_a prefix test. */
#define _GNU_SOURCE
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <scsi/sg.h>

#define PREFIX_BYTES 65536U
#define PREFIX_LBA 153478U

static volatile sig_atomic_t abort_requested;

struct prefix_transport {
	int (*submit)(void *, const char *, const unsigned char *, unsigned int,
		      int, void *, unsigned int);
	void *context;
	int (*can_begin)(void *);
};

struct prefix_result {
	int original_matches, write_attempted;
	int pattern_written, pattern_flushed, pattern_matches;
	int restore_written, restore_flushed, restore_matches;
	int interrupted, accepted;
};

static int prefix_completion_ok(int rc, const sg_io_hdr_t *h)
{
	return rc == 0 && h->status == 0 && h->masked_status == 0 &&
		h->msg_status == 0 && h->host_status == 0 && h->driver_status == 0 &&
		h->info == 0 && h->resid == 0 && h->sb_len_wr == 0;
}

static void prefix_prepare_io(sg_io_hdr_t *h, const unsigned char *cdb,
			      unsigned int cdb_len, int direction, void *buffer,
			      unsigned int bytes, unsigned char *sense,
			      unsigned int sense_bytes)
{
	memset(h, 0, sizeof(*h));
	memset(sense, 0, sense_bytes);
	h->interface_id = 'S';
	h->cmdp = (unsigned char *)cdb;
	h->cmd_len = (unsigned char)cdb_len;
	h->dxfer_direction = direction;
	h->dxferp = buffer;
	h->dxfer_len = bytes;
	h->sbp = sense;
	h->mx_sb_len = (unsigned char)sense_bytes;
	h->timeout = 10000;
}

static int prefix_command(const struct prefix_transport *t, const char *phase,
			  unsigned char opcode, void *buffer)
{
	unsigned char cdb[16] = {0};
	unsigned int i;
	unsigned long long lba = PREFIX_LBA;
	int direction = SG_DXFER_NONE;
	unsigned int length = 10, bytes = 0;

	cdb[0] = opcode;
	if (opcode != 0x35) {
		length = 16;
		bytes = PREFIX_BYTES;
		direction = opcode == 0x88 ? SG_DXFER_FROM_DEV : SG_DXFER_TO_DEV;
		for (i = 0; i < 8; i++) cdb[9 - i] = (unsigned char)(lba >> (i * 8));
		cdb[13] = 16;
	}
	return t->submit(t->context, phase, cdb, length, direction, buffer, bytes);
}

static void prefix_transaction(const struct prefix_transport *t,
			       const unsigned char original[PREFIX_BYTES],
			       struct prefix_result *r)
{
	unsigned char pattern[PREFIX_BYTES], readback[PREFIX_BYTES];
	unsigned int i;

	memset(r, 0, sizeof(*r));
	if (abort_requested) goto done;
	if (prefix_command(t, "original-read", 0x88, readback)) goto done;
	r->original_matches = memcmp(original, readback, PREFIX_BYTES) == 0;
	if (!r->original_matches || abort_requested) goto done;
	if (t->can_begin && !t->can_begin(t->context)) goto done;
	for (i = 0; i < PREFIX_BYTES; i++) pattern[i] = original[i] ^ 0xa5;
	if (abort_requested) goto done;
	r->write_attempted = 1;
	r->pattern_written = !prefix_command(t, "pattern-write", 0x8a, pattern);
	/* Each submit returns only after its synchronous ioctl completes. Never
	 * start a concurrent restore on a host timeout or cancellation request.
	 * Even an error may follow a device write, so always attempt restoration.
	 */
	r->pattern_flushed = !prefix_command(t, "pattern-flush", 0x35, NULL);
	if (r->pattern_written && r->pattern_flushed && !abort_requested &&
	    !prefix_command(t, "pattern-read", 0x88, readback))
		r->pattern_matches = memcmp(pattern, readback, PREFIX_BYTES) == 0;
	r->restore_written = !prefix_command(t, "restore-write", 0x8a,
					     (void *)original);
	r->restore_flushed = !prefix_command(t, "restore-flush", 0x35, NULL);
	if (!prefix_command(t, "restore-read", 0x88, readback))
		r->restore_matches = memcmp(original, readback, PREFIX_BYTES) == 0;
done:
	r->interrupted = !!abort_requested;
	r->accepted = r->original_matches && r->pattern_written &&
		r->pattern_flushed && r->pattern_matches && r->restore_written &&
		r->restore_flushed && r->restore_matches && !r->interrupted;
}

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
