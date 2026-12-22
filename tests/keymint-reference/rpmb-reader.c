// SPDX-License-Identifier: GPL-2.0-only
/* Compile the actual Shiba transaction against a memory-only transport. */
#include <assert.h>
#include <endian.h>
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16, __be16;
typedef uint32_t __be32;
#define cpu_to_be16(x) htobe16(x)
#define be16_to_cpu(x) be16toh(x)
#define min(a, b) ((a) < (b) ? (a) : (b))
typedef atomic_int atomic_t;
#define atomic_set(a, v) atomic_init(a, v)
#define atomic_read(a) atomic_load(a)
#define atomic_xchg(a, v) atomic_exchange(a, v)
static int atomic_cmpxchg(atomic_t *p, int old, int value)
{
	atomic_compare_exchange_strong(p, &old, value);
	return old;
}

struct mutex { pthread_mutex_t native; };
#define mutex_init(m) assert(!pthread_mutex_init(&(m)->native, NULL))
#define mutex_lock(m) assert(!pthread_mutex_lock(&(m)->native))
#define mutex_trylock(m) (!pthread_mutex_trylock(&(m)->native))
#define mutex_unlock(m) assert(!pthread_mutex_unlock(&(m)->native))

static bool no_memory;
static size_t allocated;
static void *allocate(size_t bytes)
{
	assert(!allocated);
	if (no_memory)
		return NULL;
	allocated = bytes;
	return calloc(1, bytes);
}

#define kzalloc_obj(obj) allocate(sizeof(obj))
static void kfree_sensitive(void *p)
{
	assert(p && allocated);
	explicit_bzero(p, allocated);
	allocated = 0;
	free(p);
}

static const void *memchr_inv(const void *data, u8 value, size_t n)
{
	const u8 *p = data;

	for (size_t i = 0; i < n; i++)
		if (p[i] != value)
			return p + i;
	return NULL;
}

#include "shiba-rpmb-read.c"

/* Same host ownership transitions as the USB probe. Commands here are
 * opaque tokens with a synthetic tag. There is no SCSI submission path.
 */
typedef pthread_mutex_t spinlock_t;
#define spin_lock_irqsave(lock, flags) do { (flags) = 0; assert(!pthread_mutex_lock(lock)); } while (0)
#define spin_unlock_irqrestore(lock, flags) do { (void)(flags); assert(!pthread_mutex_unlock(lock)); } while (0)
struct scsi_cmnd { unsigned int tag; };
#include "owner.h"

static_assert(sizeof(struct utp_upiu_header) == 12);
static_assert(offsetof(struct utp_upiu_rsp, sr.sense_data_len) == 32);
static_assert(sizeof(struct utp_upiu_rsp) == 52);

struct outcome {
	int result;
	u8 code;
	size_t received;
	unsigned int sense_len;
	u8 sense[UFS_SENSE_SIZE];
};

enum disruption {
	NONE, RESET_ARMED, RESET_DISPATCHED, RESET_COMPLETED, RESET_COMMIT,
	FOREIGN_COMPLETION, MISSING_COMPLETION, BAD_OCS, BAD_RESULT, BAD_RESID,
	SHORT_UPIU, LONG_UPIU, BAD_TYPE, BAD_LUN, BAD_TAG, BAD_EXPECTED_TAG,
	BAD_SET, BAD_EHS, BAD_CODE, BAD_STATUS, UNDERFLOW, OVERFLOW,
	BAD_RAW_RESID, BAD_SEGMENT, NO_COUNT, CAPACITY_AS_COUNT, SHORT_CAPACITY,
	MARKER_HOLE, SPARSE_TAIL, EXTRA_BYTE, NO_MARKERS, SIZE_MISMATCH, END_FAULTS,
};

struct fixture {
	struct ufs_hba hba;
	struct scsi_cmnd token;
	struct shiba_rpmb_port port;
	struct shiba_rpmb_reader reader;
	struct shiba_rpmb_query query;
	struct rpmb_frame expected;
	struct shiba_rpmb_reply response;
	ssize_t sent, received;
	size_t skip_at, skip_bytes;
	struct outcome ready[2], out, in;
	int ready_rc[2];
	unsigned checks, sends, receives;
	unsigned dispatched, commits, closes;
	int fault_phase;
	enum disruption disrupt;
	bool revoke_claim;
	bool contend;
	bool no_counts;
	int shutdown_phase;
	pthread_t shutdown_thread;
	atomic_bool drained;
};

static bool claim_host(void *ctx)
{
	struct fixture *f = ctx;

	if (!shiba_ready_change(&f->hba, SHIBA_DISCOVERY, SHIBA_CLAIMED, NULL))
		return false;
	if (f->revoke_claim)
		shiba_rpmb_revoke(&f->port);
	return true;
}

static void close_host(void *ctx)
{
	struct fixture *f = ctx;

	assert(f->closes == 0);
	f->closes++;
	shiba_ready_revoke(&f->hba);
	assert(f->hba.shiba_ready.phase == SHIBA_CLOSED && !f->hba.shiba_ready.cmd);
}

static bool commit_host(void *ctx)
{
	struct fixture *f = ctx;

	if (f->disrupt == RESET_COMMIT)
		shiba_ready_revoke(&f->hba);
	if (!shiba_ready_change(&f->hba, SHIBA_COMPLETED, SHIBA_CLAIMED, &f->token))
		return false;
	f->commits++;
	return true;
}

static bool begin(struct fixture *f, int phase)
{
	struct ufs_hba *hba = &f->hba;

	f->token.tag = (f->dispatched + 13) % 32;
	if (!shiba_ready_change(hba, SHIBA_CLAIMED, SHIBA_ARMED, &f->token))
		return false;
	if (f->fault_phase == phase && f->disrupt == RESET_ARMED)
		shiba_ready_revoke(hba);
	if (!shiba_ready_change(hba, SHIBA_ARMED, SHIBA_DISPATCHED, &f->token))
		return false;
	f->dispatched++;
	return true;
}

