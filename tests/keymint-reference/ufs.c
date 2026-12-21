// SPDX-License-Identifier: GPL-2.0-only
/* Execute the reference UFS command sequencing against an in-memory sink. */
#include <assert.h>
#include <endian.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "storage.h"
#include "ufs-pattern.h"

struct watcher;
static struct ufs_counts counts;
static bool retry;
static unsigned int calls;

/* Run the observer's real filter and callbacks with synthetic SCSI metadata. */
static bool active = true;
enum { SECURITY_PROTOCOL_IN = 0xa2, SECURITY_PROTOCOL_OUT = 0xb5,
       SCSI_W_LUN_BASE = 0xc100, DMA_TO_DEVICE = 1, DMA_FROM_DEVICE = 2,
       DID_OK = 0, DID_REQUEUE = 0x0d, NO_SENSE = 0, UNIT_ATTENTION = 6,
       SAM_STAT_CHECK_CONDITION = 2, UPIU_TRANSACTION_RESPONSE = 0x21,
       MASK_RSP_UPIU_RESULT = 0xffff, MASK_RSP_UPIU_DATA_SEG_LEN = 0xffff, UFS_SENSE_SIZE = 18 };
struct scsi_sense_hdr {
	unsigned char sense_key, asc, ascq, response_code;
	bool deferred, valid;
};
struct scsi_device {
	unsigned int lun;
};
struct scsi_cmnd {
	struct scsi_device *device;
	unsigned int cmd_len, sc_data_direction, result, resid, bytes;
	unsigned char cmnd[12];
	unsigned char *sense_buffer;
	struct scsi_sense_hdr sense;
};
struct ufs_hba;
struct utp_upiu_rsp {
	struct { uint32_t dword_0, dword_1, dword_2; } header;
	struct { uint32_t residual_transfer_count; uint16_t sense_data_len; } sr;
};
struct ufshcd_lrb {
	struct scsi_cmnd *cmd;
	struct utp_upiu_rsp *ucd_rsp_ptr;
	int task_tag;
	uint8_t lun;
};
static struct scsi_cmnd *first_out;
static struct ufs_response pending;
#define be32_to_cpu(x) be32toh(x)
#define be16_to_cpu(x) be16toh(x)
static struct scsi_device device = { .lun = 0xc144 };
#define host_byte(result) (((result) >> 16) & 0xff)
#define scsi_status_is_check_condition(result) (((result) & 0xfe) == 2)
#define scsi_sense_is_deferred(hdr) ((hdr)->deferred)
static bool scsi_command_normalize_sense(const struct scsi_cmnd *cmd,
					 struct scsi_sense_hdr *hdr)
{
	*hdr = cmd->sense;
	return hdr->valid;
}

#define scsi_get_resid(cmd) ((cmd)->resid)
#define scsi_bufflen(cmd) ((cmd)->bytes)
#define spin_lock_irqsave(lock, flags) ((flags) = 0)
#define spin_unlock_irqrestore(lock, flags) ((void)(flags))
static char summary[1024];
#define pr_notice(...) do { \
	size_t used = strlen(summary); \
	int n = snprintf(summary + used, sizeof(summary) - used, __VA_ARGS__); \
	assert(n > 0 && (size_t)n < sizeof(summary) - used); \
} while (0)
#include "observer-ops.h"

static struct utp_upiu_rsp response(unsigned int len, unsigned int resid)
{
	return (struct utp_upiu_rsp){
		.header = { htobe32(0x2120c407), htobe32(2), htobe32(len + 2) },
		.sr = { htobe32(resid), htobe16(len) },
	};
}

static void complete_response(struct scsi_cmnd *cmd, struct utp_upiu_rsp rsp)
{
	struct ufshcd_lrb lrb = { .cmd = cmd, .ucd_rsp_ptr = &rsp, .task_tag = 7, .lun = 0xc4 };

	ufs_complete(NULL, NULL, &lrb);
}

