// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the probe's exact CDB and call limit through the real queue policy.
 * The SCSI host, replies, and all completions remain in memory.
 */
#include <errno.h>
#include <stddef.h>
#include "ufs-queue.c"
#include "ufs-status.h"

enum {
	HZ = 250, REQ_OP_DRV_IN = 1, UNIT_ATTENTION = 6,
	RQF_QUIET = 2,
};
typedef int atomic_t;
#define ATOMIC_INIT(x) (x)
#define noinline __attribute__((noinline))
#define READ_ONCE(x) (x)
#define pr_info printf
#define le16_to_cpu(x) le16toh(x)
static int atomic_xchg(int *value, int next)
{
	int prior = *value;

	*value = next;
	return prior;
}

struct scsi_sense_hdr {
	u8 response_code, sense_key, asc, ascq;
};
struct request {
	struct scsi_cmnd cmd;
	unsigned int timeout, rq_flags;
};
#define blk_mq_rq_to_pdu(rq) (&(rq)->cmd)
#define IS_ERR(ptr) ((ptr) == NULL)
#define PTR_ERR(ptr) (-ENOMEM)

enum fault {
	NORMAL, BUSY, RECOVERING, NO_MEMORY, BEFORE_ARM, BEFORE_QUEUE, IN_FLIGHT,
	AFTER_COMPLETION, BETWEEN_REQUESTS, LOST_COMPLETION, WRONG_COMPLETION,
	SECOND_RESET, SECOND_LOST, REPEATED_NOTICE,
};
struct result {
	int status, resid;
	struct scsi_sense_hdr sense;
	unsigned int expected;
	enum fault fault;
};
static const struct result cases[] = {
	{ .expected = 2 },
	{ 2, 0, { 0x70, 6, 0x29, 0 }, 2, NORMAL },
	{ 2, 0, { 0x72, 6, 0x29, 0 }, 2, NORMAL },
	{ 2, 0, { 0x71, 6, 0x29, 0 }, 1, NORMAL },
	{ 2, 0, { 0x73, 6, 0x29, 0 }, 1, NORMAL },
	{ 2, 0, { 0x70, 6, 0x29, 1 }, 1, NORMAL },
	{ 2, 0, { 0x70, 6, 0x28, 0 }, 1, NORMAL },
	{ 2, 0, { 0x70, 5, 0x29, 0 }, 1, NORMAL },
	{ 0x10002, 0, { 0x70, 6, 0x29, 0 }, 1, NORMAL },
	{ 0, 0, { 0x70, 6, 0x29, 0 }, 1, NORMAL },
	{ .resid = 1, .expected = 1 },
	{ .status = -ETIMEDOUT, .expected = 1 },
	{ .status = 2, .expected = 1 },
	{ .fault = BUSY },
	{ .fault = RECOVERING },
	{ .fault = NO_MEMORY },
	{ .fault = BEFORE_ARM },
	{ .fault = BEFORE_QUEUE },
	{ .fault = IN_FLIGHT, .expected = 1 },
	{ .fault = AFTER_COMPLETION, .expected = 1 },
	{ .fault = BETWEEN_REQUESTS, .expected = 1 },
	{ .fault = LOST_COMPLETION, .expected = 1 },
	{ .fault = WRONG_COMPLETION, .expected = 1 },
	{ .fault = SECOND_RESET, .expected = 2 },
	{ .fault = SECOND_LOST, .expected = 2 },
	{ 2, 0, { 0x70, 6, 0x29, 0 }, 2, REPEATED_NOTICE },
};
static const struct result *reply;
static unsigned int calls, allocated, freed;
static struct device controller = { "/shiba-ufs-handoff/ufs@13200000" };
static struct Scsi_Host host = { .hba.dev = &controller };
static struct scsi_device dev = { .request_queue = &dev };
static struct request request;

struct queue_limits { unsigned int dma_alignment, dma_pad_mask; };
struct request_queue { struct queue_limits limits; };
#include "geometry.h"