static void encode_response(struct utp_upiu_rsp *rsp, unsigned tag,
			    const struct outcome *source)
{
	unsigned segment = source->sense_len ? 2 + source->sense_len : 0;

	rsp->header.transaction_code = UPIU_TRANSACTION_RESPONSE;
	rsp->header.lun = UFS_UPIU_RPMB_WLUN;
	rsp->header.task_tag = tag;
	rsp->header.response = source->code;
	rsp->header.status = source->result;
	rsp->header.data_segment_length = htobe16(segment);
	rsp->sr.sense_data_len = htobe16(source->sense_len);
	memcpy(rsp->sr.sense_data, source->sense, sizeof(source->sense));
}

union response_slot {
	struct utp_upiu_rsp rsp;
	u8 bytes[ALIGNED_UPIU_SIZE];
};

static void capture_slot(struct shiba_rpmb_status *status, const union response_slot *slot)
{
	status->rsp = slot->rsp;
	status->changed_prefix = status->changed_bytes = 0;
	for (size_t i = 0; i < sizeof(slot->bytes); i++) {
		if (slot->bytes[i] == shiba_ready_marker(i))
			continue;
		status->changed_bytes++;
		if (status->changed_prefix == i)
			status->changed_prefix++;
	}
}

static bool complete(struct fixture *f, int phase, const struct outcome *source,
		     struct shiba_rpmb_status *status)
{
	struct ufs_hba *hba = &f->hba;
	struct scsi_cmnd same = f->token;
	enum disruption fault = f->fault_phase == phase ? f->disrupt : NONE;
	union response_slot slot;
	struct utp_upiu_rsp wire = {}, *rsp = &slot.rsp;
	size_t prefix = source->code == 1 && source->received == 52 ? 64 : source->received;

	assert(source->received <= sizeof(wire));
	shiba_ready_init_response(hba, &f->token, rsp);
	encode_response(&wire, f->token.tag, source);
	memcpy(slot.bytes, &wire, source->received);
	/* Only the extent of the extra changes was measured on the Pixel. */
	memset(slot.bytes + source->received, 0, prefix - source->received);
	if (fault == RESET_DISPATCHED)
		shiba_ready_revoke(hba);
	if (fault == MISSING_COMPLETION ||
	    !shiba_ready_change(hba, SHIBA_DISPATCHED, SHIBA_COMPLETED,
				fault == FOREIGN_COMPLETION ? &same : &f->token))
		return false;
	status->tag = f->token.tag;
	status->ocs = OCS_SUCCESS;
	status->result = source->result;
	/* The handset's 128-dword UTRD stayed fixed for both responses.
	 * Supply a separate synthetic count, independent of the wire fields.
	 */
	status->upiu_capacity = 128 * 4;
	status->received_upiu_bytes = source->received;
	switch (fault) {
	case BAD_OCS: status->ocs = 1; break;
	case SIZE_MISMATCH: status->ocs = 4; break;
	case BAD_RESULT: status->result |= 1 << 16; break;
	case BAD_RESID: status->resid = 1; break;
	case SHORT_UPIU: status->received_upiu_bytes--; break;
	case LONG_UPIU: status->received_upiu_bytes++; break;
	case NO_COUNT: status->received_upiu_bytes = 0; break;
	case CAPACITY_AS_COUNT: status->received_upiu_bytes = status->upiu_capacity; break;
	case SHORT_CAPACITY: status->upiu_capacity = source->received - 1; break;
	case MARKER_HOLE: slot.bytes[31] = shiba_ready_marker(31); break;
	case SPARSE_TAIL: slot.bytes[sizeof(slot.bytes) - 1] = 0; break;
	case EXTRA_BYTE: slot.bytes[prefix] = 0; break;
	case NO_MARKERS: memset(slot.bytes + prefix, 0, sizeof(slot.bytes) - prefix); break;
	case BAD_TYPE: rsp->header.transaction_code = 0; break;
	case BAD_LUN: rsp->header.lun = 0; break;
	case BAD_TAG: rsp->header.task_tag ^= 1; break;
	case BAD_EXPECTED_TAG: status->tag += 256; break;
	case BAD_SET: rsp->header.command_set_type = 1; break;
	case BAD_EHS: rsp->header.ehs_length = 1; break;
	case BAD_CODE: rsp->header.response = 2; break;
	case BAD_STATUS: rsp->header.status ^= 1; break;
	case UNDERFLOW: rsp->header.flags = UPIU_RSP_FLAG_UNDERFLOW; break;
	case OVERFLOW: rsp->header.flags = UPIU_RSP_FLAG_OVERFLOW; break;
	case BAD_RAW_RESID: rsp->sr.residual_transfer_count = htobe32(1); break;
	case BAD_SEGMENT: rsp->header.data_segment_length ^= htobe16(1); break;
	default: break;
	}
	if (f->no_counts)
		status->received_upiu_bytes = 0;
	capture_slot(status, &slot);
	if (fault == RESET_COMPLETED)
		shiba_ready_revoke(hba);
	/* Leave the final completion pending through all frame checks. */
	return phase == RECEIVING ||
	       shiba_ready_change(hba, SHIBA_COMPLETED, SHIBA_CLAIMED, &f->token);
}

static void *compete(void *arg)
{
	struct fixture *f = arg;
	struct shiba_rpmb_reply reply;
	struct shiba_rpmb_reader other = {};

	assert(shiba_rpmb_claim(&f->port, &other) == -EBUSY && !other.port);
	memset(&reply, 0xaa, sizeof(reply));
	assert(shiba_rpmb_read(&f->reader, &f->query, &reply) == -EBUSY);
	assert(!memchr_inv(&reply, 0, sizeof(reply)));
	return NULL;
}

static void *shutdown_port(void *arg)
{
	struct fixture *f = arg;

	shiba_rpmb_shutdown(&f->port);
	atomic_store(&f->drained, true);
	return NULL;
}

