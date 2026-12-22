// SPDX-License-Identifier: GPL-2.0-only
/* Included from the memory-only UFS adapter. Recreate the one-shot state
 * for each simulated boot. No real Trusty connection or storage device.
 */
#include "../handheld-storage-ipc.h"
#define complete(p) do { ++*(p); } while (0)
static int wait_for_completion_timeout(int *event, long timeout);
#define mb_avail_space(m) ((m)->buf_sz - (m)->wpos)
#define kfree_sensitive(p) do { explicit_bzero(p, sizeof(*(p))); free(p); } while (0)
static void *mb_put_data(struct tipc_msg_buf *, size_t);
static struct tipc_msg_buf *tipc_chan_get_txbuf_timeout(struct tipc_chan *, long);
static void tipc_chan_put_txbuf(struct tipc_chan *, struct tipc_msg_buf *);
static int tipc_chan_queue_msg(struct tipc_chan *, struct tipc_msg_buf *);
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-parameter"
#define CONFIG_SHIBA_STORAGE_FIRST_TEST 1
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#ifdef CONFIG_SHIBA_STORAGE_FOLLOW_TEST
enum { reply_limit = 12, follow_limit = 8 };
static const char trigger[] = "generate-read-sequence\n", wrong_trigger[] = "generate-read-two\n";
#elif defined(CONFIG_SHIBA_STORAGE_GENERATE_TEST)
enum { reply_limit = 12 };
static const char trigger[] = "ready-generate\n", wrong_trigger[] = "ready-once\n";
#elif defined(CONFIG_SHIBA_STORAGE_READY_TEST)
enum { reply_limit = 12 };
static const char trigger[] = "ready-once\n", wrong_trigger[] = "missing-both\n";
#elif defined(CONFIG_SHIBA_STORAGE_FALLBACK_TEST)
enum { reply_limit = 12 };
static const char trigger[] = "missing-both\n", wrong_trigger[] = "missing-once\n";
#elif defined(CONFIG_SHIBA_STORAGE_MISSING_TEST)
enum { reply_limit = 12 };
static const char trigger[] = "missing-once\n", wrong_trigger[] = "inspect-open\n";
#elif defined(CONFIG_SHIBA_STORAGE_OPEN_TEST)
enum { reply_limit = 12 };
static const char trigger[] = "inspect-open\n", wrong_trigger[] = "read-walk\n";
#elif defined(CONFIG_SHIBA_STORAGE_WALK_TEST)
enum { reply_limit = 12 };
static const char trigger[] = "read-walk\n", wrong_trigger[] = "read-pair\n";
#elif defined(CONFIG_SHIBA_STORAGE_PAIR_TEST)
enum { reply_limit = 5 };
static const char trigger[] = "read-pair\n", wrong_trigger[] = "read-last\n";
#elif defined(CONFIG_SHIBA_STORAGE_LAST_TEST)
enum { reply_limit = 4 };
static const char trigger[] = "read-last\n", wrong_trigger[] = "read-third\n";
#elif defined(CONFIG_SHIBA_STORAGE_THIRD_TEST)
enum { reply_limit = 3 };
static const char trigger[] = "read-third\n", wrong_trigger[] = "read-counter\n";
#elif defined(CONFIG_SHIBA_STORAGE_COUNTER_TEST)
enum { reply_limit = 2 };
static const char trigger[] = "read-counter\n", wrong_trigger[] = "read\n";
#else
enum { reply_limit = 1 };
static const char trigger[] = "read\n", wrong_trigger[] = "read-counter\n";
#endif
#include "shiba-storage-first.h"
#ifndef CONFIG_SHIBA_STORAGE_FOLLOW_TEST
enum { follow_limit = 0 };
#endif
static bool admin, resume_fail;
static int pm_refs;
static void unlock_trial(bool **held)
{
	mutex_unlock(*held);
}

static bool *lock_trial(bool *held)
{
	mutex_lock(held);
	return held;
}

#define guard(type) bool *held __attribute__((cleanup(unlock_trial))) = lock_trial
#define dev_get_drvdata(dev) (&sim.host.hba)
#define capable(cap) admin
#define sysfs_emit(buf, ...) snprintf(buf, 256, __VA_ARGS__)
#define ufshcd_rpm_get_sync(hba) (pm_refs++, resume_fail ? -EIO : 0)
#define ufshcd_rpm_put_sync(hba) do { assert(pm_refs-- == 1); } while (0)
#define DEVICE_ATTR_ADMIN_RO(name) const char ready_attribute[] = #name
#define DEVICE_ATTR_ADMIN_RW(name) const char trial_attribute[] = #name
#include "shiba-storage-trial.h"
#pragma GCC diagnostic pop
#undef kfree_sensitive

enum first_fault {
	F_OK, F_CONNECT, F_SILENT, F_EARLY, F_WRONG_DST, F_DUPLICATE, F_WRITE,
	F_LAST, F_TX_ALLOC, F_TX_SHORT, F_DETACH, F_LATE_REQUEST, F_UNDERFLOW,
	F_DISCONNECT_READ, F_TX_FAIL, F_NO_NEXT, F_BAD_NEXT, F_LATE_NEXT, F_TOTAL,
	F_COUNTER_WRITE, F_COUNTER_RANGE, F_COUNTER_READ, F_COUNTER_DUP, F_COUNTER_SHORT,
	F_COUNTER_TX_FAIL, F_COUNTER_LOST, F_THIRD_TIMEOUT, F_THIRD_BAD, F_THIRD_COUNTER,
	F_THIRD_WRITE, F_COUNTER_PEER, F_THIRD_LATE, F_THIRD_SINGLE,
	F_THIRD_LAST, F_THIRD_SHORT, F_THIRD_TX_FAIL, F_THIRD_DUP, F_THIRD_PEER,
	F_FOURTH_TIMEOUT, F_FOURTH_LATE, F_FOURTH_BAD, F_FOURTH_WRITE, F_FOURTH_SINGLE,
	F_FOURTH_SHORT, F_FOURTH_TX_FAIL, F_FOURTH_DUP, F_FOURTH_PEER, F_FOURTH_COUNTER,
	F_FIFTH_TIMEOUT, F_FIFTH_LATE, F_FIFTH_BAD, F_FIFTH_WRITE, F_FIFTH_SINGLE, F_FIFTH_COUNTER, F_FIFTH_PAIR,
	F_FIFTH_LAST, F_FIFTH_SHORT, F_FIFTH_PARTIAL, F_FIFTH_TX_SMALL, F_FIFTH_TX_FAIL,
	F_FIFTH_PEER, F_FIFTH_DUP, F_SIXTH_TIMEOUT, F_SIXTH_LATE, F_SIXTH_BAD,
	F_SIXTH_WRITE, F_SIXTH_PAIR, F_SIXTH_FILE,
	F_WALK_SAME, F_WALK_DISTINCT, F_WALK_EARLY_FILE, F_WALK_MIDDLE_FILE,
	F_WALK_END_FILE, F_WALK_END_TIMEOUT, F_WALK_END_LATE, F_WALK_MIDDLE_DUP,
	F_WALK_MIDDLE_SHORT, F_WALK_MIDDLE_PEER, F_WALK_MIDDLE_WRITE,
	F_WALK_LAST_PAIR_SHORT,
	F_OPEN_PERSIST, F_OPEN_ALT, F_OPEN_OTHER, F_OPEN_DATA_END, F_OPEN_NSP_EARLY,
	F_MISSING_OK, F_MISSING_EARLY, F_MISSING_CAP, F_MISSING_REPEAT, F_MISSING_ALT,
	F_MISSING_WRITE, F_MISSING_TIMEOUT, F_MISSING_LATE, F_MISSING_BAD,
	F_MISSING_SHORT_TX, F_MISSING_ALLOC, F_MISSING_TX_FAIL, F_MISSING_DUP,
	F_MISSING_PEER, F_MISSING_DROP,
	F_FALLBACK_OK, F_FALLBACK_EARLY, F_FALLBACK_CAP, F_FALLBACK_PRIMARY,
	F_FALLBACK_FLAGS, F_FALLBACK_WRITE, F_FALLBACK_BAD, F_FALLBACK_PEER,
	F_FALLBACK_TIMEOUT, F_FALLBACK_LATE, F_FALLBACK_DROP, F_FALLBACK_DUP,
	F_FALLBACK_ALLOC, F_FALLBACK_SHORT_TX, F_FALLBACK_TX_FAIL,
	F_COMMAND_READY, F_COMMAND_TRANSACTION, F_COMMAND_WRITE, F_COMMAND_UNKNOWN,
	F_COMMAND_FLAGS, F_COMMAND_BAD_SIZE, F_COMMAND_RESPONSE, F_COMMAND_SHORT,
	F_READY_IDLE, F_READY_READ, F_READY_WRITE, F_READY_EARLY, F_READY_CAP,
	F_READY_ALLOC, F_READY_SHORT_TX, F_READY_TX_FAIL, F_READY_DUP, F_READY_PEER,
	F_READY_DROP, F_READY_LATE,
	F_FOLLOW_OK, F_FOLLOW_IDLE, F_FOLLOW_WRITE, F_FOLLOW_COMMAND, F_FOLLOW_CAP,
	F_FOLLOW_PRECLAIM, F_FOLLOW_PEER, F_FOLLOW_FLAGS, F_FOLLOW_SINGLE,
	F_FOLLOW_WRITE_FIRST, F_FOLLOW_ALLOC, F_FOLLOW_SHORT_TX, F_FOLLOW_TX_FAIL,
	F_FOLLOW_IO_SHORT, F_FOLLOW_DUP, F_FOLLOW_DROP,
	F_FOLLOW_SAME, F_FOLLOW_SECOND_PEER, F_FOLLOW_SECOND_SHORT, F_FOLLOW_SECOND_DUP,
	F_FOLLOW_CYCLE, F_FOLLOW_EIGHTH_SHORT, F_FOLLOW_EIGHTH_PEER, F_FOLLOW_MIDDLE_COMMAND,
};

