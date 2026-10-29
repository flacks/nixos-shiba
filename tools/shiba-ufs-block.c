/* Normal block data I/O with explicit checked SCSI flushes and bounded records. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include "shiba-ufs-prefix-core.h"

#define BLOCK_PREFIX_OFFSET ((off_t)PREFIX_LBA * 4096)
#define BLOCK_MAX_RECORDS 9

struct block_record {
	const char *phase, *operation;
	long long result;
	int saved_errno, accepted;
	unsigned int bytes;
	off_t offset;
	unsigned char cdb[10], sense[96];
	sg_io_hdr_t completion;
};

struct block_transport {
	int fd;
	void *aligned;
	unsigned int record_count;
	struct block_record records[BLOCK_MAX_RECORDS];
};

static int block_fd_flags_valid(int fd)
{
	int flags = fcntl(fd, F_GETFL);

	return flags >= 0 && (flags & O_ACCMODE) == O_RDWR && (flags & O_DIRECT) &&
		!(flags & (O_APPEND | O_SYNC | O_DSYNC | O_NONBLOCK | O_ASYNC));
}

static struct block_record *block_next_record(struct block_transport *t,
		const char *phase, const char *operation)
{
	struct block_record *r;

	if (t->record_count >= BLOCK_MAX_RECORDS) return NULL;
	r = &t->records[t->record_count++];
	memset(r, 0, sizeof(*r));
	r->phase = phase;
	r->operation = operation;
	return r;
}

static int block_direct_io(struct block_transport *t, const char *phase,
			   int write, void *buffer)
{
	struct block_record *r = block_next_record(t, phase, write ? "pwrite" : "pread");
	ssize_t result;

	if (!r) return -1;
	r->offset = BLOCK_PREFIX_OFFSET;
	r->bytes = PREFIX_BYTES;
	if (write) memcpy(t->aligned, buffer, PREFIX_BYTES);
	errno = 0;
	/* One synchronous call. No retry/timeout/descriptor replacement, including
	 * a short result or EINTR; the sequence still restores after a possible write.
	 */
	result = write ? pwrite(t->fd, t->aligned, PREFIX_BYTES, BLOCK_PREFIX_OFFSET)
		       : pread(t->fd, t->aligned, PREFIX_BYTES, BLOCK_PREFIX_OFFSET);
	r->result = result;
	r->saved_errno = errno;
	r->accepted = result == PREFIX_BYTES && !r->saved_errno;
	if (!write && r->accepted) memcpy(buffer, t->aligned, PREFIX_BYTES);
	return r->accepted ? 0 : -1;
}

static int block_flush(struct block_transport *t, const char *phase,
		       const unsigned char *cdb)
{
	struct block_record *data, *scsi;
	sg_io_hdr_t h;
	unsigned char sense[96];
	int result;

	/* Reserve both slots before either operation. The sequence uses at most
	 * nine records; no allocation or diagnostic output can delay restoration.
	 */
	if (t->record_count > BLOCK_MAX_RECORDS - 2) return -1;
	data = block_next_record(t, phase, "fdatasync");
	scsi = block_next_record(t, phase, "SG_IO");
	errno = 0;
	result = fdatasync(t->fd);
	data->result = result;
	data->saved_errno = errno;
	data->accepted = !result && !data->saved_errno;
	/* fdatasync may emit no SCSI command when WCE=0. Always issue the explicit
	 * synchronous whole-LUN flush, even after fdatasync failure. Only return
	 * after both calls retire; preserve either failure in the aggregate result.
	 */
	prefix_prepare_io(&h, cdb, 10, SG_DXFER_NONE, NULL, 0, sense, sizeof(sense));
	errno = 0;
	result = ioctl(t->fd, SG_IO, &h);
	scsi->result = result;
	scsi->saved_errno = errno;
	memcpy(scsi->cdb, cdb, sizeof(scsi->cdb));
	memcpy(scsi->sense, sense, sizeof(sense));
	scsi->completion = h;
	scsi->accepted = prefix_completion_ok(result, &h) && !scsi->saved_errno;
	return data->accepted && scsi->accepted ? 0 : -1;
}

