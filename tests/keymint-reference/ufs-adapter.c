// SPDX-License-Identifier: GPL-2.0-only
/* Included by ufs-return.c. All requests, descriptors and frames are in memory. */
#include <errno.h>
#include <stdatomic.h>
#include <stdlib.h>

typedef atomic_int atomic_t;
struct mutex { pthread_mutex_t native; };
#include "shiba-rpmb-read.h"
#include "adapter-test.h"

#define scsi_cmd_priv(cmd) ((cmd)->lrb)
#define le16_to_cpu(x) le16toh(x)
#define READ_ONCE(x) (x)
#define ERR_PTR(n) ((void *)(intptr_t)(n))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define kzalloc_obj(obj) calloc(1, sizeof(obj))
#define blk_mq_rq_to_pdu(rq) (&(rq)->cmd)
typedef int blk_status_t;
enum req_op { REQ_OP_DRV_OUT = 2, REQ_OP_DRV_IN };
enum { BLK_STS_IOERR = 1, RQF_QUIET = 4, GFP_NOIO = 8, HZ = 100 };

static void put_unaligned_be32(unsigned int value, u8 *p)
{
	u32 encoded = htobe32(value);
	memcpy(p, &encoded, sizeof(encoded));
}

enum fault {
	CLEAN, CDB, SHORT_CDB, OTHER_DEVICE, WRONG_DIR, SHORT_MAP, BLOCK_IO, REPLAY,
	REPLY_ALLOCATION, PADDED, MAPPING, ALLOCATION, BEFORE_QUEUE, BEFORE_PREPARE, BEFORE_DONE,
	AFTER_DONE, BEFORE_COMMIT, MISSING, DUPLICATE, BAD_TAG, TAG_CHANGED,
	BAD_LENGTH, BAD_REQUEST_TAG, LENGTH_CHANGED, UNDERFLOW, OVERFLOW, RESIDUAL, RESULT, BLOCK_ERROR,
	OCS, MASKED_OCS, HOLE, STRAY, TAIL, PAIR_FIRST, PAIR_LAST, COUNTER_TAIL,
	MISS_TAIL, IN_RANGE_MISS, OUTSIDE_SUCCESS, FAULTS
};

struct queue_limits { unsigned int dma_alignment, dma_pad_mask; };
struct request_queue { struct queue_limits limits; };
struct request {
	struct scsi_cmnd cmd;
	struct request_queue *q;
	struct bio *bio;
	void *buffer;
	unsigned int timeout, rq_flags;
	enum req_op op;
};

static struct {
	struct Scsi_Host host;
	struct scsi_device sdev;
	struct request_queue queue;
	struct request rq;
	struct rpmb_frame query;
	enum fault fault;
	unsigned int refs, checks, sends, receives, allocated, freed, direct, bounced;
	bool busy, reset_notice;
	void (*seal)(void *frames, size_t count);
} sim;

static struct scsi_device *scsi_device_lookup(struct Scsi_Host *host, int channel,
					       int id, u64 lun)
{
	assert(host == &sim.host && !channel && !id && lun == sim.sdev.lun);
	sim.refs++;
	return &sim.sdev;
}

static void scsi_device_put(struct scsi_device *sdev)
{
	assert(sdev == &sim.sdev && sim.refs);
	sim.refs--;
}

static bool scsi_device_busy(struct scsi_device *sdev)
{
	assert(sdev == &sim.sdev);
	return sim.busy;
}

static struct request *scsi_alloc_request(void *q, unsigned int op, unsigned int flags)
{
	assert(q == &sim.queue && !flags && sim.allocated == sim.freed);
	if (sim.fault == ALLOCATION && op == REQ_OP_DRV_OUT)
		return ERR_PTR(-ENOMEM);
	sim.allocated++;
	sim.rq = (struct request){
		.q = q, .op = op,
		.cmd = { .device = &sim.sdev, .passthrough = true, .sc_data_direction = DMA_NONE,
			 .tag = 13, .allowed = -1 },
	};
	return &sim.rq;
}

#include "ufs-map.c"