static bool follow_case(enum first_fault fault)
{
	return fault >= F_FOLLOW_OK && fault <= F_FOLLOW_MIDDLE_COMMAND;
}

static bool missing_case(enum first_fault fault)
{
	return fault >= F_MISSING_OK && fault <= F_FOLLOW_MIDDLE_COMMAND;
}

static bool fallback_case(enum first_fault fault)
{
	return fault >= F_FALLBACK_OK && fault <= F_FOLLOW_MIDDLE_COMMAND;
}

static unsigned missing_limit(enum first_fault fault)
{
#ifdef CONFIG_SHIBA_STORAGE_FALLBACK_TEST
	if (fallback_case(fault) || fault == F_MISSING_ALT)
		return 2;
#endif
	return missing_case(fault) ? 1 : 0;
}

static unsigned missing_at(enum first_fault fault)
{
	return fault == F_MISSING_EARLY || fault == F_FALLBACK_EARLY ? 4 :
		fault == F_MISSING_CAP || fault == F_FALLBACK_CAP || fault == F_READY_CAP || fault == F_FOLLOW_CAP ? 12 : 8;
}

static struct {
	struct tipc_chan chan;
	enum first_fault fault;
	bool counter_next;
	const void *input;
	u8 tx[sizeof(struct tipc_msg_hdr) + sizeof(struct shiba_storage_reply)];
	struct tipc_msg_buf mb;
	struct shiba_storage_reply packet;
	size_t queued;
	unsigned int allocated, returned, replies, shutdown, destroyed, absent, ready, follow;
	bool follow_requested;
} ipc;

static struct tipc_chan *tipc_create_channel(struct device *dev, const struct tipc_chan_ops *ops,
					    void *arg)
{
	assert((dev == sim.host.hba.dev || (!dev && trial_lock && pm_refs == 1)) &&
	       ops == &first_ops && !arg);
	ipc.chan = (struct tipc_chan){ .local = 1024, .remote = 1000 };
	return &ipc.chan;
}

static void deliver(bool next)
{
	u8 bytes[sizeof(struct tipc_msg_hdr) + sizeof(first.request)] = {};
	struct tipc_msg_hdr *hdr = (void *)bytes;
	struct tipc_msg_buf mb = { bytes, sizeof(*hdr), sizeof(bytes), sizeof(bytes) };

	hdr->dst = ipc.chan.local + (ipc.fault == F_WRONG_DST);
	hdr->len = sizeof(first.request);
	memcpy(hdr->data, ipc.input, hdr->len);
	if (next && ipc.counter_next && (ipc.replies == 1 || ipc.fault == F_THIRD_COUNTER ||
	    (ipc.replies == 3 && ipc.fault == F_FOURTH_COUNTER) ||
	    (ipc.replies == 4 && ipc.fault == F_FIFTH_COUNTER))) {
		/* Synthetic follow-up of the class seen on the single-reply boot. */
		hdr->data[4]++;
		hdr->data[524]++;
		memset(hdr->data + 544, 0, 4);
		hdr->data[551] = RPMB_GET_WRITE_COUNTER;
		if (ipc.fault == F_COUNTER_PEER)
			hdr->src = ipc.chan.remote + 1;
		if (ipc.fault == F_COUNTER_WRITE)
			hdr->data[551] = RPMB_WRITE_DATA;
		if (ipc.fault == F_COUNTER_RANGE)
			hdr->data[545] = 1;
		if (ipc.fault == F_COUNTER_READ) {
			hdr->data[547] = 1;
			hdr->data[551] = RPMB_READ_DATA;
		}
	} else if (next || ipc.fault == F_LAST) {
		hdr->data[544] = hdr->data[545] = 255;
		if (reply_limit >= 4 && ipc.replies >= 3) {
			hdr->data[4] += 3;
			hdr->data[524] += 3;
		}
		if (ipc.fault == F_THIRD_SINGLE || ipc.fault == F_FOURTH_SINGLE ||
		    (ipc.replies == 4 && ipc.fault == F_FIFTH_SINGLE) ||
		    (reply_limit >= 3 && ipc.replies == 2 && ipc.fault != F_THIRD_LAST)) {
			/* Reproduce the observed category using a synthetic address. */
			hdr->data[4] += 2;
			hdr->data[524] += 2;
			hdr->data[544] = 0;
			hdr->data[545] = 8;
		}
		if ((ipc.replies == 4 && (ipc.fault == F_FIFTH_PAIR ||
		     (reply_limit >= 5 && ipc.fault != F_FIFTH_LAST && ipc.fault != F_FIFTH_SINGLE))) ||
		    (ipc.replies == 5 && ipc.fault == F_SIXTH_PAIR) ||
		    (reply_limit == 12 && ipc.replies >= 5 && ipc.replies < 12)) {
			/* Match the observed fifth category, using synthetic fields. */
			hdr->data[4] = 7 + ipc.replies;
			hdr->data[524] = 5 + ipc.replies;
			hdr->data[33] = 4;
			hdr->data[544] = 0;
			hdr->data[545] = ipc.fault == F_WALK_SAME ? 8 :
				8 + 2 * ((ipc.replies - 4) % (ipc.fault == F_WALK_DISTINCT ? 8 : 2));
			hdr->data[547] = 2;
		}
		if (ipc.fault == F_THIRD_BAD)
			hdr->dst++;
		if (ipc.fault == F_THIRD_WRITE)
			hdr->data[551] = RPMB_WRITE_DATA;
		if (ipc.replies == 2 && ipc.fault == F_THIRD_PEER)
			hdr->src = ipc.chan.remote + 1;
		if (ipc.replies == 3 && ipc.fault == F_FOURTH_BAD)
			hdr->flags = 1;
		if (ipc.replies == 3 && ipc.fault == F_FOURTH_PEER)
			hdr->src = ipc.chan.remote + 1;
		if (ipc.replies == 4 && ipc.fault == F_FIFTH_PEER)
			hdr->src = ipc.chan.remote + 1;
		if ((ipc.replies == 4 && ipc.fault == F_FIFTH_BAD) ||
		    (ipc.replies == 5 && ipc.fault == F_SIXTH_BAD))
			hdr->flags = 1;
		if ((ipc.replies == 3 && ipc.fault == F_FOURTH_WRITE) ||
		    (ipc.replies == 4 && ipc.fault == F_FIFTH_WRITE) ||
		    (ipc.replies == 5 && ipc.fault == F_SIXTH_WRITE))
			hdr->data[551] = RPMB_WRITE_DATA;
	}
	if (ipc.replies == 8 && ipc.fault == F_WALK_MIDDLE_PEER)
		hdr->src = ipc.chan.remote + 1;
	if (ipc.replies == 8 && ipc.fault == F_WALK_MIDDLE_WRITE)
		hdr->data[551] = RPMB_WRITE_DATA;
	if ((ipc.replies == 5 && ipc.fault == F_SIXTH_FILE) ||
	    (ipc.replies == 4 && ipc.fault == F_WALK_EARLY_FILE) ||
	    (ipc.replies == 8 && ipc.fault == F_WALK_MIDDLE_FILE) ||
	    (ipc.replies == 12 && ipc.fault == F_WALK_END_FILE)) {
		hdr->data[0] = 4;
		hdr->data[12] = hdr->len = SHIBA_STORAGE_HEADER;
		hdr->data[13] = 0;
		mb.wpos = sizeof(*hdr) + hdr->len;
	}
	if ((ipc.replies == 8 && (ipc.fault == F_OPEN_PERSIST ||
	     ipc.fault == F_OPEN_ALT || ipc.fault == F_OPEN_OTHER)) ||
	    (ipc.replies == 12 && ipc.fault == F_OPEN_DATA_END) ||
	    (ipc.replies == 4 && ipc.fault == F_OPEN_NSP_EARLY)) {
		const char *name = ipc.fault == F_OPEN_PERSIST ? "persist/0" :
			ipc.fault == F_OPEN_ALT ? "alternate/0" :
			ipc.fault == F_OPEN_DATA_END ? "0" :
			ipc.fault == F_OPEN_NSP_EARLY ? "persist/nsp" : "unlisted-object";
		u32 flags = htole32(ipc.fault == F_OPEN_OTHER ? 0x80000000u :
			ipc.fault == F_OPEN_ALT ? 3 : ipc.fault == F_OPEN_DATA_END ? 0 :
			ipc.fault == F_OPEN_NSP_EARLY ? 4 : 1);
		u32 message = htole32(ipc.fault == F_OPEN_OTHER ? 0x80000000u :
			ipc.fault == F_OPEN_ALT ? 6 : ipc.fault == F_OPEN_DATA_END ? 1 :
			ipc.fault == F_OPEN_NSP_EARLY ? 64 : 0);

		memset(hdr->data, 0, sizeof(first.request));
		hdr->data[0] = 4;
		hdr->data[12] = hdr->len = 28 + strlen(name);
		memcpy(hdr->data + 8, &message, sizeof(message));
		memcpy(hdr->data + 24, &flags, sizeof(flags));
		memcpy(hdr->data + 28, name, strlen(name));
		mb.wpos = sizeof(*hdr) + hdr->len;
	}
	if (missing_case(ipc.fault) && ipc.absent) {
		hdr->data[33] = 4;
		hdr->data[544] = 0;
		hdr->data[545] = 8;
		hdr->data[547] = 2;
		if (ipc.fault == F_MISSING_WRITE || (ipc.absent == 2 && ipc.fault == F_FALLBACK_WRITE) || (ipc.ready && ipc.fault == F_READY_WRITE))
			hdr->data[551] = RPMB_WRITE_DATA;
		if (ipc.fault == F_MISSING_BAD || (ipc.absent == 2 && ipc.fault == F_FALLBACK_BAD))
			hdr->flags = 1;
	}
	if (missing_case(ipc.fault) &&
	    ((!ipc.absent && ipc.replies == missing_at(ipc.fault)) ||
	     (ipc.absent && (ipc.fault == F_MISSING_REPEAT || ipc.fault == F_MISSING_ALT)) ||
	     (ipc.absent == 1 && fallback_case(ipc.fault)))) {
		const char *name = ipc.absent && (ipc.fault == F_MISSING_ALT ||
			(fallback_case(ipc.fault) && ipc.fault != F_FALLBACK_PRIMARY)) ? "alternate/0" : "0";

		memset(hdr->data, 0, sizeof(first.request));
		hdr->data[0] = 4;
		hdr->data[4] = 77 + ipc.absent;
		hdr->data[12] = hdr->len = 28 + strlen(name);
		hdr->data[24] = ipc.absent && ipc.fault == F_FALLBACK_FLAGS ? 3 : 1;
		memcpy(hdr->data + 28, name, strlen(name));
		mb.wpos = sizeof(*hdr) + hdr->len;
		if (ipc.fault == F_MISSING_PEER || (ipc.absent == 1 && ipc.fault == F_FALLBACK_PEER))
			hdr->src = ipc.chan.remote + 1;
	}
	if (ipc.absent == 2 && ipc.fault >= F_COMMAND_READY && ipc.fault <= F_COMMAND_SHORT) {
		unsigned cmd = ipc.fault == F_COMMAND_TRANSACTION ? 18 :
			ipc.fault == F_COMMAND_WRITE ? 10 : ipc.fault == F_COMMAND_UNKNOWN ? 28 :
			ipc.fault == F_COMMAND_RESPONSE ? 31 : 30;

		memset(hdr->data, 0, sizeof(first.request));
		hdr->len = ipc.fault == F_COMMAND_WRITE ? 41 : ipc.fault == F_COMMAND_SHORT ? 23 : 24;
		hdr->data[0] = cmd;
		hdr->data[4] = 99;
		hdr->data[12] = hdr->len + (ipc.fault == F_COMMAND_BAD_SIZE);
		if (ipc.fault == F_COMMAND_FLAGS)
			hdr->data[11] = 0x80;
		if (hdr->len > 24)
			memset(hdr->data + 24, 0x6b, hdr->len - 24);
		mb.wpos = sizeof(*hdr) + hdr->len;
	}
	if (!ipc.ready && ipc.fault >= F_READY_IDLE && ipc.fault <= F_FOLLOW_MIDDLE_COMMAND &&
	    (ipc.absent == 2 || (ipc.absent == 1 && ipc.fault == F_READY_EARLY))) {
		memset(hdr->data, 0, sizeof(first.request));
		hdr->len = 24;
		hdr->data[0] = 30;
		hdr->data[4] = 99;
		hdr->data[12] = 24;
		mb.wpos = sizeof(*hdr) + hdr->len;
		if (ipc.fault == F_READY_PEER)
			hdr->src = ipc.chan.remote + 1;
	}
	if (ipc.ready && follow_case(ipc.fault)) {
		/* A new peer request, copied from a buffer poisoned after this call. */
		memcpy(hdr->data, ipc.input, sizeof(first.request));
		hdr->data[4] = 117 + ipc.follow;
		hdr->data[524] = 11 + ipc.follow;
		hdr->data[33] = 4;
		hdr->data[544] = 0;
		hdr->data[545] = ipc.fault == F_FOLLOW_SAME ? 16 : 16 + 2 * (ipc.fault == F_FOLLOW_CYCLE ? ipc.follow % 3 : ipc.follow);
		hdr->data[547] = 2;
		hdr->len = sizeof(first.request);
		mb.wpos = sizeof(*hdr) + hdr->len;
		if ((!ipc.follow && ipc.fault == F_FOLLOW_PEER) ||
		    (ipc.follow == 1 && ipc.fault == F_FOLLOW_SECOND_PEER) ||
		    (ipc.follow == 7 && ipc.fault == F_FOLLOW_EIGHTH_PEER))
			hdr->src++;
		if (!ipc.follow && ipc.fault == F_FOLLOW_FLAGS)
			hdr->data[8] = 1;
		if (!ipc.follow && ipc.fault == F_FOLLOW_SINGLE) {
			hdr->data[33] = 2;
			hdr->data[547] = 1;
		}
		if ((!ipc.follow && ipc.fault == F_FOLLOW_WRITE_FIRST) ||
		    (ipc.follow && ipc.fault == F_FOLLOW_WRITE))
			hdr->data[551] = RPMB_WRITE_DATA;
		if ((ipc.follow && ipc.fault == F_FOLLOW_COMMAND) ||
		    (ipc.follow == 4 && ipc.fault == F_FOLLOW_MIDDLE_COMMAND)) {
			memset(hdr->data, 0, sizeof(first.request));
			hdr->data[0] = 8;
			hdr->data[12] = hdr->len = 41;
			memset(hdr->data + 24, 0x6b, 17);
			mb.wpos = sizeof(*hdr) + hdr->len;
		}
	}
	if (ipc.fault == F_WRITE)
		hdr->data[551] = RPMB_WRITE_DATA;
	if (next && ipc.fault == F_BAD_NEXT)
		hdr->flags = 1;
	assert(first_ops.handle_msg(NULL, &mb) == &mb);
	memset(bytes, 0xee, sizeof(bytes));
}