static void geometry(void)
{
	struct request_queue q = { .limits.dma_alignment = 511 };
	struct device other = { "/wrong-controller" };
	struct ufs_hba hba = { .dev = &controller, .quirks = ZUMAPRO_QUIRKS };
	struct scsi_device sdev = { .request_queue = &q };

	/* Wrong LUN, alias and wrong controller must all be silent. */
	shiba_ufs_geometry_test(&hba, &sdev);
	sdev.lun = ufshcd_upiu_wlun_to_scsi_wlun(UFS_UPIU_RPMB_WLUN) | 0x80;
	shiba_ufs_geometry_test(&hba, &sdev);
	sdev.lun &= ~0x80;
	hba.dev = &other;
	shiba_ufs_geometry_test(&hba, &sdev);
	hba.dev = &controller;
	for (unsigned int i = 0; i <= UINT8_MAX; i++) {
		hba.dev_info.rpmb_region_size[0] = i;
		shiba_ufs_geometry_test(&hba, &sdev);
	}
	hba.dev_info.rpmb_region_size[0] = 128;
	for (unsigned int i = 0; i < 5; i++) {
		hba.dev_info.b_advanced_rpmb_en = i == 0;
		hba.mcq_enabled = i == 1;
		hba.quirks = i == 2 ? UFSHCD_QUIRK_PRDT_BYTE_GRAN : ZUMAPRO_QUIRKS;
		q.limits.dma_alignment = i == 3 ? 4095 : 511;
		q.limits.dma_pad_mask = i == 4 ? 1023 : 3;
		shiba_ufs_geometry_test(&hba, &sdev);
	}
	assert(!allocated && !calls);
}

static int scsi_device_busy(struct scsi_device *sdev)
{
	assert(sdev == &dev);
	return reply->fault == BUSY;
}

static void *reset(void *arg)
{
	shiba_ready_revoke(arg);
	return NULL;
}

static void interrupt_owner(void)
{
	pthread_t thread;

	assert(!pthread_create(&thread, NULL, reset, &host.hba));
	assert(!pthread_join(thread, NULL));
	assert(host.hba.shiba_ready.phase == SHIBA_CLOSED && !host.hba.shiba_ready.cmd);
}

static struct request *scsi_alloc_request(void *queue, int op, int flags)
{
	assert(queue == &dev && op == REQ_OP_DRV_IN && !flags);
	assert(allocated == freed && allocated < 2);
	if (reply->fault == NO_MEMORY)
		return NULL;
	if (reply->fault == BEFORE_ARM)
		interrupt_owner();
	allocated++;
	/* Reuse the same command address for the second request. */
	request = (struct request){ .cmd = {
		.device = &dev, .passthrough = true, .sc_data_direction = DMA_NONE,
		.allowed = -1,
	} };
	memset(request.cmd.cmnd, 0xff, sizeof(request.cmd.cmnd));
	return &request;
}

static void blk_mq_free_request(struct request *rq)
{
	assert(rq == &request && !host.hba.shiba_ready.cmd);
	assert(++freed == allocated);
	if (reply->fault == BETWEEN_REQUESTS)
		interrupt_owner();
}

static void scsi_normalize_sense(u8 *buf, int len, struct scsi_sense_hdr *hdr)
{
	assert(!hdr->response_code && len == sizeof(*hdr));
	memcpy(hdr, buf, sizeof(*hdr));
}