static void blk_mq_free_request(struct request *rq);
static void kfree_sensitive(struct shiba_ufs_rpmb *ctx);
static int blk_execute_rq(struct request *rq, bool head);
#include "shiba-rpmb-ufs.c"
#include "../handheld-storage-kind.h"
#define cpu_to_le32(x) htole32(x)
#define memzero_explicit explicit_bzero
#include "shiba-storage.c"


static void kfree_sensitive(struct shiba_ufs_rpmb *ctx)
{
	assert(sim.host.hba.shiba_rpmb.owner != ctx);
	if (ctx->sdev)
		assert(!pthread_mutex_destroy(&ctx->port.lock.native));
	free(ctx);
}

static void blk_mq_free_request(struct request *rq)
{
	struct shiba_ufs_rpmb *owner = sim.host.hba.shiba_rpmb.owner;

	assert(rq == &sim.rq && !rq->bio && ++sim.freed == sim.allocated);
	assert(!owner || !owner->cmd);
	if (sim.fault == BEFORE_COMMIT && owner && owner->phase == IO_PENDING)
		shiba_ufs_rpmb_revoke(&sim.host.hba);
}

static void data_reply(struct request *rq)
{
	struct rpmb_frame *frames = rq->buffer;
	unsigned int count = be16toh(sim.query.block_count);
	unsigned int address = be16toh(sim.query.addr);
	bool miss = address >= sim.host.hba.dev_info.rpmb_region_size[0] * 512U;

	assert(rq->cmd.bytes == (count == 2 ? 1024 : 512));
	if (sim.fault == IN_RANGE_MISS || sim.fault == OUTSIDE_SUCCESS)
		miss = !miss;
	for (unsigned int i = 0; i < rq->cmd.bytes / sizeof(*frames); i++) {
		struct rpmb_frame frame = sim.query;

		assert(frames[i].result == 0xffff && frames[i].req_resp == 0xffff);
		frame.req_resp = htobe16(be16toh(frame.req_resp) << 8);
		if (miss)
			frame.result = htobe16(4);
		else if (be16toh(frame.req_resp) == RPMB_GET_WRITE_COUNTER << 8)
			frame.write_counter = htobe32(17);
		else
			memset(frame.data, 0x51 + i, sizeof(frame.data));
		bool short_copy = sim.fault == TAIL || sim.fault == COUNTER_TAIL ||
			sim.fault == MISS_TAIL || (sim.fault == PAIR_FIRST && i == 0) ||
			(sim.fault == PAIR_LAST && i == 1);
		memcpy(&frames[i], &frame, sizeof(frame) - short_copy);
	}
	if (sim.seal)
		sim.seal(frames, rq->cmd.bytes / sizeof(*frames));
}

static void complete(struct ufs_hba *hba, struct scsi_cmnd *cmd)
{
	struct ufshcd_lrb *lrbp = cmd->lrb;
	struct cq_entry *cqe = NULL;
#include "adapter-completion.h"
}