static void contention(struct fixture *f, int phase)
{
	pthread_t other;

	assert(atomic_read(&f->port.phase) == phase);
	if (f->contend) {
		assert(!pthread_create(&other, NULL, compete, f));
		assert(!pthread_join(other, NULL));
	}
	if (f->shutdown_phase == phase) {
		assert(!pthread_create(&f->shutdown_thread, NULL, shutdown_port, f));
		while (atomic_read(&f->port.phase) != REVOKED)
			sched_yield();
		assert(!atomic_load(&f->drained) && f->port.ctx == f);
	}
}

static int test_ready(void *ctx, struct shiba_rpmb_status *status)
{
	struct fixture *f = ctx;
	unsigned int i = f->checks++;
	int phase = i ? RETESTING_READY : TESTING_READY;

	assert(i < 2 && !f->sends && !f->receives);
	assert(!memchr_inv(status, 0, sizeof(*status)));
	if (!begin(f, phase))
		return -EIO;
	contention(f, phase);
	if (!complete(f, phase, &f->ready[i], status))
		return -EIO;
	return f->ready_rc[i];
}

static ssize_t send_frame(void *ctx, const struct rpmb_frame *frame,
			  struct shiba_rpmb_status *status)
{
	struct fixture *f = ctx;

	assert(!memchr_inv(status, 0, sizeof(*status)));
	assert(f->checks && f->sends == f->receives);
	f->sends++;
	assert(!memcmp(frame, &f->expected, 512));
	if (!begin(f, SENDING))
		return -EIO;
	contention(f, SENDING);
	if (!complete(f, SENDING, &f->out, status))
		return -EIO;
	return f->sent;
}

static ssize_t receive_frames(void *ctx, struct rpmb_frame *frames, size_t bytes,
			      struct shiba_rpmb_status *status)
{
	struct fixture *f = ctx;
	size_t end = f->skip_at + f->skip_bytes;

	assert(!memchr_inv(status, 0, sizeof(*status)));
	assert(f->sends == f->receives + 1);
	f->receives++;
	assert(bytes == (f->query.blocks == 2 ? 1024 : 512));
	for (size_t i = 0; i < bytes / sizeof(*frames); i++)
		assert(!memchr_inv(&frames[i], 0, offsetof(struct rpmb_frame, result)));
	if (!begin(f, RECEIVING))
		return -EIO;
	/* A short copy and the count reported by the transport vary independently. */
	assert(f->skip_at <= end && end <= bytes);
	memcpy(frames, &f->response, f->skip_at);
	memcpy((u8 *)frames + end, (const u8 *)&f->response + end, bytes - end);
	contention(f, RECEIVING);
	if (!complete(f, RECEIVING, &f->in, status))
		return -EIO;
	return f->received;
}

static const struct shiba_rpmb_transport transport = {
	.claim = claim_host,
	.commit = commit_host,
	.close = close_host,
	.test_ready = test_ready,
	.send = send_frame,
	.receive = receive_frames,
};

static void init_policy(struct fixture *f, const struct rpmb_frame *wire,
			enum shiba_rpmb_reply_policy policy)
{
	*f = (struct fixture){ .expected = *wire, .sent = 512 };
	f->ready[0].received = f->ready[1].received = 32;
	f->out.received = f->in.received = 32;
	atomic_init(&f->drained, false);
	f->query.operation = be16toh(wire->req_resp);
	f->query.address = be16toh(wire->addr);
	f->query.blocks = be16toh(wire->block_count);
	memcpy(f->query.nonce, wire->nonce, 16);
	f->received = f->query.blocks == 2 ? 1024 : 512;
	for (int i = 0; i < f->received / 512; i++) {
		struct rpmb_frame *r = &f->response.frames[i];

		r->addr = wire->addr;
		r->block_count = wire->block_count;
		r->req_resp = htobe16(f->query.operation << 8);
		memcpy(r->nonce, wire->nonce, 16);
		if (f->query.operation == RPMB_READ_DATA)
			memset(r->data, 0x20 + i, sizeof(r->data));
		else
			r->write_counter = htobe32(17);
	}
	memset(f->response.frames[f->received / 512 - 1].key_mac, 0x55, 32);
	assert(!pthread_mutex_init(&f->hba.shiba_ready.lock, NULL));
	shiba_rpmb_port_init(&f->port, &transport, f, policy);
	assert(!shiba_rpmb_claim(&f->port, &f->reader));
	assert(f->hba.shiba_ready.phase == SHIBA_CLAIMED);
}

static void init(struct fixture *f, const struct rpmb_frame *wire)
{
	init_policy(f, wire, SHIBA_RPMB_COUNTED_ONLY);
}

static void finish(struct fixture *f)
{
	assert(!allocated);
	shiba_rpmb_shutdown(&f->port);
	assert(f->closes == 1 && !f->hba.shiba_ready.cmd);
	assert(!pthread_mutex_destroy(&f->hba.shiba_ready.lock));
	assert(!pthread_mutex_destroy(&f->port.lock.native));
}

static void exchange(struct fixture *f, ssize_t expected)
{
	struct shiba_rpmb_reply reply;
	unsigned commits = f->commits;
	ssize_t result;

	memset(&reply, 0xaa, sizeof(reply));
	result = shiba_rpmb_read(&f->reader, &f->query, &reply);
	if (result != expected)
		fprintf(stderr, "phase %d fault %d calls %u/%u/%u expected %zd got %zd\n",
			f->fault_phase, f->disrupt, f->checks, f->sends, f->receives,
			expected, result);
	assert(result == expected);
	assert(f->commits == commits + (expected > 0));
	if (expected > 0) {
		assert(!memcmp(&reply, &f->response, sizeof(reply)));
		assert(f->hba.shiba_ready.phase == SHIBA_CLAIMED && !f->hba.shiba_ready.cmd);
	} else {
		assert(!memchr_inv(&reply, 0, sizeof(reply)));
	}
	assert(!allocated);
}

static const struct outcome fixed_reset = {
	.result = 2, .code = 1, .received = 52, .sense_len = 18,
	.sense = { 0x70, [2] = 6, [7] = 10, [12] = 0x29 },
};

void check_ufs_query(const struct shiba_rpmb_query *query, const struct rpmb_frame *wire,
		     size_t bytes, bool miss);