static int tipc_chan_connect(struct tipc_chan *chan, const char *name)
{
	assert(!first_lock && chan == &ipc.chan && !strcmp(name, "com.android.trusty.storage.proxy"));
	if (ipc.fault == F_CONNECT)
		return -ENODEV;
	if (ipc.fault == F_EARLY)
		deliver(false);
	first_ops.handle_event(NULL, TIPC_CHANNEL_CONNECTED);
	if (ipc.fault != F_SILENT && ipc.fault != F_LATE_REQUEST)
		deliver(false);
	if (ipc.fault == F_DUPLICATE)
		deliver(false);
	return 0;
}

static int wait_for_completion_timeout(int *event, long timeout)
{
	assert(!first_lock && event == &first_event);
#ifdef CONFIG_SHIBA_STORAGE_READY_TEST
	if (first.ready_sent) {
		char phase[32];
		assert(timeout == (ipc.follow ? REPLY_TIMEOUT : FIRST_READY_TIMEOUT));
		assert(shiba_storage_ready_show(NULL, NULL, phase) > 0);
		assert(!strcmp(phase, first.phase == FIRST_DONE ? "closed\n" : "ready\n"));
#ifdef CONFIG_SHIBA_STORAGE_GENERATE_TEST
		bool live = first.phase == FIRST_FOLLOWUP && !first.generate_claimed;
		assert(shiba_storage_generate_claim(shiba_generate_request,
			       sizeof(shiba_generate_request) - 1) == live);
		assert(!shiba_storage_generate_claim(shiba_generate_request,
			        sizeof(shiba_generate_request) - 1));
#ifdef CONFIG_SHIBA_STORAGE_FOLLOW_TEST
		if (follow_case(ipc.fault) && first.phase == FIRST_FOLLOWUP &&
		    first.generate_claimed && !ipc.follow_requested) {
			ipc.follow_requested = true;
			if (ipc.fault == F_FOLLOW_IO_SHORT)
				sim.fault = PAIR_LAST;
			deliver(true);
			if (ipc.fault == F_FOLLOW_DUP)
				deliver(true);
			if (ipc.fault == F_FOLLOW_DROP)
				first_ops.handle_event(NULL, TIPC_CHANNEL_DISCONNECTED);
		}
#endif
#endif
	} else
#endif
		assert(timeout == REPLY_TIMEOUT);
	if (*event) {
		--*event;
		return 1;
	}
	/* A callback can run after expiry but before the waiter retakes the lock. */
	if (ipc.fault == F_LATE_REQUEST || ipc.fault == F_LATE_NEXT)
		deliver(ipc.fault == F_LATE_NEXT);
	if (ipc.fault == F_THIRD_LATE) {
		assert(ipc.replies == 2);
		deliver(true);
	}
	if (ipc.fault == F_FOURTH_LATE || ipc.fault == F_FIFTH_LATE) {
		assert(ipc.replies == (ipc.fault == F_FOURTH_LATE ? 3u : 4u));
		deliver(true);
	}
	if (ipc.fault == F_SIXTH_LATE) {
		assert(ipc.replies == 5);
		deliver(true);
	}
	if (ipc.fault == F_WALK_END_LATE) {
		assert(ipc.replies == 12);
		deliver(true);
	}
	if ((ipc.absent && ipc.fault == F_MISSING_LATE) ||
	    (ipc.absent == 2 && ipc.fault == F_FALLBACK_LATE))
		deliver(true);
	if (ipc.ready && ipc.fault == F_READY_LATE)
		deliver(true);
	return 0;
}