static int dispatch_request(struct request *rq, bool head)
{
	struct ufs_hba *hba = &sim.host.hba;
	struct scsi_cmnd *cmd = &rq->cmd;
	struct scsi_device other = sim.sdev;
	struct utp_transfer_req_desc desc = { .response_upiu_length = htole16(128) };
	union { u8 slot[512]; struct utp_upiu_rsp rsp; } memory = {};
	struct ufshcd_lrb lrb = { &memory.rsp, &desc };
	struct utp_upiu_rsp *rsp = &memory.rsp;
	bool tur = cmd->cmnd[0] == TEST_UNIT_READY;
	bool send = rq->op == REQ_OP_DRV_OUT;
	bool notice = tur && sim.reset_notice && !sim.checks;
	enum fault f = tur ? (sim.fault == MASKED_OCS ? MASKED_OCS : CLEAN) :
		send ? (sim.fault <= BEFORE_PREPARE ? sim.fault : CLEAN) : sim.fault;

	assert(head && !cmd->allowed && rq->rq_flags == RQF_QUIET && rq->timeout == 30 * HZ);
	cmd->lrb = &lrb;
	if (tur) {
		assert(!rq->buffer && !cmd->bytes && !send && cmd->cmd_len == 6);
	} else {
		assert(cmd->cmnd[0] == (send ? SECURITY_PROTOCOL_OUT : SECURITY_PROTOCOL_IN));
		assert(check_security_cdb(cmd->cmnd, cmd->cmd_len, cmd->sc_data_direction, cmd->bytes));
	}
	/* An identical foreign request never acquires this command's permission. */
	struct scsi_cmnd foreign = *cmd;
	assert(!ufshcd_queuecommand(&sim.host, &foreign) && foreign.done);
	switch (f) {
	case CDB: cmd->cmnd[3]++; break;
	case SHORT_CDB: cmd->cmd_len--; break;
	case OTHER_DEVICE: cmd->device = &other; break;
	case WRONG_DIR: cmd->sc_data_direction = DMA_FROM_DEVICE; break;
	case SHORT_MAP: cmd->bytes--; break;
	case BLOCK_IO: cmd->passthrough = false; break;
	case BEFORE_QUEUE: shiba_ufs_rpmb_revoke(hba); break;
	default: break;
	}
	if (!ufshcd_queuecommand(&sim.host, cmd)) {
		assert(cmd->done && ((f >= CDB && f <= BLOCK_IO) || f == BEFORE_QUEUE));
		return BLK_STS_IOERR;
	}
	if (f == REPLAY) {
		assert(!ufshcd_queuecommand(&sim.host, cmd) && cmd->done);
		return BLK_STS_IOERR;
	}
	if (f == BEFORE_PREPARE)
		shiba_ufs_rpmb_revoke(hba);
	if (f == BAD_LENGTH)
		desc.response_upiu_length = htole16(127);
	if (f == BAD_REQUEST_TAG)
		cmd->tag = 256;
	if (!shiba_ufs_rpmb_prepare(hba, cmd)) {
		assert(f == BEFORE_PREPARE || f == BAD_LENGTH || f == BAD_REQUEST_TAG);
		return BLK_STS_IOERR;
	}
	for (size_t i = 0; i < sizeof(memory.slot); i++)
		assert(memory.slot[i] == shiba_ready_marker(i));
	if (tur) {
		sim.checks++;
	} else if (send) {
		sim.sends++;
		assert(cmd->bytes == sizeof(sim.query));
		memcpy(&sim.query, rq->buffer, sizeof(sim.query));
		assert(be16toh(sim.query.req_resp) == RPMB_READ_DATA ||
		       be16toh(sim.query.req_resp) == RPMB_GET_WRITE_COUNTER);
	} else {
		sim.receives++;
		data_reply(rq);
	}
	memset(memory.slot, 0, notice ? 64 : 32);
	rsp->header.transaction_code = UPIU_TRANSACTION_RESPONSE;
	rsp->header.lun = UFS_UPIU_RPMB_WLUN;
	rsp->header.task_tag = cmd->tag;
	if (notice) {
		rsp->header.status = SAM_STAT_CHECK_CONDITION;
		rsp->header.response = 1;
		rsp->header.data_segment_length = htobe16(20);
		rsp->sr.sense_data_len = htobe16(18);
		rsp->sr.sense_data[0] = 0x70;
		rsp->sr.sense_data[2] = 6;
		rsp->sr.sense_data[7] = 10;
		rsp->sr.sense_data[12] = 0x29;
	}
	switch (f) {
	case MISSING: return 0;
	case BEFORE_DONE: shiba_ufs_rpmb_revoke(hba); break;
	case BAD_TAG: rsp->header.task_tag++; break;
	case TAG_CHANGED: cmd->tag++; break;
	case LENGTH_CHANGED: desc.response_upiu_length = htole16(129); break;
	case UNDERFLOW:
	case OVERFLOW:
		rsp->header.flags = f == UNDERFLOW ? UPIU_RSP_FLAG_UNDERFLOW : UPIU_RSP_FLAG_OVERFLOW;
		rsp->sr.residual_transfer_count = htobe32(1);
		break;
	case MASKED_OCS:
		assert(notice);
		hba->quirks |= UFSHCD_QUIRK_BROKEN_OCS_FATAL_ERROR;
		/* fall through */
	case OCS: desc.header.ocs = OCS_MISMATCH_RESP_UPIU_SIZE; break;
	case HOLE: memory.slot[18] = shiba_ready_marker(18); break;
	case STRAY: memory.slot[511] = 1; break;
	default: break;
	}
	complete(hba, cmd);
	if (f == DUPLICATE)
		complete(hba, cmd);
	if (f == AFTER_DONE)
		shiba_ufs_rpmb_revoke(hba);
	if (f == RESIDUAL)
		cmd->resid_len++;
	if (f == RESULT)
		cmd->result++;
	if (notice)
		assert(cmd->result == SAM_STAT_CHECK_CONDITION);
	/* Recycle the descriptor immediately, before the block layer returns. */
	memset(memory.slot, 0, sizeof(memory.slot));
	return notice || f == BLOCK_ERROR ? BLK_STS_IOERR : 0;
}