/* The AOSP client supplies an independent, complete reference request.
 * No bytes from the fixture are used as the client's authenticated data.
 */
void check_reader_query(const void *frame, size_t bytes, size_t response_bytes, bool miss)
{
	struct rpmb_frame wire;
	struct fixture f;

	assert(bytes == sizeof(wire));
	memcpy(&wire, frame, bytes);
	init(&f, &wire);
	if (miss) {
		assert(f.query.operation == RPMB_READ_DATA && f.query.blocks == 1);
		memset(f.response.frames[0].data, 0, 256);
		f.response.frames[0].result = htobe16(4);
	}
	exchange(&f, response_bytes);
	assert(f.checks == 1 && f.sends == 1 && f.receives == 1);
	assert(atomic_read(&f.port.phase) == READY);
	finish(&f);
	check_ufs_query(&f.query, &wire, response_bytes, miss);
	if (miss && be16toh(wire.addr) == UINT16_MAX) {
		/* Replay the observed TUR sequence before the first discovery probe. */
		init(&f, &wire);
		f.ready[0] = fixed_reset;
		memset(f.response.frames[0].data, 0, 256);
		f.response.frames[0].result = htobe16(4);
		exchange(&f, 512);
		assert(f.checks == 2 && f.sends == 1 && f.receives == 1);
		finish(&f);
	}
}

#ifdef READER_TEST
#include "prepare.h"

void check_ufs_adapter(void);

int shiba_test_scsi_return(struct utp_upiu_rsp *rsp, unsigned int ocs,
			   void *buffer, unsigned int bufflen, int *reported_resid);

static const struct outcome descriptor = {
	.result = 2, .received = 42, .sense_len = 8, .sense = { 0x72, 6, 0x29, 0 },
};

static struct rpmb_frame request(u16 op, u16 addr, u16 blocks)
{
	struct rpmb_frame frame = {
		.req_resp = htobe16(op),
		.addr = htobe16(addr),
		.block_count = htobe16(blocks),
	};

	for (unsigned i = 0; i < sizeof(frame.nonce); i++)
		frame.nonce[i] = 0xa0 + i;
	return frame;
}

static void check_inputs(void)
{
	struct rpmb_frame read = request(4, 65534, 2);
	struct fixture f;

	init(&f, &read);
	for (unsigned op = 0; op <= UINT16_MAX; op++) {
		if (op == 2 || op == 4)
			continue;
		f.query.operation = op;
		exchange(&f, -EACCES);
	}
	f.query.operation = 2;
	f.query.blocks = 0;
	exchange(&f, -EINVAL);
	f.query.address = 0;
	f.query.blocks = 1;
	exchange(&f, -EINVAL);
	f.query.operation = 4;
	for (unsigned count = 0; count <= UINT16_MAX; count++) {
		if (count == 1 || count == 2)
			continue;
		f.query.blocks = count;
		exchange(&f, -EINVAL);
	}
	f.query.address = UINT16_MAX;
	f.query.blocks = 2;
	exchange(&f, -EINVAL);
	assert(!f.checks && !f.sends && !f.receives && atomic_read(&f.port.phase) == FIRST);
	f.query.address = UINT16_MAX - 1;
	no_memory = true;
	exchange(&f, -ENOMEM);
	no_memory = false;
	assert(!f.checks && !f.sends && !f.receives && atomic_read(&f.port.phase) == FIRST);
	f.contend = true;
	exchange(&f, 1024);
	exchange(&f, 1024);
	assert(f.checks == 1 && f.sends == 2 && f.receives == 2);
	finish(&f);
}

static void retired(struct fixture *f, ssize_t error, unsigned receives)
{
	exchange(f, error);
	assert(atomic_read(&f->port.phase) == REVOKED);
	exchange(f, -ENODEV);
	assert(f->sends == 1 && f->receives == receives);
	finish(f);
}

static void refused_before_out(struct fixture *f, unsigned int checks)
{
	exchange(f, -EIO);
	assert(atomic_read(&f->port.phase) == REVOKED);
	exchange(f, -ENODEV);
	assert(f->checks == checks && !f->sends && !f->receives);
	finish(f);
}

static void check_reset(const struct rpmb_frame *wire)
{
	struct fixture f;

	for (int i = 0; i < 2; i++) {
		init(&f, wire);
		f.contend = true;
		f.ready[0] = i ? descriptor : fixed_reset;
		exchange(&f, f.received);
		assert(f.checks == 2 && f.sends == 1 && f.receives == 1);
		f.out = fixed_reset;
		f.sent = 0;
		exchange(&f, -EIO);
		assert(f.checks == 2 && f.sends == 2 && f.receives == 1);
		exchange(&f, -ENODEV);
		finish(&f);
	}

	init(&f, wire);
	f.ready[0] = f.ready[1] = fixed_reset;
	refused_before_out(&f, 2);

	init(&f, wire);
	f.ready[0] = fixed_reset;
	f.ready_rc[1] = -ETIMEDOUT;
	refused_before_out(&f, 2);

	/* Even the first frame cannot be replayed after successful readiness. */
	const int sent[] = { -EAGAIN, 0, 1, 512 };
	for (unsigned i = 0; i < sizeof(sent) / sizeof(*sent); i++) {
		init(&f, wire);
		f.out = fixed_reset;
		f.sent = sent[i];
		retired(&f, -EIO, 0);
	}

	init(&f, wire);
	f.in = fixed_reset;
	retired(&f, -EIO, 1);

#define NO_RETRY(field, value) do { \
	init(&f, wire); \
	f.ready[0] = fixed_reset; \
	f.field = (value); \
	refused_before_out(&f, 1); \
} while (0)
	NO_RETRY(ready_rc[0], -EAGAIN);
	NO_RETRY(ready_rc[0], 1);
	NO_RETRY(ready[0].result, 0);
	NO_RETRY(ready[0].result, 0x10002);
	NO_RETRY(ready[0].code, 2);
	NO_RETRY(ready[0].code, 0xff);
	NO_RETRY(ready[0].sense[0], 0x71);
	NO_RETRY(ready[0].sense[0], 0x73);
	NO_RETRY(ready[0].sense[2], 7);
	NO_RETRY(ready[0].sense[7], 5);
	NO_RETRY(ready[0].sense[12], 0x28);
	NO_RETRY(ready[0].sense[13], 1);
	NO_RETRY(ready[0].sense_len, UFS_SENSE_SIZE + 1);
	for (unsigned len = 0; len < fixed_reset.sense_len; len++)
		NO_RETRY(ready[0].sense_len, len);