static void first_response(struct scsi_cmnd *cmd, struct utp_upiu_rsp rsp)
{
	counts = (struct ufs_counts){};
	start(NULL, cmd);
	complete_response(cmd, rsp);
	done(NULL, cmd);
	assert(counts.first_reset == 1 && !first_out);
}

static void reset_controls(void)
{
	unsigned char sense[18] = { 0x70, 0, UNIT_ATTENTION, [7] = 10, [12] = 0x29 };
	struct scsi_cmnd cmd = {
		.device = &device, .cmd_len = 12, .sc_data_direction = DMA_TO_DEVICE,
		.cmnd = { 0xb5, 0xec, 0, 1 }, .bytes = 512, .result = 2,
		.sense_buffer = sense,
		.sense = { .valid = true, .response_code = 0x70,
			   .sense_key = UNIT_ATTENTION, .asc = 0x29 },
	};
	struct scsi_cmnd other = cmd;
	struct utp_upiu_rsp rsp = response(18, 0);

	rsp.header.dword_0 = htobe32(0x2100c407);
	first_response(&cmd, rsp);
	assert(counts.reset.matched && counts.reset.zero && !counts.reset.full);
	assert(!counts.reset.underflow && !counts.reset.overflow && counts.reset_q0);
	start(NULL, &cmd);
	complete_response(&cmd, response(18, 512));
	done(NULL, &cmd);
	assert(counts.attention == 2 && counts.first_reset == 1 && counts.reset.zero);

	first_response(&cmd, response(18, 256));
	assert(counts.reset.matched && !counts.reset.zero && !counts.reset.full);
	rsp.header.dword_0 = htobe32(0x2140c407);
	first_response(&cmd, rsp);
	assert(counts.reset.overflow && !counts.reset.underflow);
	for (unsigned int len = 0; len <= 19; len++) {
		first_response(&cmd, response(len, 512));
		assert(counts.reset_sense == (len == 18) && counts.reset_q0 == (len == 18));
	}
	rsp = response(18, 512);
	rsp.header.dword_2 = htobe32(19);
	first_response(&cmd, rsp);
	assert(counts.reset.matched && !counts.reset_sense && !counts.reset_q0);
	cmd.sense.ascq = 1;
	cmd.result = 0x08000002;
	cmd.bytes = 1024;
	first_response(&cmd, response(18, 1024));
	assert(counts.reset_sense && !counts.reset_q0 && !counts.reset_status);
	assert(!counts.reset_one && counts.reset.full);
	cmd = other;
	cmd.sense.response_code = 0x72;
	sense[7] = 0;
	first_response(&cmd, response(8, 512));
	assert(counts.reset_sense && counts.reset_q0);
	first_response(&cmd, response(7, 512));
	assert(!counts.reset_sense && !counts.reset_q0);

	/* An individual mismatch must prevent a strict match, even when the
	 * candidate response reports the expected length and residual.
	 */
	const uint32_t bad[] = { 0x2120c408, 0x2120c507, 0x2220c407 };
	for (unsigned int i = 0; i < sizeof(bad) / sizeof(*bad); i++) {
		rsp = response(8, 512);
		rsp.header.dword_0 = htobe32(bad[i]);
		first_response(&cmd, rsp);
		assert(counts.reset.seen && !counts.reset.matched);
		assert(counts.reset.tag == (i != 0) && counts.reset.echo == (i != 1));
		assert(counts.reset.response == (i != 2));
		assert(counts.reset.full == (i != 2) && counts.reset_q0 == (i != 2));
	}
	rsp = response(8, 512);
	rsp.header.dword_1 = htobe32(0x0102);
	first_response(&cmd, rsp);
	assert(!counts.reset.code && counts.reset.check && !counts.reset.matched);
	assert(counts.reset.full && counts.reset_q0);
	/* Replay the observed classes. The actual nonzero response code
	 * was not recorded. A zero residual cannot establish a short OUT.
	 */
	rsp.header.dword_0 = htobe32(0x2100c407);
	rsp.sr.residual_transfer_count = 0;
	first_response(&cmd, rsp);
	summary[0] = 0;
	report("before-data", &counts);
	assert(strstr(summary, "reset status=1 sense=1 q0=1 one=1\n"));
	assert(strstr(summary, "seen=1 dup=0 lun=1 rsp=1 echo=1 tag=1 code=0 check=1\n"));
	assert(strstr(summary, "upiu=0 under=0 over=0 full=0 zero=1\n"));
	rsp.header.dword_1 = 0;
	first_response(&cmd, rsp);
	assert(!counts.reset.matched && !counts.reset.check && !counts.reset.full);
	assert(counts.hooks == 1 && counts.good == 1 && counts.echoed == 1 && counts.tagged == 1);
	rsp.header.dword_0 = htobe32(0x21000007);
	complete_response(&cmd, rsp);
	rsp.header.dword_0 = htobe32(0x2100c408);
	complete_response(&cmd, rsp);
	assert(counts.hooks == 3 && counts.good == 3 && counts.echoed == 2 && counts.tagged == 2);
	counts = (struct ufs_counts){};
	start(NULL, &cmd);
	complete_response(&other, response(8, 512));
	done(NULL, &cmd);
	assert(counts.first_reset && !counts.reset.matched && !counts.reset.zero);
	assert(counts.hooks == 1 && !counts.reset.seen);
	counts = (struct ufs_counts){};
	start(NULL, &cmd);
	complete_response(&cmd, response(8, 512));
	complete_response(&cmd, response(8, 0));
	done(NULL, &cmd);
	assert(counts.first_reset && !counts.reset.matched);
	assert(counts.reset.duplicate && !counts.reset.zero && !counts.reset.full);
}