static int blk_execute_rq(struct request *rq, bool head)
{
	int result = dispatch_request(rq, head);

	if (rq->bio) {
		rq->bio->bi_end_io(rq->bio);
		rq->bio = NULL;
	}
	return result;
}

static struct ufs_hba *setup(enum fault fault)
{
	static struct device dev = { "/shiba-ufs-handoff/ufs@13200000" };
	struct ufs_hba *hba = &sim.host.hba;

	memset(&sim, 0, sizeof(sim));
	sim.fault = fault;
	sim.reset_notice = true;
	sim.sdev.lun = SHIBA_RPMB_LUN;
	sim.sdev.request_queue = &sim.queue;
	sim.queue.limits = (struct queue_limits){ .dma_alignment = 4095, .dma_pad_mask = 3 };
	hba->ufs_rpmb_wlun = &sim.sdev;
	hba->dev = &dev;
	hba->host = &sim.host;
	hba->quirks = ZUMAPRO_QUIRKS;
	hba->dev_info.rpmb_region_size[0] = 2;
	assert(!pthread_mutex_init(&hba->shiba_rpmb.lock, NULL));
	return hba;
}

static void teardown(struct ufs_hba *hba)
{
	assert(!sim.refs && sim.allocated == sim.freed);
	assert(!hba->shiba_rpmb.owner && hba->shiba_rpmb.closed);
	assert(IS_ERR(shiba_ufs_rpmb_open(hba)) && !sim.refs);
	assert(!pthread_mutex_destroy(&hba->shiba_rpmb.lock));
}

/* The external mirror and direct packet tests each own one synthetic host. */
static struct shiba_ufs_rpmb *session;

static void open_session(unsigned int blocks)
{
	assert(blocks && blocks <= UINT16_MAX + 1u && !(blocks % 512));
	if (!session) {
		struct ufs_hba *hba = setup(CLEAN);

		hba->dev_info.rpmb_region_size[0] = blocks / 512;
		session = shiba_ufs_rpmb_open(hba);
		assert(!IS_ERR(session));
	}
	assert(session->capacity == blocks);
}

#include "storage-first.c"

/* Send the private IPC packet straight to the kernel code. Only the
 * emulated device below the UFS queue supplies data and completions.
 */
size_t test_ufs_exchange(const struct adapter_test *test, const void *wire, size_t size,
			 struct model_reply *reply)
{
	struct shiba_storage_reply packet;

	open_session(test->capacity);
	sim.seal = test->seal;
	unsigned int before = sim.sends, allocated = sim.allocated;
	bool fail = test->fail_at == before + 1;

	sim.fault = fail ? UNDERFLOW : CLEAN;
	memset(&packet, 0xee, sizeof(packet));
	size_t bytes;

	if (test->first && !before)
		bytes = first_exchange(wire, size, &packet, fail ? F_UNDERFLOW : F_OK);
	else
		bytes = shiba_storage_exchange(session, wire, size, &packet);

	static_assert(sizeof(packet) == sizeof(*reply));
	memcpy(reply, &packet, sizeof(packet));
	assert(bytes <= sizeof(packet) && bytes == reply->header.size);
	for (size_t i = bytes; i < sizeof(packet); i++)
		assert(!((const u8 *)&packet)[i]);
	if (sim.sends == before) {
		assert(sim.allocated == allocated);
		assert(!bytes || (bytes == sizeof(reply->header) && reply->header.result));
	} else {
		const size_t offset = sizeof(struct model_header) + sizeof(struct model_transfer);

		assert(sim.checks == 2 && sim.sends == before + 1 && sim.receives == sim.sends);
		assert(size == offset + sizeof(sim.query));
		assert(!memcmp((const u8 *)wire + offset, &sim.query, sizeof(sim.query)));
		if (fail && test->first)
			assert(!bytes && sim.host.hba.shiba_rpmb.closed);
		else if (fail)
			assert(reply->header.result == MODEL_IO && sim.host.hba.shiba_rpmb.closed);
		else
			assert(!reply->header.result && bytes > sizeof(reply->header));
	}
	return bytes;
}