#undef NO_RETRY

	/* The measured code 1 is specific to a fixed-format startup notice.
	 * No success or data completion, even with a full transfer, can use it.
	 */
	init(&f, wire);
	f.ready[0] = descriptor;
	f.ready[0].code = 1;
	refused_before_out(&f, 1);
	init(&f, wire);
	f.ready[0] = fixed_reset;
	f.ready[0].received = 48;
	f.ready[0].sense_len = 14;
	f.ready[0].sense[7] = 6;
	refused_before_out(&f, 1);
	init(&f, wire);
	f.ready[0] = fixed_reset;
	f.ready[0].code = 0;
	exchange(&f, f.received);
	assert(f.checks == 2);
	finish(&f);
	init(&f, wire);
	f.ready[0].code = 1;
	refused_before_out(&f, 1);
	init(&f, wire);
	f.ready[0] = fixed_reset;
	f.ready[1].code = 1;
	refused_before_out(&f, 2);
	init(&f, wire);
	f.out.code = 1;
	retired(&f, -EIO, 0);
	init(&f, wire);
	f.in.code = 1;
	retired(&f, -EIO, 1);
}

static void check_lifetime(const struct rpmb_frame *wire)
{
	struct shiba_rpmb_reader other = {};
	struct shiba_rpmb_reply reply;
	struct fixture f;

	init(&f, wire);
	assert(shiba_rpmb_claim(&f.port, &other) == -EBUSY && !other.port);
	/* A copied handle isn't the owner, even while the port is idle. */
	struct shiba_rpmb_reader copy = f.reader;
	memset(&reply, 0xaa, sizeof(reply));
	assert(shiba_rpmb_read(&copy, &f.query, &reply) == -ENODEV);
	assert(!memchr_inv(&reply, 0, sizeof(reply)));
	shiba_rpmb_revoke(&f.port);
	exchange(&f, -ENODEV);
	assert(!f.sends && !f.receives);
	assert(shiba_rpmb_claim(&f.port, &other) == -ENODEV && !other.port);
	finish(&f);

	const int phases[] = { TESTING_READY, RETESTING_READY, SENDING, RECEIVING };
	for (unsigned i = 0; i < sizeof(phases) / sizeof(phases[0]); i++) {
		init(&f, wire);
		f.shutdown_phase = phases[i];
		f.ready[0] = fixed_reset;
		exchange(&f, -EIO);
		assert(!pthread_join(f.shutdown_thread, NULL));
		assert(atomic_load(&f.drained) && atomic_read(&f.port.phase) == REVOKED);
		assert(!f.port.ctx && !f.port.owner && !f.port.transport);
		exchange(&f, -ENODEV);
		assert(f.checks == (phases[i] == TESTING_READY ? 1U : 2U));
		assert(f.sends == (phases[i] == SENDING || phases[i] == RECEIVING));
		assert(f.receives == (phases[i] == RECEIVING));
		assert(shiba_rpmb_claim(&f.port, &other) == -ENODEV && !other.port);
		finish(&f);
	}
}

static void check_adapter(const struct rpmb_frame *wire)
{
	struct shiba_rpmb_reader other = {};
	struct shiba_rpmb_port second;
	struct fixture f;

	/* Two independent ports cannot separately claim the same HBA.
	 * Shutting down the loser must leave the original holder intact.
	 */
	init(&f, wire);
	shiba_rpmb_port_init(&second, &transport, &f, SHIBA_RPMB_COUNTED_ONLY);
	assert(shiba_rpmb_claim(&second, &other) == -EBUSY && !other.port);
	shiba_rpmb_shutdown(&second);
	assert(!pthread_mutex_destroy(&second.lock.native));
	assert(!f.closes);
	exchange(&f, f.received);
	assert(f.dispatched == 3 && f.commits == 1);
	shiba_ready_revoke(&f.hba);
	exchange(&f, -EIO);
	exchange(&f, -ENODEV);
	assert(f.dispatched == 3 && f.closes == 1);
	finish(&f);

	/* A reset during claim cannot strand an acquired adapter or
	 * publish a reader. A fresh port cannot reopen that adapter.
	 */
	f = (struct fixture){ .revoke_claim = true };
	assert(!pthread_mutex_init(&f.hba.shiba_ready.lock, NULL));
	shiba_rpmb_port_init(&f.port, &transport, &f, SHIBA_RPMB_COUNTED_ONLY);
	assert(shiba_rpmb_claim(&f.port, &f.reader) == -ENODEV && !f.reader.port);
	assert(f.closes == 1 && f.hba.shiba_ready.phase == SHIBA_CLOSED);
	shiba_rpmb_port_init(&second, &transport, &f, SHIBA_RPMB_COUNTED_ONLY);
	assert(shiba_rpmb_claim(&second, &other) == -EBUSY && !other.port);
	shiba_rpmb_shutdown(&second);
	assert(!pthread_mutex_destroy(&second.lock.native));
	finish(&f);
}