static struct tipc_msg_buf *tipc_chan_get_txbuf_timeout(struct tipc_chan *chan, long timeout)
{
	assert(!first_lock && chan == &ipc.chan && timeout == REPLY_TIMEOUT);
	if (ipc.fault == F_TX_ALLOC ||
	    (ipc.fault == F_MISSING_ALLOC && ipc.replies == missing_at(ipc.fault)) ||
	    (ipc.absent == 1 && ipc.fault == F_FALLBACK_ALLOC) ||
	    (ipc.absent == 2 && !ipc.ready && ipc.fault == F_READY_ALLOC) ||
	    (ipc.ready && ipc.fault == F_FOLLOW_ALLOC))
		return ERR_PTR(-ENOMEM);
	if (ipc.fault == F_DETACH)
		first_ops.handle_event(NULL, TIPC_CHANNEL_DISCONNECTED);
	assert(ipc.allocated == ipc.returned && ipc.allocated < reply_limit + missing_limit(ipc.fault) + (ipc.fault >= F_COMMAND_READY ? 1u : 0u) + follow_limit);
	ipc.allocated++;
	ipc.mb = (struct tipc_msg_buf){ ipc.tx, 0, sizeof(struct tipc_msg_hdr), sizeof(ipc.tx) };
	if (ipc.fault == F_TX_SHORT)
		ipc.mb.buf_sz -= 513;
	if (ipc.replies == 4 && ipc.fault == F_FIFTH_TX_SMALL)
		ipc.mb.buf_sz--;
	if ((ipc.fault == F_MISSING_SHORT_TX && ipc.replies == missing_at(ipc.fault)) ||
	    (ipc.absent == 1 && ipc.fault == F_FALLBACK_SHORT_TX) ||
	    (ipc.absent == 2 && !ipc.ready && ipc.fault == F_READY_SHORT_TX))
		ipc.mb.buf_sz = sizeof(struct tipc_msg_hdr) + 23;
	if (ipc.ready && ipc.fault == F_FOLLOW_SHORT_TX)
		ipc.mb.buf_sz = sizeof(struct tipc_msg_hdr) + 1047;
	return &ipc.mb;
}

static void *mb_put_data(struct tipc_msg_buf *mb, size_t len)
{
	assert(mb == &ipc.mb && len <= mb_avail_space(mb));
	mb->wpos += len;
	return ipc.tx + mb->wpos - len;
}

static void tipc_chan_put_txbuf(struct tipc_chan *chan, struct tipc_msg_buf *mb)
{
	assert(chan == &ipc.chan && mb == &ipc.mb && ipc.returned < ipc.allocated);
	ipc.returned++;
	memset(ipc.tx, 0, sizeof(ipc.tx));
}

static int tipc_chan_queue_msg(struct tipc_chan *chan, struct tipc_msg_buf *mb)
{
	assert(!first_lock && chan == &ipc.chan && mb == &ipc.mb && ipc.replies < reply_limit + missing_limit(ipc.fault) + (ipc.fault >= F_COMMAND_READY ? 1u : 0u) + follow_limit);
	if (ipc.ready && ipc.fault == F_FOLLOW_TX_FAIL)
		return -EIO;
	if ((ipc.fault == F_MISSING_TX_FAIL || (ipc.absent == 1 && ipc.fault == F_FALLBACK_TX_FAIL) ||
	     (ipc.absent == 2 && !ipc.ready && ipc.fault == F_READY_TX_FAIL)) &&
	    mb->wpos - sizeof(struct tipc_msg_hdr) == 24)
		return -EIO;
	if (ipc.fault == F_TX_FAIL || (ipc.replies == 1 && ipc.fault == F_COUNTER_TX_FAIL) ||
	    (ipc.replies == 2 && ipc.fault == F_THIRD_TX_FAIL) ||
	    (ipc.replies == 3 && ipc.fault == F_FOURTH_TX_FAIL) ||
	    (ipc.replies == 4 && ipc.fault == F_FIFTH_TX_FAIL))
		return -EIO;
	ipc.queued = mb->wpos - sizeof(struct tipc_msg_hdr);
	if (ipc.queued == 24) {
		struct shiba_storage_reply header = {};

		memcpy(&header, ipc.tx + sizeof(struct tipc_msg_hdr), ipc.queued);
		if (header.cmd == htole32(31)) {
			assert(!ipc.ready && ipc.absent == 2 && sim.sends == ipc.replies - 2);
			assert(header.op_id == htole32(99) && header.size == htole32(24));
			assert(!header.result && !header.flags && !header.reserved);
			ipc.ready++;
		} else {
			assert(missing_case(ipc.fault) && ipc.absent < missing_limit(ipc.fault));
			assert(sim.sends == ipc.replies - ipc.absent);
			assert(header.cmd == htole32(5) && header.op_id == htole32(77 + ipc.absent));
			assert(header.size == htole32(24) && header.result == htole32(5));
			assert(!header.flags && !header.reserved);
			ipc.absent++;
		}
	} else if (ipc.ready) {
		struct shiba_storage_reply data = {};
		assert(follow_limit == 8 && follow_case(ipc.fault) && ipc.follow < 8);
		assert(ipc.queued == 1048 && ipc.absent == 2);
		memcpy(&data, ipc.tx + sizeof(struct tipc_msg_hdr), ipc.queued);
		assert(!data.result && data.op_id == htole32(117 + ipc.follow) && data.size == htole32(1048));
		for (unsigned i = 0; i < 2; i++) {
			const struct rpmb_frame *frame = &data.payload.frames[i];
			assert(frame->req_resp == htobe16(RPMB_READ_DATA << 8));
			assert(frame->nonce[0] == 11 + ipc.follow && !memchr_inv(frame->nonce + 1, 0, 15));
			assert(frame->addr == htobe16(ipc.fault == F_FOLLOW_SAME ? 16 : 16 + 2 * (ipc.fault == F_FOLLOW_CYCLE ? ipc.follow % 3 : ipc.follow)) && frame->block_count == htobe16(2));
			assert(!memchr_inv(frame->data, 0x51 + i, sizeof(frame->data)));
		}
		ipc.follow++;
	} else {
		assert(!ipc.absent && !ipc.ready && ipc.queued == 24 + (ipc.replies >= 4 ? 1024 : 512));
		if (!ipc.replies) {
			memcpy(&ipc.packet, ipc.tx + sizeof(struct tipc_msg_hdr), ipc.queued);
		} else if (ipc.replies == 1) {
			struct shiba_storage_reply counter = {};
			const struct rpmb_frame *frame = &counter.payload.frames[0];

			memcpy(&counter, ipc.tx + sizeof(struct tipc_msg_hdr), ipc.queued);
			assert(!counter.result && counter.op_id == htole32(8) && counter.size == htole32(536));
			assert(frame->req_resp == htobe16(RPMB_GET_WRITE_COUNTER << 8));
			assert(frame->nonce[0] == 6 && frame->write_counter == htobe32(17));
			assert(!frame->addr && !frame->block_count);
		} else if (ipc.replies < 4) {
			struct shiba_storage_reply data = {};
			const struct rpmb_frame *frame = &data.payload.frames[0];

			memcpy(&data, ipc.tx + sizeof(struct tipc_msg_hdr), ipc.queued);
			assert(!data.result && data.op_id == htole32(ipc.replies == 2 ? 9 : 10) && data.size == htole32(536));
			assert(frame->req_resp == htobe16(RPMB_READ_DATA << 8));
			assert(frame->nonce[0] == (ipc.replies == 2 ? 7 : 8));
			assert(frame->addr == htobe16(ipc.replies == 2 ? 8 : UINT16_MAX));
			assert(frame->block_count == htobe16(1) && frame->data[0] == 0x51);
		} else {
			struct shiba_storage_reply data = {};

			memcpy(&data, ipc.tx + sizeof(struct tipc_msg_hdr), ipc.queued);
			assert(!data.result && data.op_id == htole32(7 + ipc.replies) && data.size == htole32(1048));
			for (unsigned i = 0; i < 2; i++) {
				const struct rpmb_frame *frame = &data.payload.frames[i];

				assert(frame->req_resp == htobe16(RPMB_READ_DATA << 8));
				assert(frame->nonce[0] == 5 + ipc.replies && !memchr_inv(frame->nonce + 1, 0, 15));
				unsigned address = ipc.fault == F_WALK_SAME ? 8 :
					8 + 2 * ((ipc.replies - 4) % (ipc.fault == F_WALK_DISTINCT ? 8 : 2));
				assert(frame->addr == htobe16(address) && frame->block_count == htobe16(2));
				assert(!memchr_inv(frame->data, 0x51 + i, sizeof(frame->data)));
			}
		}
	}
	ipc.replies++;
	tipc_chan_put_txbuf(chan, mb);
	if (ipc.replies == 1 && ipc.fault == F_COUNTER_SHORT)
		sim.fault = COUNTER_TAIL;
	if ((ipc.replies == 2 && ipc.fault == F_THIRD_SHORT) ||
	    (ipc.replies == 3 && ipc.fault == F_FOURTH_SHORT))
		sim.fault = TAIL;
	if (ipc.replies == 4 && ipc.fault == F_FIFTH_SHORT)
		sim.fault = PAIR_LAST;
	if (ipc.replies == 4 && ipc.fault == F_FIFTH_PARTIAL)
		sim.fault = PAIR_FIRST;
	if ((ipc.replies == 8 && ipc.fault == F_WALK_MIDDLE_SHORT) ||
	    (ipc.replies == 11 && ipc.fault == F_WALK_LAST_PAIR_SHORT))
		sim.fault = PAIR_LAST;
	if (ipc.replies == 1 && ipc.fault == F_COUNTER_LOST) {
		first_ops.handle_event(NULL, TIPC_CHANNEL_DISCONNECTED);
		return 0;
	}
	if (ipc.replies == 2 && (ipc.fault == F_THIRD_TIMEOUT || ipc.fault == F_THIRD_LATE))
		return 0;
	if (ipc.replies == 3 && (ipc.fault == F_FOURTH_TIMEOUT || ipc.fault == F_FOURTH_LATE))
		return 0;
	if (ipc.replies == 4 && (ipc.fault == F_FIFTH_TIMEOUT || ipc.fault == F_FIFTH_LATE))
		return 0;
	if (ipc.replies == 5 && (ipc.fault == F_SIXTH_TIMEOUT || ipc.fault == F_SIXTH_LATE))
		return 0;
	if (ipc.replies == 12 && (ipc.fault == F_WALK_END_TIMEOUT || ipc.fault == F_WALK_END_LATE))
		return 0;
	if ((ipc.absent && ipc.fault == F_MISSING_DROP) ||
	    (ipc.absent == 2 && ipc.fault == F_FALLBACK_DROP)) {
		first_ops.handle_event(NULL, TIPC_CHANNEL_DISCONNECTED);
		return 0;
	}
	if ((ipc.absent && (ipc.fault == F_MISSING_TIMEOUT || ipc.fault == F_MISSING_LATE)) ||
	    (ipc.absent == 2 && (ipc.fault == F_FALLBACK_TIMEOUT || ipc.fault == F_FALLBACK_LATE)))
		return 0;
	if (ipc.ready && ipc.fault == F_READY_DROP) {
		first_ops.handle_event(NULL, TIPC_CHANNEL_DISCONNECTED);
		return 0;
	}
	if (ipc.ready && (ipc.fault == F_READY_IDLE || ipc.fault == F_READY_LATE))
		return 0;
	if (ipc.ready && follow_case(ipc.fault) &&
	    ((!ipc.follow && ipc.fault != F_FOLLOW_PRECLAIM) ||
	     (ipc.follow == follow_limit && ipc.fault == F_FOLLOW_IDLE)))
		return 0;
	if ((ipc.follow == 1 && ipc.fault == F_FOLLOW_SECOND_SHORT) ||
	    (ipc.follow == 7 && ipc.fault == F_FOLLOW_EIGHTH_SHORT))
		sim.fault = PAIR_LAST;
	if (ipc.fault != F_NO_NEXT && ipc.fault != F_LATE_NEXT)
		deliver(true);
	if ((ipc.follow == 1 && ipc.fault == F_FOLLOW_SECOND_DUP) || ipc.fault == F_COUNTER_DUP || (ipc.replies == 2 && ipc.fault == F_THIRD_DUP) ||
	    (ipc.replies == 3 && ipc.fault == F_FOURTH_DUP) ||
	    (ipc.replies == 4 && ipc.fault == F_FIFTH_DUP) ||
	    (ipc.replies == 8 && ipc.fault == F_WALK_MIDDLE_DUP) ||
	    (!ipc.absent && ipc.replies == missing_at(ipc.fault) && ipc.fault == F_MISSING_DUP) ||
	    (ipc.absent == 1 && ipc.fault == F_FALLBACK_DUP) ||
	    (ipc.absent == 2 && !ipc.ready && ipc.fault == F_READY_DUP))
		deliver(true);
	return 0;
}