void check_ufs_query(const struct shiba_rpmb_query *query, const struct rpmb_frame *wire,
		     size_t bytes, bool miss)
{
	struct shiba_rpmb_reply reply;

	open_session(32768);
	unsigned int before = sim.sends;
	assert(shiba_ufs_rpmb_read(session, query, &reply) == (ssize_t)bytes);
	assert(sim.checks == 2 && sim.sends == before + 1 && sim.receives == sim.sends);
	assert(!memcmp(wire, &sim.query, sizeof(*wire)));
	assert(be16toh(reply.frames[0].result) == (miss ? 4 : 0));
}

void check_ufs_session_end(unsigned int expected)
{
	assert(sim.sends == expected && !!session == !!expected);
	if (!session)
		return;
	assert(!sim.direct && sim.bounced == 2 * expected);
	shiba_ufs_rpmb_close(session);
	session = NULL;
	teardown(&sim.host.hba);
}

static void check_claim(void)
{
	struct ufs_hba *hba = setup(CLEAN);
	struct device *controller = hba->dev;
	struct device unrelated = { "/other/ufs" };
	struct scsi_cmnd inquiry = {
		.device = &sim.sdev, .cmd_len = 6, .cmnd = { INQUIRY },
		.sc_data_direction = DMA_FROM_DEVICE, .bytes = 96,
	};

	sim.sdev.lun |= 0x80;
	assert(!ufshcd_queuecommand(&sim.host, &inquiry) && inquiry.done);
	sim.sdev.lun = SHIBA_RPMB_LUN;
	inquiry.sense = inquiry.done = 0;
	assert(ufshcd_queuecommand(&sim.host, &inquiry) == REACHED_CONTROLLER);
	hba->dev = &unrelated;
	assert(IS_ERR(shiba_ufs_rpmb_open(hba)));
	hba->dev = controller;
	hba->mcq_enabled = true;
	assert(IS_ERR(shiba_ufs_rpmb_open(hba)));
	hba->mcq_enabled = false;
	hba->quirks |= UFSHCD_QUIRK_PRDT_BYTE_GRAN;
	assert(IS_ERR(shiba_ufs_rpmb_open(hba)));
	hba->quirks = ZUMAPRO_QUIRKS;
	hba->dev_info.b_advanced_rpmb_en = true;
	assert(IS_ERR(shiba_ufs_rpmb_open(hba)));
	hba->dev_info.b_advanced_rpmb_en = false;
	hba->dev_info.rpmb_region_size[0] = 0;
	assert(IS_ERR(shiba_ufs_rpmb_open(hba)));
	hba->dev_info.rpmb_region_size[0] = 129;
	assert(IS_ERR(shiba_ufs_rpmb_open(hba)));
	hba->dev_info.rpmb_region_size[0] = 128;
	hba->ufs_rpmb_wlun = NULL;
	assert(IS_ERR(shiba_ufs_rpmb_open(hba)) && !sim.refs);
	hba->ufs_rpmb_wlun = &sim.sdev;
	sim.busy = true;
	assert(IS_ERR(shiba_ufs_rpmb_open(hba)));
	assert(!sim.allocated && !ufshcd_queuecommand(&sim.host, &inquiry));
	teardown(hba);

	hba = setup(CLEAN);
	hba->dev_info.rpmb_region_size[0] = 128;
	struct shiba_ufs_rpmb *ctx = shiba_ufs_rpmb_open(hba);
	struct shiba_rpmb_query last = {
		.operation = RPMB_READ_DATA, .address = UINT16_MAX, .blocks = 1,
	};
	struct shiba_rpmb_reply reply;

	assert(!IS_ERR(ctx) && shiba_ufs_rpmb_read(ctx, &last, &reply) == 512);
	assert(!reply.frames[0].result);
	shiba_ufs_rpmb_close(ctx);
	teardown(hba);
}