static int block_submit_io(void *context, const char *phase,
		const unsigned char *cdb, unsigned int length, int direction,
		void *buffer, unsigned int bytes)
{
	struct block_transport *t = context;
	unsigned char expected[16] = {0};
	unsigned int i;
	unsigned long long lba = PREFIX_LBA;

	if (t->fd < 0 || !block_fd_flags_valid(t->fd) ||
	    !t->aligned || (uintptr_t)t->aligned % 4096) return -1;
	/* The shared engine's CDB is a logical request here: READ/WRITE are
	 * translated to real block syscalls. Only SYNCHRONIZE CACHE reaches SG_IO.
	 * Never report a manufactured CDB as a data command observed on the wire.
	 */
	if (length == 10 && cdb[0] == 0x35 && direction == SG_DXFER_NONE &&
	    !buffer && !bytes) {
		expected[0] = 0x35;
		if (memcmp(cdb, expected, 10)) return -1;
		return block_flush(t, phase, cdb);
	}
	if (length != 16 || (cdb[0] != 0x88 && cdb[0] != 0x8a) ||
	    !buffer || bytes != PREFIX_BYTES ||
	    direction != (cdb[0] == 0x88 ? SG_DXFER_FROM_DEV : SG_DXFER_TO_DEV)) return -1;
	expected[0] = cdb[0];
	for (i = 0; i < 8; i++) expected[9 - i] = (unsigned char)(lba >> (i * 8));
	expected[13] = 16;
	if (memcmp(cdb, expected, sizeof(expected))) return -1;
	return block_direct_io(t, phase, cdb[0] == 0x8a, buffer);
}

static void block_print_records(const struct block_transport *t)
{
	unsigned int n, i;

	for (n = 0; n < t->record_count; n++) {
		const struct block_record *r = &t->records[n];
		const sg_io_hdr_t *h = &r->completion;
		printf("{\"kind\":\"%s\",\"phase\":\"%s\",\"operation\":\"%s\","
		       "\"result\":%lld,\"errno\":%d,\"bytes\":%u,\"offset\":%lld",
		       !strcmp(r->operation, "SG_IO") ? "sg-io" : "block-io",
		       r->phase, r->operation, r->result, r->saved_errno,
		       r->bytes, (long long)r->offset);
		if (!strcmp(r->operation, "SG_IO")) {
			printf(",\"cdb\":\"");
			for (i = 0; i < sizeof(r->cdb); i++) printf("%02x", r->cdb[i]);
			printf("\",\"status\":%u,\"masked_status\":%u,\"msg_status\":%u,"
			       "\"host_status\":%u,\"driver_status\":%u,\"info\":%u,\"residual\":%d,"
			       "\"sense_bytes\":%u,\"duration_ms\":%u,\"sense\":\"",
			       h->status, h->masked_status, h->msg_status, h->host_status,
			       h->driver_status, h->info, h->resid, h->sb_len_wr, h->duration);
			for (i = 0; i < h->sb_len_wr && i < sizeof(r->sense); i++) printf("%02x", r->sense[i]);
			printf("\"");
		}
		printf(",\"accepted\":%s}\n", r->accepted ? "true" : "false");
	}
}

#ifndef SHIBA_UFS_BLOCK_TEST
#include <linux/capability.h>
#include <linux/fs.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/utsname.h>
#include <time.h>

static void block_request_abort(int signal_number)
{
	(void)signal_number;
	abort_requested = 1;
}

static int block_target_ready(void *context)
{
	struct block_transport *t = context;
	int ro = 1, lbs = 0, pbs = 0;
	unsigned long long bytes = 0;
	struct timespec now;
	struct stat s;

	return block_fd_flags_valid(t->fd) &&
		!clock_gettime(CLOCK_BOOTTIME, &now) && now.tv_sec < 60 &&
		!fstat(t->fd, &s) && S_ISBLK(s.st_mode) && s.st_rdev == makedev(8, 0) &&
		!ioctl(t->fd, BLKROGET, &ro) && ro == 0 &&
		!ioctl(t->fd, BLKSSZGET, &lbs) && lbs == 4096 &&
		!ioctl(t->fd, BLKPBSZGET, &pbs) && pbs == 4096 &&
		!ioctl(t->fd, BLKGETSIZE64, &bytes) && bytes == 499490816ULL * 512;
}