static unsigned check_completions(const struct rpmb_frame *wire)
{
	const int phases[] = { TESTING_READY, RETESTING_READY, SENDING, RECEIVING };
	struct fixture f;
	unsigned cases = 0;

	for (unsigned i = 0; i < sizeof(phases) / sizeof(*phases); i++) {
		for (int fault = RESET_ARMED; fault < END_FAULTS; fault++) {
			if (fault == RESET_COMMIT && phases[i] != RECEIVING)
				continue;
			init(&f, wire);
			f.ready[0] = fixed_reset;
			f.fault_phase = phases[i];
			f.disrupt = fault;
			exchange(&f, -EIO);
			assert(f.hba.shiba_ready.phase == SHIBA_CLOSED && f.closes == 1);
			exchange(&f, -ENODEV);
			assert(f.dispatched == i + (fault != RESET_ARMED));
			assert(f.checks == (i ? 2U : 1U));
			assert(f.sends == (i >= 2) && f.receives == (i == 3));
			finish(&f);
			cases++;
		}
	}
	return cases;
}

static void check_markers(struct shiba_rpmb_status s, const struct utp_upiu_rsp *good,
			  const struct utp_upiu_rsp *bad, size_t error_byte)
{
	const size_t bytes = s.received_upiu_bytes;
	const size_t prefix = bytes == 52 ? 64 : bytes;
	const enum shiba_completion counted = s.result ? SHIBA_RESET_NOTICE : SHIBA_GOOD;
	const enum shiba_completion covered =
		s.result ? SHIBA_COVERED_RESET : SHIBA_COVERED_GOOD;
	union response_slot marked, full, slot;

	for (size_t i = 0; i < sizeof(marked.bytes); i++)
		marked.bytes[i] = shiba_ready_marker(i);
	full = marked;
	memcpy(full.bytes, good, bytes);
	memset(full.bytes + bytes, 0, prefix - bytes);
	capture_slot(&s, &full);
	assert(s.changed_prefix == prefix && s.changed_bytes == prefix);
	assert(assess_response(&s) == counted);
	if (prefix > bytes) {
		s.received_upiu_bytes = prefix;
		assert(assess_response(&s) == SHIBA_INVALID);
		s.received_upiu_bytes = bytes;
		s.upiu_capacity = prefix - 1;
		assert(assess_response(&s) == SHIBA_INVALID);
		s.upiu_capacity = sizeof(full.bytes);
		s.rsp.header.response = 0;
		assert(assess_response(&s) == SHIBA_INVALID);
	}
	for (size_t i = 0; i < prefix; i++) {
		/* A collision is indistinguishable from an unwritten byte. */
		slot = full;
		slot.bytes[i] = marked.bytes[i];
		capture_slot(&s, &slot);
		assert(assess_response(&s) == SHIBA_INVALID);
	}
	for (size_t i = 0; i <= sizeof(marked.bytes); i++) {
		bool expected = i == bytes || i == prefix;

		slot = marked;
		memcpy(slot.bytes, good, min(i, bytes));
		if (i > bytes)
			memset(slot.bytes + bytes, 0, i - bytes);
		capture_slot(&s, &slot);
		assert(assess_response(&s) == (expected ? counted : SHIBA_INVALID));
		s.received_upiu_bytes = 0;
		assert(assess_response(&s) == (expected ? covered : SHIBA_INVALID));
		s.received_upiu_bytes = bytes;
	}
	/* Hide the error in a hypothetical zero-padded short DMA. Even the
	 * entire marked slot now matches the good completion byte for byte.
	 */
	slot = marked;
	memcpy(slot.bytes, bad, error_byte);
	memset(slot.bytes + error_byte, 0, prefix - error_byte);
	assert(!memcmp(&slot, &full, sizeof(slot)));
	capture_slot(&s, &slot);
	s.received_upiu_bytes = error_byte;
	assert(assess_response(&s) == SHIBA_INVALID);
	s.received_upiu_bytes = 0;
	assert(assess_response(&s) == covered);
	for (s.ocs = 1; s.ocs <= 0xf; s.ocs++)
		assert(assess_response(&s) == SHIBA_INVALID);
}

/* Hold OCS and normalized status constant. Compare the entire response slot,
 * including the bytes that the host cleared before the simulated DMA.
 */
static unsigned check_prefixes(const struct outcome *source, unsigned tag,
			       size_t first_match, size_t error_byte)
{
	const size_t bytes = source->received;
	struct shiba_rpmb_status s = {
		.tag = tag, .ocs = OCS_SUCCESS, .upiu_capacity = 512,
		.changed_prefix = bytes, .changed_bytes = bytes,
		.result = source->result, .received_upiu_bytes = bytes,
	};
	struct utp_upiu_rsp good = {}, bad;

	encode_response(&good, tag, source);
	assert(first_match <= error_byte && error_byte < bytes && bytes <= sizeof(good));
	s.rsp = good;
	assert(assess_response(&s) == (source->result ? SHIBA_RESET_NOTICE : SHIBA_GOOD));
	for (unsigned ocs = 1; ocs <= 0xf; ocs++) {
		s.ocs = ocs;
		assert(assess_response(&s) == SHIBA_INVALID);
	}
	s.ocs = OCS_SUCCESS;
	bad = good;
	/* Nonzero low residual byte on GOOD, or nonzero ASCQ on a reset. */
	((u8 *)&bad)[error_byte] = 1;
	s.rsp = bad;
	assert(assess_response(&s) == SHIBA_INVALID);
	check_markers(s, &good, &bad, error_byte);
	for (size_t n = 0; n < bytes; n++) {
		memset(&s.rsp, 0xaa, sizeof(s.rsp));
		prepare_response(&s.rsp);
		memcpy(&s.rsp, &good, n);
		assert((memcmp(&s.rsp, &good, sizeof(good)) == 0) == (n >= first_match));
		s.received_upiu_bytes = n;
		assert(assess_response(&s) == SHIBA_INVALID);

		prepare_response(&s.rsp);
		memcpy(&s.rsp, &bad, n);
		assert((memcmp(&s.rsp, &good, sizeof(good)) == 0) ==
		       (n >= first_match && n <= error_byte));
		assert(assess_response(&s) == SHIBA_INVALID);
		s.received_upiu_bytes = 0;
		assert(assess_response(&s) == (n >= first_match && n <= error_byte ?
		       (source->result ? SHIBA_COVERED_RESET : SHIBA_COVERED_GOOD) :
		       SHIBA_INVALID));
	}
	return bytes;
}