static void check_mapping(bool bounce)
{
	struct shiba_rpmb_reply reply, empty = {};
	struct shiba_rpmb_query q = { .nonce = { 0x12, 0x34 } };
	struct ufs_hba *hba;
	struct shiba_ufs_rpmb *ctx;

	hba = setup(CLEAN);
	if (!bounce)
		sim.queue.limits = (struct queue_limits){};
	ctx = shiba_ufs_rpmb_open(hba);
	assert(!IS_ERR(ctx) && IS_ERR(shiba_ufs_rpmb_open(hba)) && sim.refs == 1);
	for (unsigned int op = 0; op < 8; op++) {
		if (op == RPMB_READ_DATA || op == RPMB_GET_WRITE_COUNTER)
			continue;
		q.operation = op;
		assert(shiba_ufs_rpmb_read(ctx, &q, &reply) == -EACCES && !sim.allocated);
	}
	q.operation = RPMB_GET_WRITE_COUNTER;
	assert(shiba_ufs_rpmb_read(ctx, &q, &reply) == 512 && sim.checks == 2);
	q.operation = RPMB_READ_DATA;
	q.blocks = 2;
	q.address = 1022;
	assert(shiba_ufs_rpmb_read(ctx, &q, &reply) == 1024 && reply.frames[1].data[0] == 0x52);
	q.blocks = 1;
	q.address = 1023;
	assert(shiba_ufs_rpmb_read(ctx, &q, &reply) == 512 && reply.frames[0].data[0] == 0x51);
	q.address = 1024;
	assert(shiba_ufs_rpmb_read(ctx, &q, &reply) == 512 && reply.frames[0].result == htobe16(4));
	q.address = 1023;
	q.blocks = 2;
	assert(shiba_ufs_rpmb_read(ctx, &q, &reply) < 0 && !memcmp(&reply, &empty, sizeof(reply)));
	assert(sim.checks == 2 && sim.sends == 4 && sim.receives == 4);
	assert(sim.direct == (bounce ? 0 : 8) && sim.bounced == (bounce ? 8 : 0));
	shiba_ufs_rpmb_close(ctx);
	teardown(hba);

	for (enum fault f = CLEAN; f < FAULTS; f++) {
		hba = setup(f);
		if (!bounce)
			sim.queue.limits = (struct queue_limits){};
		if (f == PADDED)
			sim.queue.limits.dma_pad_mask = 1023;
		sim.reset_notice = f != CLEAN;
		ctx = shiba_ufs_rpmb_open(hba);
		assert(!IS_ERR(ctx));
		q.operation = f == COUNTER_TAIL ? RPMB_GET_WRITE_COUNTER : RPMB_READ_DATA;
		q.address = f == OUTSIDE_SUCCESS || f == MISS_TAIL ? 1024 : 0;
		q.blocks = f == COUNTER_TAIL ? 0 : (f == PAIR_FIRST || f == PAIR_LAST ? 2 : 1);
		memset(&reply, 0xee, sizeof(reply));
		ssize_t ret = shiba_ufs_rpmb_read(ctx, &q, &reply);
		if (f == CLEAN) {
			assert(ret == 512 && sim.checks == 1);
		} else {
			assert(ret < 0 && !memcmp(&reply, &empty, sizeof(reply)));
			assert(hba->shiba_rpmb.closed && !hba->shiba_rpmb.owner);
			assert(sim.sends <= 1 && sim.receives <= sim.sends);
			unsigned int before = sim.allocated;
			assert(shiba_ufs_rpmb_read(ctx, &q, &reply) == -ENODEV);
			assert(sim.allocated == before);
		}
		shiba_ufs_rpmb_close(ctx);
		teardown(hba);
	}
	printf("Shiba UFS %s passed counter, data, capacity and %u fault controls\n",
	       bounce ? "bounce" : "direct map", FAULTS - 1);
}

void check_ufs_adapter(void)
{
	check_queue_controls();
	check_claim();
	check_first_channel();
	check_mapping(false);
	check_mapping(true);
}