static unsigned check_status(void)
{
	const unsigned profiles[] = { ZUMAPRO_QUIRKS, GS101_QUIRKS };
	unsigned tested = 0;

	assert(OCS_SUCCESS == 0 && OCS_MISMATCH_RESP_UPIU_SIZE == 4 && MASK_OCS == 15);
	assert(!(ZUMAPRO_QUIRKS & UFSHCD_QUIRK_BROKEN_OCS_FATAL_ERROR));
	assert(GS101_QUIRKS & UFSHCD_QUIRK_BROKEN_OCS_FATAL_ERROR);
	for (unsigned profile = 0; profile < 2; profile++) {
		struct ufs_hba hba = { .quirks = profiles[profile] };

		for (unsigned mcq = 0; mcq < 2; mcq++) {
			for (unsigned ocs = 0; ocs <= MASK_OCS; ocs++) {
				struct utp_transfer_req_desc desc = {};
				struct cq_entry entry = { .overall_status = 0x80 | ocs };
				struct cq_entry *cqe = mcq ? &entry : NULL;
				struct utp_upiu_rsp rsp = {
					.header.transaction_code = UPIU_TRANSACTION_RESPONSE,
				};
				struct ufshcd_lrb lrb = { &rsp, &desc };
				struct scsi_cmnd cmd = { .lrb = &lrb };
				int expected = 0;

				/* With a CQE, give the unused UTRD a different status. */
				desc.header.ocs = 0x80 | (mcq ? ocs ^ MASK_OCS : ocs);
				if (ocs == OCS_ABORTED || ocs == OCS_INVALID_COMMAND_STATUS)
					expected = DID_REQUEUE << 16;
				else if (ocs)
					expected = DID_ERROR << 16;
				assert(ufshcd_get_tr_ocs(&lrb, cqe) == ocs);
				assert(ufshcd_transfer_rsp_status(&hba, &cmd, cqe) == expected);
				tested++;
				rsp.header.response = 1;
				rsp.header.status = SAM_STAT_CHECK_CONDITION;
				rsp.header.data_segment_length = htobe16(20);
				rsp.sr.sense_data_len = htobe16(18);
				rsp.sr.sense_data[0] = 0x70;
				if (profile || !ocs)
					expected = SAM_STAT_CHECK_CONDITION;
				assert(ufshcd_transfer_rsp_status(&hba, &cmd, cqe) == expected);
				assert(cmd.sense_buffer[0] == (expected == SAM_STAT_CHECK_CONDITION ? 0x70 : 0));
				assert(ufshcd_get_tr_ocs(&lrb, cqe) == ocs);
				tested++;
			}
		}
	}
	return tested;
}

static struct utp_transfer_req_desc trd;
static unsigned mode;
_Static_assert(sizeof(struct utp_transfer_req_desc) == 32, "UTRD layout");
_Static_assert(sizeof(struct cq_entry) == 32, "CQE layout");

#include "ready-marker.h"

static void issue(struct ufs_hba *hba, struct scsi_cmnd *cmd)
{
	struct ufshcd_lrb lrb = { .utr_descriptor_ptr = &trd };
	unsigned unit = hba->quirks & UFSHCD_QUIRK_PRDT_BYTE_GRAN ? 1 : 4;

	trd.response_upiu_length = htole16(ALIGNED_UPIU_SIZE / unit);
#define scsi_cmd_priv(cmd) (&lrb)
#include "ready-issue.h"
#undef scsi_cmd_priv
	assert(le16toh(trd.response_upiu_length) == ALIGNED_UPIU_SIZE / unit);
}

static void complete(struct ufs_hba *hba, struct scsi_cmnd *cmd)
{
	unsigned len = cmd->result == SAM_STAT_CHECK_CONDITION ?
		       (cmd->sense_buffer[0] == 0x72 ? 8 : 18) : 0;
	int task_tag = 9;
	struct utp_upiu_rsp response = {
		.header = {
			.transaction_code = UPIU_TRANSACTION_RESPONSE,
			.lun = UFS_UPIU_RPMB_WLUN,
			.task_tag = task_tag,
			.response = len == 18,
			.status = cmd->result,
			.data_segment_length = htobe16(len ? 2 + len : 0),
		},
		.sr = {
			.residual_transfer_count = htobe32(cmd->resid_len),
			/* A missing segment must not expose stale descriptor bytes. */
			.sense_data_len = htobe16(len ? len : 0xff),
		},
	};
	struct ufshcd_lrb lrb = { &response, &trd }, *lrbp = &lrb;
	struct cq_entry entry = { .response_upiu_length = trd.response_upiu_length };
	struct cq_entry *cqe = hba->mcq_enabled ? &entry : NULL;
	unsigned bytes = 32 + (len ? 2 + len : 0);
	union {
		struct utp_upiu_rsp rsp;
		u8 raw[ALIGNED_UPIU_SIZE];
	} slot;

	bool owned = hba->shiba_ready.phase == SHIBA_DISPATCHED && hba->shiba_ready.cmd == cmd;

	/* A foreign or revoked command gets the normal response clear. */
	memset(&slot, 0x55, sizeof(slot));
	shiba_ready_init_response(hba, cmd, &slot.rsp);
	for (size_t i = 0; i < sizeof(slot.raw); i++) {
		u8 expected = owned ? shiba_ready_marker(i) : (i < sizeof(response) ? 0 : 0x55);

		assert(slot.raw[i] == expected);
	}
	memcpy(slot.raw, &response, bytes);
	if (len == 18 && mode >= 5) {
		/* The Pixel changed 12 additional bytes. Their values are unknown. */
		memset(slot.raw + bytes, 0, 64 - bytes);
		if (mode == 6)
			slot.raw[47] = shiba_ready_marker(47);
		if (mode == 7)
			slot.raw[sizeof(slot.raw) - 1] = 0;
		if (mode == 8)
			for (size_t i = 51; i < 64; i++)
				slot.raw[i] = shiba_ready_marker(i);
		if (mode == 9)
			memset(slot.raw + 64, 0, sizeof(slot.raw) - 64);
	}
	lrb.ucd_rsp_ptr = &slot.rsp;

	if (mode == 3)
		entry.response_upiu_length = htole16(bytes / 4);
	if (mode == 4)
		trd.response_upiu_length = htole16(bytes / 4);

#include "ready-completion.h"
}