int main(int argc, char **argv)
{
	unsigned char original[PREFIX_BYTES], extra;
	struct block_transport backend = { .fd = -1 };
	struct prefix_transport transport = { .submit = block_submit_io,
		.context = &backend, .can_begin = block_target_ready };
	struct prefix_result result;
	struct stat s;
	struct utsname u;
	struct sigaction action = {0};
	struct __user_cap_header_struct cap_header = { .version = _LINUX_CAPABILITY_VERSION_3 };
	struct __user_cap_data_struct caps[2] = {{0}};
	const char *trial = getenv("SHIBA_DEBUG_TRIAL");
	const char *gate = "cohort";
	int asset = -1, lease = -1, exit_status = 1;
	size_t done = 0;

	(void)argv;
	if (argc != 1 || !trial || strcmp(trial, "mainline-ufs-block-write-75") ||
	    geteuid() || uname(&u) || strcmp(u.release, "7.3.0-rc7-shiba-ufs-block1")) goto failed;
	gate = "capability";
	if (syscall(SYS_capget, &cap_header, caps) ||
	    !(caps[CAP_SYS_RAWIO / 32].effective & (1U << (CAP_SYS_RAWIO % 32)))) goto failed;
	gate = "handlers";
	action.sa_handler = block_request_abort;
	sigemptyset(&action.sa_mask);
	if (sigaction(SIGHUP, &action, NULL) || sigaction(SIGTERM, &action, NULL) ||
	    sigaction(SIGINT, &action, NULL)) goto failed;
	action.sa_handler = SIG_IGN;
	if (sigaction(SIGPIPE, &action, NULL)) goto failed;
	gate = "one-use";
	lease = open("/run/ufs-block/transport-once", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (lease < 0 || close(lease)) goto failed;
	lease = -1;
	gate = "buffers";
	if (posix_memalign(&backend.aligned, 4096, PREFIX_BYTES)) goto failed;
	gate = "original";
	asset = open("/etc/shiba/boot-a.prefix", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
	if (asset < 0 || fstat(asset, &s) || !S_ISREG(s.st_mode) ||
	    s.st_uid != 0 || (s.st_mode & 0222) || s.st_size != PREFIX_BYTES) goto failed;
	while (done < PREFIX_BYTES) {
		ssize_t count = read(asset, original + done, PREFIX_BYTES - done);
		if (count <= 0) goto failed;
		done += (size_t)count;
	}
	if (read(asset, &extra, 1) != 0 || close(asset)) goto failed;
	asset = -1;
	gate = "normal-lun";
	/* One description, exclusive block claim and direct I/O; never reopen,
	 * clear RO, fall back to buffered writes or change flags after mutation.
	 */
	backend.fd = open("/dev/sda", O_RDWR | O_DIRECT | O_EXCL | O_NOFOLLOW | O_CLOEXEC);
	if (backend.fd < 0 || !block_target_ready(&backend)) goto failed;
	prefix_transaction(&transport, original, &result);
	block_print_records(&backend);
	printf("{\"kind\":\"transaction\",\"transport\":\"normal-block\",\"partition\":\"boot_a\","
	       "\"native_lba\":153478,\"native_blocks\":16,\"bytes\":65536,\"original_matches\":%d,"
	       "\"write_attempted\":%d,\"pattern_written\":%d,\"pattern_flushed\":%d,"
	       "\"pattern_matches\":%d,\"restore_written\":%d,\"restore_flushed\":%d,"
	       "\"restore_matches\":%d,\"interrupted\":%d,\"accepted\":%s}\n",
	       result.original_matches, result.write_attempted, result.pattern_written,
	       result.pattern_flushed, result.pattern_matches, result.restore_written,
	       result.restore_flushed, result.restore_matches, result.interrupted,
	       result.accepted ? "true" : "false");
	exit_status = result.accepted ? 0 : 1;
	goto out;
failed:
	printf("{\"kind\":\"transaction\",\"transport\":\"normal-block\",\"phase\":\"preflight\","
	       "\"gate\":\"%s\",\"write_attempted\":0,\"accepted\":false}\n", gate);
out:
	if (asset >= 0 && close(asset)) exit_status = 1;
	if (lease >= 0 && close(lease)) exit_status = 1;
	if (backend.fd >= 0 && close(backend.fd)) exit_status = 1;
	free(backend.aligned);
	if (fflush(stdout)) exit_status = 1;
	return exit_status;
}
#endif