/* Include neither the ioctl interface nor a real file descriptor. */
enum { SG_IO, SG_DXFER_TO_DEV, SG_DXFER_FROM_DEV };
enum { GOOD = 0, CHECK_CONDITION = 1 };
typedef struct {
	struct scsi_cmnd cmd;
	unsigned int status, masked_status, driver_status, host_status, sb_len_wr, resid;
	unsigned char sbp[18];
} sg_io_hdr_t;

static void set_sg_io_hdr(sg_io_hdr_t *h, int direction, unsigned char len,
			  unsigned char sense_len, unsigned int size, void *ignored,
			  unsigned char *cdb, void *sense)
{
	assert(len == 12 && cdb[1] == 0xec && !cdb[2] && cdb[3] == 1);
	assert(direction == SG_DXFER_TO_DEV || direction == SG_DXFER_FROM_DEV);
	assert(cdb[0] == (direction == SG_DXFER_TO_DEV ? 0xb5 : 0xa2));
	*h = (sg_io_hdr_t){};
	h->cmd = (struct scsi_cmnd){
		.device = &device, .cmd_len = len, .bytes = size,
		.sc_data_direction = direction == SG_DXFER_TO_DEV ? DMA_TO_DEVICE : DMA_FROM_DEVICE,
	};
	memcpy(h->cmd.cmnd, cdb, sizeof(h->cmd.cmnd));
}

#ifdef SHIBA_QUEUE_TEST
void check_queue_controls(void);
bool check_security_cdb(const uint8_t *cdb, unsigned len, unsigned dir, unsigned bytes);
static unsigned inbound, outbound;
static bool stop_on_denial;
#endif