static void check_delivery(void)
{
	const struct outcome clean = { .received = 32 };
	const size_t residual = offsetof(struct utp_upiu_rsp, sr.residual_transfer_count);
	const size_t sense = offsetof(struct utp_upiu_rsp, sr.sense_data);
	const unsigned tags[] = { 0, 13 };
	unsigned cuts = 0;

	for (size_t i = 0; i < sizeof(tags) / sizeof(*tags); i++) {
		unsigned tag = tags[i];

		cuts += check_prefixes(&clean, tag, tag ? 4 : 3, residual + 3);
		cuts += check_prefixes(&fixed_reset, tag, 47, sense + 13);
		cuts += check_prefixes(&descriptor, tag, 37, sense + 3);
	}
	printf("Shiba UPIU rejected %u short valid and %u short malformed copies\n", cuts, cuts);
	puts("Shiba marker prefixes 0..512 checked, six padded short replies stayed uncounted");
}

static void check_lengths(void)
{
	struct shiba_rpmb_status s = {
		.tag = 17, .ocs = OCS_SUCCESS, .upiu_capacity = 512, .received_upiu_bytes = 32,
		.changed_prefix = 32, .changed_bytes = 32,
		.rsp.header = { .lun = UFS_UPIU_RPMB_WLUN, .task_tag = 17,
				.transaction_code = UPIU_TRANSACTION_RESPONSE },
	};
	struct utp_upiu_rsp *rsp = &s.rsp;

	/* Hold the other two lengths fixed while varying each one. */
	s.upiu_capacity = ALIGNED_UPIU_SIZE + 1;
	assert(assess_response(&s) == SHIBA_INVALID);
	s.upiu_capacity = ALIGNED_UPIU_SIZE;
	s.received_upiu_bytes = SIZE_MAX;
	assert(assess_response(&s) == SHIBA_INVALID);
	for (unsigned bytes = 0; bytes <= 512; bytes++) {
		s.received_upiu_bytes = bytes;
		assert((assess_response(&s) == SHIBA_GOOD) == (bytes == 32));
	}
	s.received_upiu_bytes = 32;
	for (unsigned len = 0; len <= UINT16_MAX; len++) {
		rsp->header.data_segment_length = htobe16(len);
		assert((assess_response(&s) == SHIBA_GOOD) == (len == 0));
	}
	s.result = rsp->header.status = SAM_STAT_CHECK_CONDITION;
	s.changed_prefix = s.changed_bytes = 52;
	memcpy(rsp->sr.sense_data, fixed_reset.sense, sizeof(fixed_reset.sense));
	rsp->sr.sense_data_len = htobe16(18);
	rsp->header.data_segment_length = htobe16(20);
	for (unsigned bytes = 0; bytes <= 512; bytes++) {
		s.received_upiu_bytes = bytes;
		assert((assess_response(&s) == SHIBA_RESET_NOTICE) == (bytes == 52));
	}
	s.received_upiu_bytes = 52;
	for (unsigned capacity = 0; capacity <= 512; capacity++) {
		s.upiu_capacity = capacity;
		assert((assess_response(&s) == SHIBA_RESET_NOTICE) == (capacity >= 52));
	}
	for (unsigned len = 0; len <= UINT16_MAX; len++) {
		rsp->header.data_segment_length = htobe16(len);
		assert((assess_response(&s) == SHIBA_RESET_NOTICE) == (len == 20));
	}
	rsp->header.data_segment_length = htobe16(20);
	for (unsigned len = 0; len <= UINT16_MAX; len++) {
		rsp->sr.sense_data_len = htobe16(len);
		assert((assess_response(&s) == SHIBA_RESET_NOTICE) == (len == 18));
	}
}

static void check_scsi_return(void)
{
	struct utp_upiu_rsp rsp = {
		.header = { .transaction_code = UPIU_TRANSACTION_RESPONSE },
	};
	u8 data[512], control[512];
	int reported = -1;

	memset(data, 0xa5, sizeof(data));
	memcpy(control, data, sizeof(data));
	assert(!shiba_test_scsi_return(&rsp, OCS_SUCCESS, data, sizeof(data), &reported));
	assert(!reported && !memcmp(data, control, sizeof(data)));

	/* Linux converts an underflow residual into a zeroed data tail. An
	 * RPMB caller that omits scsi_exec_args cannot recover the byte count.
	 */
	rsp.header.flags = UPIU_RSP_FLAG_UNDERFLOW;
	rsp.sr.residual_transfer_count = htobe32(17);
	reported = -1;
	assert(!shiba_test_scsi_return(&rsp, OCS_SUCCESS, data, sizeof(data), &reported));
	assert(reported == 17 && !memcmp(data, control, sizeof(data) - 17));
	assert(!memchr_inv(data + sizeof(data) - 17, 0, 17));
	memset(data, 0xa5, sizeof(data));
	assert(!shiba_test_scsi_return(&rsp, OCS_SUCCESS, data, sizeof(data), NULL));
	assert(!memchr_inv(data + sizeof(data) - 17, 0, 17));

	/* The UFS translation does not turn the raw overflow flag into a
	 * residual or an error. A transport must retain the raw response.
	 */
	rsp.header.flags = UPIU_RSP_FLAG_OVERFLOW;
	reported = -1;
	memset(data, 0xa5, sizeof(data));
	assert(!shiba_test_scsi_return(&rsp, OCS_SUCCESS, data, sizeof(data), &reported));
	assert(!reported && !memcmp(data, control, sizeof(data)));
	for (unsigned int ocs = 1; ocs <= MASK_OCS; ocs++) {
		reported = -1;
		assert(shiba_test_scsi_return(&rsp, ocs, data, sizeof(data), &reported));
		assert(!reported);
	}
	puts("Shiba SCSI return kept residual only when requested and left overflow out of result");
}