static void tipc_chan_shutdown(struct tipc_chan *chan)
{
	assert(chan == &ipc.chan && !ipc.shutdown++);
	first_ops.handle_event(NULL, TIPC_CHANNEL_SHUTDOWN);
}

static void tipc_chan_destroy(struct tipc_chan *chan)
{
	assert(chan == &ipc.chan && !ipc.destroyed++);
	deliver(false);
}

static size_t first_exchange(const void *input, size_t size, struct shiba_storage_reply *out,
			     enum first_fault fault)
{
	enum shiba_storage_kind next = SHIBA_INVALID_MSG;
	unsigned int before = sim.sends;
	struct device *dev = sim.host.hba.dev;

	assert(size == sizeof(first.request));
	first = (typeof(first)){};
	first_event = 0;
	ipc = (typeof(ipc)){ .input = input, .fault = fault, .counter_next = reply_limit >= 2 };
	int ret = shiba_storage_first_read(dev, session, &next);

	assert(first.phase == FIRST_DONE && !first_lock && !first.chan);
	assert(!memchr_inv(first.request, 0, sizeof(first.request)));
	assert(ipc.destroyed && ipc.shutdown == (fault != F_CONNECT));
	assert(ipc.allocated == ipc.returned && !memchr_inv(ipc.tx, 0, sizeof(ipc.tx)));
	assert(shiba_storage_first_read(dev, session, &next) == -EALREADY);
	assert(sim.sends == before + (fault == F_OK ? reply_limit : fault >= F_UNDERFLOW));
	assert(!!ipc.queued == (fault == F_OK || fault >= F_NO_NEXT));
	if (fault == F_OK)
		assert(!ret && next == SHIBA_LAST);
	else
		assert(ret < 0 && next == SHIBA_INVALID_MSG);
	*out = ipc.packet;
	return ipc.queued;
}

static void disconnect_during_read(void *data, size_t count)
{
	assert(!first_lock && data && count == 1 && first.phase == FIRST_PENDING);
	first_ops.handle_event(NULL, TIPC_CHANNEL_DISCONNECTED);
}