static void deny(struct scsi_cmnd *cmd)
{
	assert(ufshcd_queuecommand(&host, cmd) == 0 && cmd->sense == 1 && cmd->done == 1);
	cmd->sense = cmd->done = 0;
}

static void blk_execute_rq(struct request *rq, bool head)
{
	const unsigned char tur[6] = { TEST_UNIT_READY };
	struct scsi_cmnd *cmd = &rq->cmd;
	struct scsi_cmnd same = *cmd;
	enum fault fault = reply->fault;

	assert(head && rq->timeout == 2 * HZ && rq->rq_flags == RQF_QUIET);
	assert(dev.lun == 0xc144 && !cmd->allowed && !cmd->bytes);
	assert(cmd->cmd_len == sizeof(tur) && !memcmp(cmd->cmnd, tur, sizeof(tur)));
	assert(host.hba.shiba_ready.phase == SHIBA_ARMED && host.hba.shiba_ready.cmd == cmd);
	deny(&same);
	same.cmnd[0] = INQUIRY;
	same.sc_data_direction = DMA_FROM_DEVICE;
	deny(&same);
	cmd->cmnd[1] = 1;
	deny(cmd);
	cmd->cmnd[1] = 0;
	cmd->bytes = 1;
	deny(cmd);
	cmd->bytes = 0;
	cmd->passthrough = false;
	deny(cmd);
	cmd->passthrough = true;
	assert(host.hba.shiba_ready.phase == SHIBA_ARMED);
	if (fault == BEFORE_QUEUE) {
		interrupt_owner();
		deny(cmd);
		return;
	}
	assert(ufshcd_queuecommand(&host, cmd) == REACHED_CONTROLLER);
	assert(++calls <= 2 && host.hba.shiba_ready.phase == SHIBA_DISPATCHED);
	issue(&host.hba, cmd);
	deny(cmd);
	if (fault != LOST_COMPLETION)
		complete(&host.hba, &same);
	assert(host.hba.shiba_ready.phase == SHIBA_DISPATCHED);
	if (fault == LOST_COMPLETION || fault == WRONG_COMPLETION ||
	    (calls == 2 && fault == SECOND_LOST))
		return;
	if (fault == IN_FLIGHT || (calls == 2 && fault == SECOND_RESET))
		interrupt_owner();
	if (calls == 1 || fault == REPEATED_NOTICE) {
		cmd->resid_len = reply->resid;
		cmd->result = reply->status;
		memcpy(cmd->sense_buffer, &reply->sense, sizeof(reply->sense));
	}
	cmd->sense_len = sizeof(reply->sense);
	complete(&host.hba, cmd);
	if (fault == AFTER_COMPLETION)
		interrupt_owner();
	deny(cmd);
}

#include "ready-ops.h"

/* Two claimants, then a reset racing the dispatch boundary. No callback
 * or command address can stay registered once both threads have joined.
 */
struct contender {
	struct ufs_hba *hba;
	pthread_barrier_t *start;
	bool won;
};