static int sink(int fd, int op, sg_io_hdr_t *h)
{
	assert(fd == -1 && op == SG_IO);
#ifdef SHIBA_QUEUE_TEST
	/* Check each command independently against NixOS. The original
	 * Android observer below keeps its own synthetic completion status.
	 */
	bool denied = check_security_cdb(h->cmd.cmnd, h->cmd.cmd_len, h->cmd.sc_data_direction,
					 h->cmd.bytes);
	if (h->cmd.sc_data_direction == DMA_TO_DEVICE)
		outbound++;
	else
		inbound++;
	if (stop_on_denial) {
		/* The proposed adapter treats a protection completion as a
		 * terminal transport error. This is a model, not an SG ioctl.
		 */
		assert(denied);
		errno = EACCES;
		return -1;
	}
#endif
	calls++;
	start(NULL, &h->cmd);
	if (retry) {
		/* The kernel sees normalized sense. Supply the corresponding
		 * fixed-format response to the reference proxy's retry policy.
		 */
		retry = false;
		h->cmd.result = h->status = 2;
		h->masked_status = CHECK_CONDITION;
		h->cmd.sense.valid = true;
		h->sb_len_wr = sizeof(h->sbp);
		h->sbp[0] = 0x70;
		h->sbp[2] = h->cmd.sense.sense_key = UNIT_ATTENTION;
		h->sbp[7] = 10;
		h->sbp[12] = h->cmd.sense.asc = 0x29;
		h->cmd.sense.response_code = 0x70;
		h->cmd.sense_buffer = h->sbp;
		complete_response(&h->cmd, response(h->sb_len_wr, h->cmd.bytes));
	} else {
		struct utp_upiu_rsp good = { .header.dword_0 = htobe32(0x2100c407) };

		complete_response(&h->cmd, good);
	}
	done(NULL, &h->cmd);
	return 0;
}

static void ignore_log(const char *format, ...) {}

#define ioctl sink
#define TEMP_FAILURE_RETRY(expr) (expr)
#define ALOGE ignore_log
#define ALOGD ignore_log
#define ALOGW ignore_log
#define log_buf(...) ((void)0)
#define watch_progress(...) ((void)0)
#define acquire_wake_lock(...) 0
#define release_wake_lock(...) 0
static unsigned char read_buf[4096];
#include "ufs-ops.h"

#ifdef SHIBA_QUEUE_CLIENT
void check_denied_probe(const void *body, size_t length)
{
	struct {
		struct storage_rpmb_send_req header;
		uint8_t payload[512];
	} request;

	assert(length == sizeof(request));
	memcpy(&request, body, length);
	assert(!request.header.reliable_write_size && request.header.write_size == 512);
	assert(request.header.read_size == 512 && !request.header.__reserved);
	assert(!inbound && !outbound);
	stop_on_denial = true;
	int rc = send_ufs_rpmb_req(-1, &request.header, NULL);

	assert(rc == -1 && errno == EACCES && outbound == 1 && !inbound);
	stop_on_denial = false;
}
#endif

static void request(unsigned int reliable, unsigned int reads)
{
	struct {
		struct storage_rpmb_send_req header;
		uint8_t unused[4096];
	} req = { .header = {
		.reliable_write_size = reliable * 512,
		.write_size = 512,
		.read_size = reads * 512,
	} };

	calls = 0;
	assert(send_ufs_rpmb_req(-1, &req.header, NULL) == 0);
}