static void check_first_trigger(const void *msg)
{
	static const struct {
		enum first_fault fault;
		const char *result;
		unsigned int reads;
		unsigned int replies;
	} trials[] = {
#ifdef CONFIG_SHIBA_STORAGE_COUNTER_TEST
#ifdef CONFIG_SHIBA_STORAGE_THIRD_TEST
#ifdef CONFIG_SHIBA_STORAGE_LAST_TEST
#ifdef CONFIG_SHIBA_STORAGE_PAIR_TEST
#ifdef CONFIG_SHIBA_STORAGE_WALK_TEST
		{ F_OK, "read-last\n", 12, 12 },
		{ F_FIFTH_TIMEOUT, "pair-timeout\n", 4, 4 },
		{ F_FIFTH_LATE, "pair-timeout\n", 4, 4 },
		{ F_FIFTH_BAD, "pair-channel-error\n", 4, 4 },
		{ F_FIFTH_WRITE, "other-frame\n", 4, 4 },
		{ F_FIFTH_SINGLE, "read-single\n", 4, 4 },
		{ F_FIFTH_COUNTER, "counter\n", 4, 4 },
		{ F_FIFTH_LAST, "read-last\n", 4, 4 },
		{ F_FIFTH_PEER, "pair-channel-error\n", 4, 4 },
		{ F_FIFTH_DUP, "pair-channel-error\n", 4, 4 },
		{ F_FIFTH_TX_SMALL, "pair-channel-error\n", 4, 4 },
		{ F_FIFTH_SHORT, "pair-error\n", 5, 4 },
		{ F_FIFTH_PARTIAL, "pair-error\n", 5, 4 },
		{ F_FIFTH_TX_FAIL, "pair-error\n", 5, 4 },
		{ F_SIXTH_TIMEOUT, "pair-timeout\n", 5, 5 },
		{ F_SIXTH_LATE, "pair-timeout\n", 5, 5 },
		{ F_SIXTH_BAD, "pair-channel-error\n", 5, 5 },
		{ F_SIXTH_WRITE, "other-frame\n", 5, 5 },
		{ F_SIXTH_PAIR, "read-last\n", 12, 12 },
		{ F_SIXTH_FILE, "file-open\n", 5, 5 },
		{ F_WALK_SAME, "read-last\n", 12, 12 },
		{ F_WALK_DISTINCT, "read-last\n", 12, 12 },
		{ F_WALK_EARLY_FILE, "file-open\n", 4, 4 },
		{ F_WALK_MIDDLE_FILE, "file-open\n", 8, 8 },
		{ F_WALK_END_FILE, "file-open\n", 12, 12 },
		{ F_WALK_END_TIMEOUT, "reply-timeout\n", 12, 12 },
		{ F_WALK_END_LATE, "reply-timeout\n", 12, 12 },
		{ F_WALK_MIDDLE_DUP, "pair-channel-error\n", 8, 8 },
		{ F_WALK_MIDDLE_SHORT, "pair-error\n", 9, 8 },
		{ F_WALK_MIDDLE_PEER, "pair-channel-error\n", 8, 8 },
		{ F_WALK_MIDDLE_WRITE, "other-frame\n", 8, 8 },
		{ F_WALK_LAST_PAIR_SHORT, "pair-error\n", 12, 11 },
#ifdef CONFIG_SHIBA_STORAGE_OPEN_TEST
		{ F_OPEN_PERSIST, "file-open\n", 8, 8 },
		{ F_OPEN_ALT, "file-open\n", 8, 8 },
		{ F_OPEN_OTHER, "file-open\n", 8, 8 },
		{ F_OPEN_DATA_END, "file-open\n", 12, 12 },
		{ F_OPEN_NSP_EARLY, "file-open\n", 4, 4 },
#ifdef CONFIG_SHIBA_STORAGE_MISSING_TEST
		{ F_MISSING_OK, "read-pair\n", 8, 9 },
		{ F_MISSING_EARLY, "read-pair\n", 4, 5 },
		{ F_MISSING_CAP, "read-pair\n", 12, 13 },
		{ F_MISSING_REPEAT, "file-open\n", 8, 9 },
#ifdef CONFIG_SHIBA_STORAGE_FALLBACK_TEST
		{ F_MISSING_ALT, "file-open\n", 8, 10 },
#else
		{ F_MISSING_ALT, "file-open\n", 8, 9 },
#endif
		{ F_MISSING_WRITE, "other-frame\n", 8, 9 },
		{ F_MISSING_TIMEOUT, "missing-timeout\n", 8, 9 },
		{ F_MISSING_LATE, "missing-timeout\n", 8, 9 },
		{ F_MISSING_BAD, "missing-channel-error\n", 8, 9 },
		{ F_MISSING_SHORT_TX, "missing-channel-error\n", 8, 8 },
		{ F_MISSING_ALLOC, "missing-channel-error\n", 8, 8 },
		{ F_MISSING_TX_FAIL, "missing-error\n", 8, 8 },
		{ F_MISSING_DUP, "missing-channel-error\n", 8, 8 },
		{ F_MISSING_PEER, "pair-channel-error\n", 8, 8 },
		{ F_MISSING_DROP, "missing-channel-error\n", 8, 9 },
#ifdef CONFIG_SHIBA_STORAGE_FALLBACK_TEST
		{ F_FALLBACK_OK, "read-pair\n", 8, 10 },
		{ F_FALLBACK_EARLY, "read-pair\n", 4, 6 },
		{ F_FALLBACK_CAP, "read-pair\n", 12, 14 },
		{ F_FALLBACK_PRIMARY, "file-open\n", 8, 9 },
		{ F_FALLBACK_FLAGS, "file-open\n", 8, 9 },
		{ F_FALLBACK_WRITE, "other-frame\n", 8, 10 },
		{ F_FALLBACK_BAD, "missing-channel-error\n", 8, 10 },
		{ F_FALLBACK_PEER, "missing-channel-error\n", 8, 9 },
		{ F_FALLBACK_TIMEOUT, "missing-timeout\n", 8, 10 },
		{ F_FALLBACK_LATE, "missing-timeout\n", 8, 10 },
		{ F_FALLBACK_DROP, "missing-channel-error\n", 8, 10 },
		{ F_FALLBACK_DUP, "missing-channel-error\n", 8, 9 },
		{ F_FALLBACK_ALLOC, "missing-channel-error\n", 8, 9 },
		{ F_FALLBACK_SHORT_TX, "missing-channel-error\n", 8, 9 },
		{ F_FALLBACK_TX_FAIL, "missing-error\n", 8, 9 },
#ifdef CONFIG_SHIBA_STORAGE_READY_TEST
		{ F_COMMAND_READY, "other\n", 8, 11 },
#else
		{ F_COMMAND_READY, "other\n", 8, 10 },
#endif
		{ F_COMMAND_TRANSACTION, "other\n", 8, 10 },
		{ F_COMMAND_WRITE, "other\n", 8, 10 },
		{ F_COMMAND_UNKNOWN, "other\n", 8, 10 },
		{ F_COMMAND_FLAGS, "other\n", 8, 10 },
		{ F_COMMAND_BAD_SIZE, "missing-channel-error\n", 8, 10 },
		{ F_COMMAND_RESPONSE, "missing-channel-error\n", 8, 10 },
		{ F_COMMAND_SHORT, "missing-channel-error\n", 8, 10 },
#ifdef CONFIG_SHIBA_STORAGE_READY_TEST
		{ F_READY_IDLE, "ready-timeout\n", 8, 11 },
		{ F_READY_READ, "read-pair\n", 8, 11 },
		{ F_READY_WRITE, "other-frame\n", 8, 11 },
		{ F_READY_EARLY, "other\n", 8, 9 },
		{ F_READY_CAP, "read-pair\n", 12, 15 },
		{ F_READY_ALLOC, "ready-channel-error\n", 8, 10 },
		{ F_READY_SHORT_TX, "ready-channel-error\n", 8, 10 },
		{ F_READY_TX_FAIL, "ready-error\n", 8, 10 },
		{ F_READY_DUP, "ready-channel-error\n", 8, 10 },
		{ F_READY_PEER, "missing-channel-error\n", 8, 10 },
		{ F_READY_DROP, "ready-channel-error\n", 8, 11 },
#ifdef CONFIG_SHIBA_STORAGE_FOLLOW_TEST
		{ F_READY_LATE, "follow-timeout\n", 8, 11 },
		{ F_FOLLOW_OK, "read-pair\n", 16, 19 },
		{ F_FOLLOW_IDLE, "follow-timeout\n", 16, 19 },
		{ F_FOLLOW_WRITE, "other-frame\n", 9, 12 },
		{ F_FOLLOW_COMMAND, "other\n", 9, 12 },
		{ F_FOLLOW_CAP, "read-pair\n", 20, 23 },
		{ F_FOLLOW_PRECLAIM, "read-pair\n", 8, 11 },
		{ F_FOLLOW_PEER, "ready-channel-error\n", 8, 11 },
		{ F_FOLLOW_FLAGS, "flagged\n", 8, 11 },
		{ F_FOLLOW_SINGLE, "read-single\n", 8, 11 },
		{ F_FOLLOW_WRITE_FIRST, "other-frame\n", 8, 11 },
		{ F_FOLLOW_ALLOC, "follow-channel-error\n", 8, 11 },
		{ F_FOLLOW_SHORT_TX, "follow-channel-error\n", 8, 11 },
		{ F_FOLLOW_TX_FAIL, "follow-error\n", 9, 11 },
		{ F_FOLLOW_IO_SHORT, "follow-error\n", 9, 11 },
		{ F_FOLLOW_DUP, "follow-channel-error\n", 8, 11 },
		{ F_FOLLOW_DROP, "follow-channel-error\n", 8, 11 },
		{ F_FOLLOW_SAME, "read-pair\n", 16, 19 },
		{ F_FOLLOW_SECOND_PEER, "follow-channel-error\n", 9, 12 },
		{ F_FOLLOW_SECOND_SHORT, "follow-error\n", 10, 12 },
		{ F_FOLLOW_SECOND_DUP, "follow-channel-error\n", 9, 12 },
		{ F_FOLLOW_CYCLE, "read-pair\n", 16, 19 },
		{ F_FOLLOW_EIGHTH_SHORT, "follow-error\n", 16, 18 },
		{ F_FOLLOW_EIGHTH_PEER, "follow-channel-error\n", 15, 18 },
		{ F_FOLLOW_MIDDLE_COMMAND, "other\n", 12, 15 },
#else
		{ F_READY_LATE, "ready-timeout\n", 8, 11 },
#endif
#endif
#endif
#endif
#endif
#else
		{ F_OK, "read-last\n", 5, 5 },
		{ F_FIFTH_TIMEOUT, "pair-timeout\n", 4, 4 },
		{ F_FIFTH_LATE, "pair-timeout\n", 4, 4 },
		{ F_FIFTH_BAD, "pair-channel-error\n", 4, 4 },
		{ F_FIFTH_WRITE, "pair-refused\n", 4, 4 },
		{ F_FIFTH_SINGLE, "pair-refused\n", 4, 4 },
		{ F_FIFTH_COUNTER, "pair-refused\n", 4, 4 },
		{ F_FIFTH_LAST, "pair-refused\n", 4, 4 },
		{ F_FIFTH_PEER, "pair-channel-error\n", 4, 4 },
		{ F_FIFTH_DUP, "pair-channel-error\n", 4, 4 },
		{ F_FIFTH_TX_SMALL, "pair-channel-error\n", 4, 4 },
		{ F_FIFTH_SHORT, "pair-error\n", 5, 4 },
		{ F_FIFTH_PARTIAL, "pair-error\n", 5, 4 },
		{ F_FIFTH_TX_FAIL, "pair-error\n", 5, 4 },
		{ F_SIXTH_TIMEOUT, "reply-timeout\n", 5, 5 },
		{ F_SIXTH_LATE, "reply-timeout\n", 5, 5 },
		{ F_SIXTH_BAD, "followup-error\n", 5, 5 },
		{ F_SIXTH_WRITE, "other-frame\n", 5, 5 },
		{ F_SIXTH_PAIR, "read-pair\n", 5, 5 },
		{ F_SIXTH_FILE, "file-open\n", 5, 5 },
#endif
#else
		{ F_OK, "read-last\n", 4, 4 },
		{ F_FIFTH_TIMEOUT, "reply-timeout\n", 4, 4 },
		{ F_FIFTH_LATE, "reply-timeout\n", 4, 4 },
		{ F_FIFTH_BAD, "followup-error\n", 4, 4 },
		{ F_FIFTH_WRITE, "other-frame\n", 4, 4 },
		{ F_FIFTH_SINGLE, "read-single\n", 4, 4 },
		{ F_FIFTH_COUNTER, "counter\n", 4, 4 },
		{ F_FIFTH_PAIR, "read-pair\n", 4, 4 },
#endif
		{ F_FOURTH_TIMEOUT, "last-timeout\n", 3, 3 },
		{ F_FOURTH_LATE, "last-timeout\n", 3, 3 },
		{ F_FOURTH_BAD, "last-channel-error\n", 3, 3 },
		{ F_FOURTH_WRITE, "last-refused\n", 3, 3 },
		{ F_FOURTH_SINGLE, "last-refused\n", 3, 3 },
		{ F_FOURTH_COUNTER, "last-refused\n", 3, 3 },
		{ F_FOURTH_PEER, "last-channel-error\n", 3, 3 },
		{ F_FOURTH_DUP, "last-channel-error\n", 3, 3 },
		{ F_FOURTH_SHORT, "last-error\n", 4, 3 },
		{ F_FOURTH_TX_FAIL, "last-error\n", 4, 3 },
#else
		{ F_OK, "read-last\n", 3, 3 },
		{ F_FOURTH_TIMEOUT, "reply-timeout\n", 3, 3 },
		{ F_FOURTH_LATE, "reply-timeout\n", 3, 3 },
		{ F_FOURTH_BAD, "followup-error\n", 3, 3 },
		{ F_FOURTH_WRITE, "other-frame\n", 3, 3 },
		{ F_FOURTH_SINGLE, "read-single\n", 3, 3 },
#endif
		{ F_THIRD_TIMEOUT, "third-timeout\n", 2, 2 },
		{ F_THIRD_LATE, "third-timeout\n", 2, 2 },
		{ F_THIRD_BAD, "third-channel-error\n", 2, 2 },
		{ F_THIRD_COUNTER, "third-refused\n", 2, 2 },
		{ F_THIRD_WRITE, "third-refused\n", 2, 2 },
		{ F_THIRD_LAST, "third-refused\n", 2, 2 },
		{ F_THIRD_PEER, "third-channel-error\n", 2, 2 },
		{ F_THIRD_DUP, "third-channel-error\n", 2, 2 },
		{ F_THIRD_SHORT, "third-error\n", 3, 2 },
		{ F_THIRD_TX_FAIL, "third-error\n", 3, 2 },
#else
		{ F_OK, "read-last\n", 2, 2 },
		{ F_THIRD_TIMEOUT, "reply-timeout\n", 2, 2 },
		{ F_THIRD_LATE, "reply-timeout\n", 2, 2 },
		{ F_THIRD_BAD, "followup-error\n", 2, 2 },
		{ F_THIRD_COUNTER, "counter\n", 2, 2 },
		{ F_THIRD_WRITE, "other-frame\n", 2, 2 },
		{ F_THIRD_SINGLE, "read-single\n", 2, 2 },
#endif
		{ F_NO_NEXT, "counter-timeout\n", 1, 1 },
		{ F_BAD_NEXT, "counter-channel-error\n", 1, 1 },
		{ F_COUNTER_WRITE, "counter-refused\n", 1, 1 },
		{ F_COUNTER_RANGE, "counter-refused\n", 1, 1 },
		{ F_COUNTER_READ, "counter-refused\n", 1, 1 },
		{ F_COUNTER_DUP, "counter-channel-error\n", 1, 1 },
		{ F_COUNTER_SHORT, "counter-error\n", 2, 1 },
		{ F_COUNTER_TX_FAIL, "counter-error\n", 2, 1 },
		{ F_COUNTER_LOST, "counter-channel-error\n", 1, 1 },
		{ F_COUNTER_PEER, "counter-channel-error\n", 1, 1 },
#else
		{ F_OK, "counter\n", 1, 1 },
		{ F_NO_NEXT, "reply-timeout\n", 1, 1 },
		{ F_BAD_NEXT, "followup-error\n", 1, 1 },
#endif
		{ F_UNDERFLOW, "read-error\n", 1, 0 },
		{ F_SILENT, "request-timeout\n", 0, 0 },
		{ F_WRITE, "refused\n", 0, 0 },
		{ F_CONNECT, "channel-error\n", 0, 0 },
		{ F_OK, "invalid-setup\n", 0, 0 },
		{ F_OK, "open-error\n", 0, 0 },
		{ F_OK, "resume-error\n", 0, 0 },
	};
	char buf[256];

	assert(!strcmp(trial_attribute, "shiba_storage_first"));
	for (size_t i = 0; i < sizeof(trials) / sizeof(trials[0]); i++) {
		const char *result = trials[i].result;
		unsigned ready = 0, follow = 0;
#ifdef CONFIG_SHIBA_STORAGE_READY_TEST
		switch (trials[i].fault) {
		case F_COMMAND_READY: case F_READY_IDLE: case F_READY_READ: case F_READY_WRITE:
		case F_READY_CAP: case F_READY_DROP: case F_READY_LATE: ready = 1; break;
		default: break;
		}
#ifdef CONFIG_SHIBA_STORAGE_FOLLOW_TEST
		if (follow_case(trials[i].fault))
			ready = 1;
		switch (trials[i].fault) {
		case F_FOLLOW_OK: case F_FOLLOW_IDLE: case F_FOLLOW_CAP:
		case F_FOLLOW_SAME: case F_FOLLOW_CYCLE: follow = 8; break;
		case F_FOLLOW_EIGHTH_SHORT: case F_FOLLOW_EIGHTH_PEER: follow = 7; break;
		case F_FOLLOW_MIDDLE_COMMAND: follow = 4; break;
		case F_FOLLOW_WRITE: case F_FOLLOW_COMMAND: case F_FOLLOW_SECOND_PEER:
		case F_FOLLOW_SECOND_SHORT: case F_FOLLOW_SECOND_DUP: follow = 1; break;
		default: break;
		}
#endif
#endif
#ifdef CONFIG_SHIBA_STORAGE_FOLLOW_TEST
		unsigned seen = follow;
		switch (trials[i].fault) {
		case F_READY_LATE: case F_FOLLOW_ALLOC: case F_FOLLOW_SHORT_TX:
		case F_FOLLOW_TX_FAIL: case F_FOLLOW_IO_SHORT: case F_FOLLOW_DUP:
		case F_FOLLOW_DROP: seen = 1; break;
		case F_FOLLOW_SECOND_SHORT: case F_FOLLOW_SECOND_DUP: seen = 2; break;
		case F_FOLLOW_EIGHTH_SHORT: seen = 8; break;
		default: break;
		}
		unsigned unique = trials[i].fault == F_FOLLOW_SAME ? 1 :
		    trials[i].fault == F_FOLLOW_CYCLE ? 3 : seen;
#endif
		unsigned missing = trials[i].replies > trials[i].reads ? trials[i].replies - trials[i].reads - ready : 0;
		if (follow_case(trials[i].fault))
			missing = 2;
#ifdef CONFIG_SHIBA_STORAGE_WALK_TEST
		char summary[256];

		if (strcmp(result, "open-error\n") && strcmp(result, "resume-error\n")) {
			unsigned read_replies = trials[i].replies - missing - ready - follow;
			unsigned pairs = read_replies > 4 ? read_replies - 4 : 0;
			unsigned distinct = trials[i].fault == F_WALK_DISTINCT ? pairs :
				trials[i].fault == F_WALK_SAME ? (pairs != 0) : (pairs > 1 ? 2 : pairs);

			snprintf(summary, sizeof(summary), "%.*s replies=%u pairs=%u distinct=%u repeats=%u\n",
				 (int)strlen(result) - 1, result, trials[i].replies, pairs, distinct, pairs - distinct);
#ifdef CONFIG_SHIBA_STORAGE_OPEN_TEST
			const char *file = !strcmp(result, "file-open\n") ? "invalid" : "none";
			const char *mode = file;
			unsigned message = 0;

			switch (trials[i].fault) {
			case F_OPEN_PERSIST: file = "persist"; mode = "create"; break;
			case F_OPEN_ALT: file = "alternate"; mode = "create-exclusive"; message = 6; break;
			case F_OPEN_OTHER: file = mode = "other"; message = 128; break;
			case F_OPEN_DATA_END: file = "data"; mode = "existing"; message = 1; break;
			case F_OPEN_NSP_EARLY: file = "nsp"; mode = "truncate"; message = 64; break;
			default: break;
			}
			if (missing_case(trials[i].fault)) {
				file = mode = "none";
				if (trials[i].fault == F_MISSING_REPEAT ||
				    trials[i].fault == F_MISSING_SHORT_TX || trials[i].fault == F_MISSING_ALLOC ||
				    trials[i].fault == F_MISSING_DUP) {
					file = "data";
					mode = "create";
				} else if (trials[i].fault == F_FALLBACK_PRIMARY) {
					file = "data"; mode = "create";
				} else if (trials[i].fault == F_FALLBACK_FLAGS) {
					file = "alternate"; mode = "create-exclusive";
				} else if (trials[i].fault == F_FALLBACK_DUP ||
				           trials[i].fault == F_FALLBACK_ALLOC ||
				           trials[i].fault == F_FALLBACK_SHORT_TX ||
				           trials[i].fault == F_MISSING_ALT) {
					file = "alternate";
					mode = "create";
				}
			}
			size_t used = strlen(summary) - 1;
			snprintf(summary + used, sizeof(summary) - used,
				 " file=%s open=%s msgflags=%u\n", file, mode, message);
#endif
#ifdef CONFIG_SHIBA_STORAGE_MISSING_TEST
			size_t suffix = strlen(summary) - 1;
			snprintf(summary + suffix, sizeof(summary) - suffix, " missing=%u\n", missing);
#endif
#ifdef CONFIG_SHIBA_STORAGE_FALLBACK_TEST
			const char *command = "none";
			unsigned bytes = 0, flags = 0;

			switch (trials[i].fault) {
			case F_COMMAND_READY: case F_READY_EARLY: case F_READY_ALLOC:
			case F_READY_SHORT_TX: case F_READY_DUP:
				command = "ready-for-clients"; bytes = 24; break;
			case F_COMMAND_TRANSACTION: command = "end-transaction"; bytes = 24; break;
			case F_COMMAND_WRITE: command = "file-write"; bytes = 41; break;
			case F_FOLLOW_COMMAND: case F_FOLLOW_MIDDLE_COMMAND: command = "file-read"; bytes = 41; break;
			case F_COMMAND_UNKNOWN: command = "other"; bytes = 24; break;
			case F_COMMAND_FLAGS: command = "ready-for-clients"; bytes = 24; flags = 128; break;
			default: break;
			}
			size_t command_pos = strlen(summary) - 1;
			snprintf(summary + command_pos, sizeof(summary) - command_pos,
				 " command=%s bytes=%u flags=%u\n", command, bytes, flags);
#endif
#ifdef CONFIG_SHIBA_STORAGE_READY_TEST
			size_t ready_pos = strlen(summary) - 1;
			snprintf(summary + ready_pos, sizeof(summary) - ready_pos, " ready=%u\n", ready);
#endif
#ifdef CONFIG_SHIBA_STORAGE_GENERATE_TEST
			size_t generation_pos = strlen(summary) - 1;
			unsigned claimed = trials[i].fault == F_READY_IDLE || trials[i].fault == F_READY_LATE ||
				(follow_case(trials[i].fault) && trials[i].fault != F_FOLLOW_PRECLAIM);
			snprintf(summary + generation_pos, sizeof(summary) - generation_pos,
				 " keymint=%u\n", claimed);
#endif
#ifdef CONFIG_SHIBA_STORAGE_FOLLOW_TEST
			size_t follow_pos = strlen(summary) - 1;
			snprintf(summary + follow_pos, sizeof(summary) - follow_pos, " follow=%u follow_seen=%u follow_distinct=%u follow_repeats=%u\n",
				 follow, seen, unique, seen - unique);
#endif
			result = summary;
		}
#endif
		bool cannot_open = !strcmp(result, "open-error\n");
		struct ufs_hba *hba = setup(trials[i].fault == F_UNDERFLOW ? UNDERFLOW : CLEAN);
		struct device *dev = hba->dev;

		first = (typeof(first)){};
		first_event = 0;
		trial_result = NULL;
		ipc = (typeof(ipc)){ .input = msg, .fault = trials[i].fault, .counter_next = true };
		resume_fail = !strcmp(result, "resume-error\n");
		hba->mcq_enabled = cannot_open;
		hba->dev_info.rpmb_region_size[0] = !strcmp(trials[i].result, "invalid-setup\n") ? 64 : 128;
		admin = false;
		assert(shiba_storage_first_show(dev, NULL, buf) == -EACCES);
		assert(shiba_storage_first_store(dev, NULL, trigger, strlen(trigger)) == -EACCES);
#ifdef CONFIG_SHIBA_STORAGE_READY_TEST
		assert(shiba_storage_ready_show(dev, NULL, buf) == -EACCES);
#endif
		admin = true;
#ifdef CONFIG_SHIBA_STORAGE_READY_TEST
		assert(shiba_storage_ready_show(dev, NULL, buf) == 5 && !strcmp(buf, "idle\n"));
#endif
		assert(shiba_storage_first_store(dev, NULL, trigger, strlen(trigger)) == -ENODEV);
		hba->ufs_device_wlun = &sim.sdev;
		assert(shiba_storage_first_store(dev, NULL, wrong_trigger, strlen(wrong_trigger)) == -EINVAL);
		assert(shiba_storage_first_store(dev, NULL, trigger, strlen(trigger) - 1) == -EINVAL);
		assert(shiba_storage_first_store(dev, NULL, "read", 4) == -EINVAL);
		assert(shiba_storage_first_store(dev, NULL, "read0", 5) == -EINVAL);
		assert(shiba_storage_first_show(dev, NULL, buf) == 5 && !strcmp(buf, "idle\n"));
		assert(!sim.sends && !pm_refs && !trial_lock);
		assert(shiba_storage_first_store(dev, NULL, trigger, strlen(trigger)) == (ssize_t)strlen(trigger));
		assert(shiba_storage_first_store(dev, NULL, trigger, strlen(trigger)) == -EALREADY);
		ssize_t shown = shiba_storage_first_show(dev, NULL, buf);
		if (shown != (ssize_t)strlen(result) || strcmp(buf, result))
			fprintf(stderr, "fault=%d expected=%sactual=%s", trials[i].fault, result, buf);
		assert(shown == (ssize_t)strlen(result));
		assert(!strcmp(buf, result) && !pm_refs && !sim.refs && !trial_lock);
		assert(sim.sends == trials[i].reads && sim.receives == sim.sends);
		assert(ipc.replies == trials[i].replies && first.queued == ipc.replies - missing - ready - follow);
#ifdef CONFIG_SHIBA_STORAGE_FOLLOW_TEST
		assert(first.follow_sent == follow && ipc.follow == follow);
		assert(!memchr_inv((u8 *)first.follow_addresses, 0, sizeof(first.follow_addresses)));
		assert(first.follow_seen == seen && first.follow_distinct == unique &&
		       first.follow_repeats == seen - unique);
#endif
#ifdef CONFIG_SHIBA_STORAGE_MISSING_TEST
		assert(first.missing_sent == (missing != 0) && ipc.absent == missing);
#ifdef CONFIG_SHIBA_STORAGE_FALLBACK_TEST
		assert(first.fallback_sent == (missing == 2));
#ifdef CONFIG_SHIBA_STORAGE_READY_TEST
		assert(first.ready_sent == ready && ipc.ready == ready);
#endif
#endif
#endif
		assert(ipc.returned == ipc.allocated && !memchr_inv(ipc.tx, 0, sizeof(ipc.tx)));
		assert(!memchr_inv(first.request, 0, sizeof(first.request)));
#ifdef CONFIG_SHIBA_STORAGE_READY_TEST
		assert(shiba_storage_ready_show(dev, NULL, buf) > 0);
		assert(!strcmp(buf, first.phase == FIRST_IDLE ? "idle\n" : "closed\n"));
#endif
#ifdef CONFIG_SHIBA_STORAGE_WALK_TEST
		assert(!memchr_inv((const u8 *)first.addresses, 0, sizeof(first.addresses)));
#endif
		if (ipc.replies)
			assert(ipc.queued == (ipc.follow ? 1048u : ipc.absent ? 24u : ipc.replies >= 5 ? 1048u : 536u) && ipc.shutdown == 1 && ipc.destroyed == 1);
		if (cannot_open || resume_fail) {
			/* The trigger was consumed before a UFS claim existed. */
			assert(!hba->shiba_rpmb.owner && !hba->shiba_rpmb.closed);
			assert(sim.allocated == sim.freed && first.phase == FIRST_IDLE);
			assert(!pthread_mutex_destroy(&hba->shiba_rpmb.lock));
		} else {
			teardown(hba);
		}
	}
	printf("Trusty trigger passed privilege, syntax, repeat and %zu outcomes (limit %u)\n",
	       ARRAY_SIZE(trials), reply_limit);
}