static void check_trusty_policy(const struct rpmb_frame *wire)
{
	struct fixture f;

	init_policy(&f, wire, SHIBA_RPMB_TRUSTY_AUTHENTICATES);
	f.ready[0] = fixed_reset;
	f.no_counts = true;
	exchange(&f, f.received);
	assert(f.checks == 2 && f.sends == 1 && f.receives == 1 && f.commits == 1);
	finish(&f);

	init_policy(&f, wire, SHIBA_RPMB_TRUSTY_AUTHENTICATES);
	f.ready[0] = fixed_reset;
	f.no_counts = true;
	f.received--;
	retired(&f, -EIO, 1);

	init_policy(&f, wire, SHIBA_RPMB_TRUSTY_AUTHENTICATES);
	f.ready[0] = fixed_reset;
	f.no_counts = true;
	f.fault_phase = RECEIVING;
	f.disrupt = MARKER_HOLE;
	retired(&f, -EIO, 1);
	puts("Shiba Trusty policy admitted covered UPIUs and still required exact frame bytes");
}

/* The simulated adapter reports a full transfer and a good UPIU even if
 * part of one frame was never copied. Keep the other frame intact.
 */
static void skip_copy(const struct rpmb_frame *wire, bool miss, size_t at, size_t bytes)
{
	struct fixture f;

	init(&f, wire);
	if (miss) {
		assert(f.query.blocks == 1 && f.query.operation == RPMB_READ_DATA);
		memset(f.response.frames[0].data, 0, sizeof(wire->data));
		f.response.frames[0].result = htobe16(4);
	}
	f.skip_at = at;
	f.skip_bytes = bytes;
	retired(&f, -EPROTO, 1);
}

static unsigned check_frame_copies(const struct rpmb_frame *wire, bool miss)
{
	const size_t size = sizeof(*wire);
	const size_t result = offsetof(struct rpmb_frame, result);
	unsigned frames = be16toh(wire->block_count) == 2 ? 2 : 1;
	unsigned cases = 0;

	for (unsigned i = 0; i < frames; i++) {
		for (size_t cut = 0; cut < size; cut++) {
			skip_copy(wire, miss, i * size + cut, size - cut);
			cases++;
		}
		/* The final prefix already exercises a missing last byte. */
		for (size_t j = result; j + 1 < size; j++) {
			skip_copy(wire, miss, i * size + j, 1);
			cases++;
		}
	}
	return cases;
}

static void check_faults(const struct rpmb_frame *wire)
{
	const ssize_t results[] = { -EIO, -ETIMEDOUT, -ENOENT, -ERANGE, 0, 1, 511, 512,
				    513, 1023, 1024, 1025 };
	struct fixture f;

	for (size_t i = 0; i < sizeof(results) / sizeof(results[0]); i++) {
		if (results[i] != 512) {
			init(&f, wire);
			f.sent = results[i];
			retired(&f, -EIO, 0);
		}
		init(&f, wire);
		if (results[i] == f.received) {
			exchange(&f, f.received);
			finish(&f);
		} else {
			f.received = results[i];
			retired(&f, -EIO, 1);
		}
	}

	unsigned count = be16toh(wire->block_count) == 2 ? 2 : 1;
	for (unsigned i = 0; i < count; i++) {
		for (unsigned j = 0; j < 16; j++) {
			init(&f, wire);
			f.response.frames[i].nonce[j] ^= 1;
			retired(&f, -EPROTO, 1);
		}
		init(&f, wire);
		f.response.frames[i].addr ^= htobe16(1);
		retired(&f, -EPROTO, 1);
		init(&f, wire);
		f.response.frames[i].block_count ^= htobe16(1);
		retired(&f, -EPROTO, 1);
		init(&f, wire);
		f.response.frames[i].req_resp = htobe16(0x0300);
		retired(&f, -EPROTO, 1);
		const u16 errors[] = { 1, 2, 3, 4, 5, 6, 7, 0x80, 0x84, 0xffff };
		for (size_t j = 0; j < sizeof(errors) / sizeof(errors[0]); j++) {
			init(&f, wire);
			f.response.frames[i].result = htobe16(errors[j]);
			/* An address miss with data is invalid even for a single. */
			retired(&f, -EPROTO, 1);
		}
	}
}

int main(void)
{
	struct rpmb_frame counter = request(2, 0, 0);
	struct rpmb_frame read = request(4, 65535, 1);
	struct rpmb_frame pair = request(4, 0, 2);
	struct fixture f;

	check_inputs();
	check_ufs_adapter();
	check_reset(&counter);
	check_reset(&pair);
	check_lifetime(&pair);
	check_adapter(&pair);
	check_lengths();
	check_scsi_return();
	check_trusty_policy(&read);
	check_delivery();
	unsigned cases = check_completions(&counter) + check_completions(&read)
			 + check_completions(&pair);
	printf("Shiba adapter ownership, 16-bit UPIU lengths and %u completion faults passed\n", cases);
	puts("Shiba RPMB readiness, no OUT retry, single owner and reset in all four phases passed");
	unsigned skipped = check_frame_copies(&counter, false) + check_frame_copies(&read, false)
			 + check_frame_copies(&read, true) + check_frame_copies(&pair, false);
	printf("Shiba RPMB rejected %u incomplete frame copies with full counts\n", skipped);
	check_faults(&counter);
	check_faults(&read);
	check_faults(&pair);
	init(&f, &read);
	memset(f.response.frames[0].data, 0, 256);
	f.response.frames[0].result = htobe16(4);
	exchange(&f, 512);
	assert(atomic_read(&f.port.phase) == READY);
	f.response.frames[0].result = 0;
	exchange(&f, 512);
	finish(&f);

	const struct shiba_rpmb_transport incomplete = { .send = send_frame, .receive = receive_frames };
	struct shiba_rpmb_port port;
	struct shiba_rpmb_reader other = {};
	shiba_rpmb_port_init(&port, &incomplete, &f, SHIBA_RPMB_COUNTED_ONLY);
	assert(shiba_rpmb_claim(&port, &other) == -ENODEV && !other.port);
	shiba_rpmb_shutdown(&port);
	assert(!pthread_mutex_destroy(&port.lock.native));
	puts("Shiba RPMB reader passed operation, bounds, contention, completion and reply checks");
	return 0;
}
#endif