#ifdef SHIBA_QUEUE_CLIENT
int observer_controls(void)
#else
int main(void)
#endif
{
	active = false;
	request(0, 1);
	active = true;
	device.lun = 0;
	request(1, 1);
	device.lun = 0xc144;
	assert(!counts.errors && !counts.single && !counts.paired && !ufs_incomplete(&counts));

	request(0, 1);
	assert(calls == 2 && counts.single == 1);
	request(0, 4);
	assert(calls == 2 && counts.single == 2);
	request(1, 1);
	assert(calls == 3 && counts.paired == 1);
	request(4, 1);
	assert(calls == 3 && counts.paired == 2);
	request(0, 2);
	assert(calls == 2 && counts.single == 3);
	assert(counts.singles.one == 1 && counts.singles.two == 1 && counts.singles.larger == 1);
	assert(counts.pairs.one == 2 && !counts.pairs.two && !counts.pairs.larger);
	assert(!counts.errors && !ufs_incomplete(&counts));
	report("after-data", &counts);
	assert(!strcmp(summary, "shiba-ufs after-data s=1/1/1 p=2/0/0 d=0/0/0\n"
		       "shiba-ufs after-data single=3 paired=2 errors=0 incomplete=0\n"
		       "shiba-ufs after-data hooks=12 good=12 echoed=12 tagged=12\n"));

	/* Retrying the first OUT of a read also takes three commands. */
	retry = true;
	request(0, 1);
	assert(calls == 3 && counts.single == 3 && counts.paired == 2);
	assert(counts.errors == 1 && !ufs_incomplete(&counts));
	assert(counts.attention == 1 && !counts.first_reset);
	assert(counts.discarded_one == 1 && !counts.discarded_two);
	request(0, 1);
	assert(counts.single == 4 && counts.errors == 1);
	assert(counts.singles.one == 2 && counts.suffixes.one == 1);

	/* A first-command attention can precede either request pattern.
	 * Preserve the suffix without treating either as a clean group.
	 */
	for (unsigned int reliable = 0; reliable <= 1; reliable++) {
		counts = (struct ufs_counts){};
		retry = true;
		request(reliable, reliable ? 1 : 2);
		assert(calls == 3 + reliable && counts.errors == 1);
		assert(counts.attention == 1 && counts.first_reset == 1);
		assert(counts.discarded_one == !reliable && counts.discarded_two == reliable);
		assert(!counts.single && !counts.paired && !ufs_incomplete(&counts));
		summary[0] = 0;
		report("before-data", &counts);
		assert(strstr(summary, "before-data s=0/0/0 p=0/0/0 "));
		assert(strstr(summary, reliable ? "d=1/0/0\n" : "d=0/1/0\n"));
		assert(strstr(summary, "single=0 paired=0 errors=1 incomplete=0\n"));
		assert(strstr(summary, "ua=1 first_reset=1 "));
		assert(strstr(summary, "reset status=1 sense=1 q0=1 one=1\n"));
		assert(strstr(summary, "seen=1 dup=0 lun=1 rsp=1 echo=1 tag=1 code=1 check=1\n"));
		assert(counts.hooks == calls && counts.good == calls - 1);
		assert(strstr(summary, "upiu=1 under=1 over=0 full=1 zero=0\n"));
		assert(strstr(summary, reliable ? "suffix1=0 suffix2=1\n" : "suffix1=1 suffix2=0\n"));
	}

	reset_controls();
	struct scsi_cmnd cmd = {
		.device = &device, .cmd_len = 12, .sc_data_direction = DMA_TO_DEVICE,
		.cmnd = { 0xb5, 0xec, 0, 1 },
	};
	counts = (struct ufs_counts){};
	start(NULL, &cmd);
	rejected(NULL, &cmd, 1);
	start(NULL, &cmd);
	timed_out(NULL, &cmd);
	start(NULL, &cmd);
	cmd.resid = 1;
	done(NULL, &cmd);
	cmd.cmnd[3] = 2;
	start(NULL, &cmd);
	assert(counts.errors == 4 && !counts.single && !counts.paired);
	assert(counts.rejected == 1 && counts.timed_out == 1);
	assert(counts.residual == 1 && counts.bad_cmd == 1);

	/* Stale, deferred or invalid sense must never count as attention. */
	cmd.cmnd[3] = 1;
	cmd.sense.sense_key = UNIT_ATTENTION;
	cmd.result = 2;
	start(NULL, &cmd);
	done(NULL, &cmd);
	cmd.sense.valid = true;
	cmd.sense.deferred = true;
	start(NULL, &cmd);
	done(NULL, &cmd);
	cmd.sense.deferred = false;
	cmd.result = 0x10002;
	start(NULL, &cmd);
	done(NULL, &cmd);
	cmd.result = 8;
	start(NULL, &cmd);
	done(NULL, &cmd);
	cmd.result = 2;
	cmd.sense.sense_key = 5;
	start(NULL, &cmd);
	done(NULL, &cmd);
	assert(counts.errors == 9 && counts.status == 5 && counts.residual == 1);
	assert(!counts.attention && !counts.first_reset);

	/* A different unit attention is not the reset retry condition. */
	counts = (struct ufs_counts){};
	cmd.sense.sense_key = UNIT_ATTENTION;
	cmd.sense.asc = 0x28;
	start(NULL, &cmd);
	done(NULL, &cmd);
	const uint8_t other[] = { 0x72, UNIT_ATTENTION, 0x28, 0 };
	assert(check_scsi_sense(other, sizeof(other)) == SCSI_RES_ERR);
	assert(counts.attention == 1 && !counts.first_reset);
	sg_io_hdr_t check = {
		.status = 2, .masked_status = CHECK_CONDITION,
		.sb_len_wr = 4, .sbp = { 0x72, UNIT_ATTENTION, 0x29, 0 },
	};
	int remaining = 1;
	assert(check_sg_io_hdr(&check, &remaining) == SCSI_RES_RETRY && !remaining);
	assert(check_sg_io_hdr(&check, &remaining) == SCSI_RES_ERR);
	check = (sg_io_hdr_t){ .host_status = DID_REQUEUE };
	assert(check_sg_io_hdr(&check, &remaining) == SCSI_RES_RETRY);
	cmd.result = DID_REQUEUE << 16;
	start(NULL, &cmd);
	done(NULL, &cmd);
	assert(counts.requeue == 1 && counts.errors == 2);

	/* Reject overlaps, unmatched completions, missing OUT, and overflow. */
	const enum ufs_event bad[][6] = {
		{ OUT_START, OUT_START },
		{ OUT_START, IN_DONE },
		{ IN_DONE },
		{ IN_START, IN_DONE },
		{ OUT_START, OUT_DONE, OUT_START, OUT_DONE, OUT_START, OUT_DONE },
	};
	const int lengths[] = { 2, 2, 1, 2, 6 };
	for (unsigned int i = 0; i < sizeof(lengths) / sizeof(*lengths); i++) {
		counts = (struct ufs_counts){};
		for (int j = 0; j < lengths[i]; j++)
			ufs_event(&counts, bad[i][j], 512);
		assert(counts.errors && !counts.single && !counts.paired);
		assert(counts.errors == counts.sequence);
	}
	counts = (struct ufs_counts){};
	ufs_event(&counts, OUT_START, 0);
	assert(ufs_incomplete(&counts));
	ufs_event(&counts, OUT_DONE, 0);
	assert(ufs_incomplete(&counts));
	ufs_event(&counts, IN_START, 0);
	assert(ufs_incomplete(&counts));
	counts = (struct ufs_counts){};
	ufs_event(&counts, UFS_SPLIT, 0);
	assert(counts.errors == 1 && counts.split == 1 && ufs_incomplete(&counts));
	summary[0] = 0;
	report("after-data", &counts);
	assert(strstr(summary, "errors=1 incomplete=1\n") && strstr(summary, "split=1\n"));
	request(0, 1);
	assert(counts.discarded_one == 1 && !counts.single && !ufs_incomplete(&counts));
	assert(counts.suffixes.one == 1 && !counts.singles.one);

	/* A short transfer cannot be reclassified by subtracting its residual. */
	const unsigned int lengths_in[] = { 0, 513, 1024 };
	for (unsigned int i = 0; i < sizeof(lengths_in) / sizeof(*lengths_in); i++) {
		counts = (struct ufs_counts){};
		ufs_event(&counts, OUT_START, 0);
		ufs_event(&counts, OUT_DONE, 0);
		cmd = (struct scsi_cmnd){
			.device = &device, .cmd_len = 12, .sc_data_direction = DMA_FROM_DEVICE,
			.cmnd = { 0xa2, 0xec, 0, 1 }, .bytes = lengths_in[i],
			.resid = lengths_in[i] == 1024 ? 512 : 0,
		};
		start(NULL, &cmd);
		done(NULL, &cmd);
		assert(counts.errors == 1 && ufs_incomplete(&counts));
		assert(cmd.resid ? counts.residual == 1 : counts.bad_cmd == 1);
		assert(!counts.single && !counts.paired);
		assert(!counts.singles.one && !counts.singles.two && !counts.singles.larger);
	}
	puts("Trusty UFS command patterns, response sizes, errors, retries and split groups passed");
#ifdef SHIBA_QUEUE_TEST
	check_queue_controls();
	assert(outbound && inbound);
	printf("Shiba UFS queue refused all %u OUT and %u IN reference commands before DMA\n",
	       outbound, inbound);
#endif
	return 0;
}