static void check_first_channel(void)
{
#ifdef CONFIG_SHIBA_STORAGE_GENERATE_TEST
	u8 altered[sizeof(shiba_generate_request)];
	/* Every non-ready phase, wrong packet and repeat must leave this closed. */
	for (int phase = FIRST_IDLE; phase <= FIRST_DONE; phase++) {
		first = (typeof(first)){ .phase = phase };
		assert(!shiba_storage_generate_claim(shiba_generate_request, sizeof(shiba_generate_request) - 1));
		first.ready_sent = true;
		assert(shiba_storage_generate_claim(shiba_generate_request, sizeof(shiba_generate_request) - 1) ==
		       (phase == FIRST_FOLLOWUP));
		assert(!shiba_storage_generate_claim(shiba_generate_request, sizeof(shiba_generate_request) - 1));
	}
	first = (typeof(first)){ .phase = FIRST_FOLLOWUP, .ready_sent = true };
	memcpy(altered, shiba_generate_request, sizeof(altered));
	for (size_t n = 0; n < sizeof(altered) - 1; n++) {
		assert(!shiba_storage_generate_claim(altered, n));
		altered[n] ^= 1;
		assert(!shiba_storage_generate_claim(altered, sizeof(altered) - 1));
		altered[n] ^= 1;
	}
	assert(!shiba_storage_generate_claim(altered, sizeof(altered)));
	assert(!first.generate_claimed);
	assert(shiba_storage_generate_claim(altered, sizeof(altered) - 1));
	assert(!shiba_storage_generate_claim(altered, sizeof(altered) - 1));
	first = (typeof(first)){};
#endif
	u8 msg[552] = { [0] = 16, [4] = 7, [12] = 40, [13] = 2, [29] = 2, [33] = 2,
			[524] = 5, [545] = 4, [547] = 1, [551] = RPMB_READ_DATA };
	struct shiba_storage_reply packet;
	enum shiba_storage_kind next = SHIBA_INVALID_MSG;

	open_session(32768);
	assert(shiba_storage_first_read(sim.host.hba.dev, session, &next) == -EINVAL);
	assert(!sim.allocated && first.phase == FIRST_IDLE);
	shiba_ufs_rpmb_close(session);
	session = NULL;
	teardown(&sim.host.hba);

	for (enum first_fault f = F_OK; f < F_TOTAL; f++) {
		open_session(65536);
		sim.fault = f == F_UNDERFLOW ? UNDERFLOW : CLEAN;
		if (f == F_DISCONNECT_READ)
			sim.seal = disconnect_during_read;
		if (first_exchange(msg, sizeof(msg), &packet, f)) {
			assert(packet.op_id == htole32(7) && packet.size == htole32(536));
			assert(!packet.result && packet.payload.frames[0].nonce[0] == 5);
		}
		assert(sim.checks == (sim.sends ? 2u : 0u));
		assert(sim.receives == sim.sends && sim.bounced == 2 * sim.sends);
		shiba_ufs_rpmb_close(session);
		session = NULL;
		teardown(&sim.host.hba);
	}
	printf("Trusty first read passed %d channel and UFS scenarios\n", F_TOTAL);
	check_first_trigger(msg);
}