static void *claim(void *arg)
{
	struct contender *c = arg;

	pthread_barrier_wait(c->start);
	c->won = shiba_ready_change(c->hba, SHIBA_DISCOVERY, SHIBA_CLAIMED, NULL);
	return NULL;
}

static void *racing_reset(void *arg)
{
	struct contender *c = arg;

	pthread_barrier_wait(c->start);
	return reset(c->hba);
}

static void race(void)
{
	struct ufs_hba hba = {};
	struct scsi_cmnd cmd = {};
	pthread_barrier_t start;
	pthread_t thread;
	struct contender a = { &hba, &start, false }, b = a;

	assert(!pthread_barrier_init(&start, NULL, 2));
	assert(!pthread_mutex_init(&hba.shiba_ready.lock, NULL));
	assert(!pthread_create(&thread, NULL, claim, &a));
	claim(&b);
	assert(!pthread_join(thread, NULL));
	assert(a.won != b.won);
	assert(shiba_ready_change(&hba, SHIBA_CLAIMED, SHIBA_ARMED, &cmd));
	assert(!pthread_create(&thread, NULL, racing_reset, &a));
	pthread_barrier_wait(&start);
	shiba_ready_change(&hba, SHIBA_ARMED, SHIBA_DISPATCHED, &cmd);
	assert(!pthread_join(thread, NULL));
	assert(hba.shiba_ready.phase == SHIBA_CLOSED && !hba.shiba_ready.cmd);
	assert(!shiba_ready_change(&hba, SHIBA_DISPATCHED, SHIBA_COMPLETED, &cmd));
	assert(!shiba_ready_change(&hba, SHIBA_DISCOVERY, SHIBA_CLAIMED, NULL));
	assert(!pthread_mutex_destroy(&hba.shiba_ready.lock));
	assert(!pthread_barrier_destroy(&start));
}

int main(int argc, char **argv)
{
	struct ufs_hba *hba = &host.hba;
	struct scsi_cmnd inquiry = {
		.device = &dev, .cmd_len = 6, .cmnd = { INQUIRY },
		.sc_data_direction = DMA_FROM_DEVICE, .bytes = 36,
	};
	unsigned int i;

	if (argc == 2 && !strcmp(argv[1], "geometry")) {
		geometry();
		return 0;
	}
	if (argc == 1) {
		for (i = 0; i < 100; i++)
			race();
		printf("%zu %u\n", sizeof(cases) / sizeof(*cases), check_status());
		return 0;
	}
	assert((argc == 2 || argc == 3) && sscanf(argv[1], "%u", &i) == 1 &&
	       i < sizeof(cases) / sizeof(*cases));
	if (argc == 3)
		assert(sscanf(argv[2], "%u", &mode) == 1 && mode <= 9);
	hba->quirks = mode == 1 ? UFSHCD_QUIRK_PRDT_BYTE_GRAN : 0;
	hba->mcq_enabled = mode == 2 || mode == 3;
	reply = &cases[i];
	assert(!pthread_mutex_init(&hba->shiba_ready.lock, NULL));
	shiba_ready_revoke(hba);
	shiba_ufs_ready_test(hba, &dev);
	assert(!calls);
	dev.lun = 0xc1c4;
	deny(&inquiry);
	dev.lun = 0xc144;
	assert(ufshcd_queuecommand(&host, &inquiry) == REACHED_CONTROLLER);
	hba->dev = NULL;
	shiba_ufs_ready_test(hba, &dev);
	assert(!calls && hba->shiba_ready.phase == SHIBA_DISCOVERY);
	hba->dev = &controller;
	hba->ufshcd_state = reply->fault == RECOVERING;
	shiba_ufs_ready_test(hba, &dev);
	assert(calls == reply->expected && allocated == freed);
	assert(hba->shiba_ready.phase == SHIBA_CLOSED && !hba->shiba_ready.cmd);
	deny(&inquiry);
	if (allocated)
		deny(&request.cmd);
	shiba_ufs_ready_test(hba, &dev);
	assert(calls == reply->expected);
	assert(!pthread_mutex_destroy(&hba->shiba_ready.lock));
	return 0;
}
