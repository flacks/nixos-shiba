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
#include "shiba-storage-first.h"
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
#define sysfs_emit(buf, ...) snprintf(buf, 64, __VA_ARGS__)
#define ufshcd_rpm_get_sync(hba) (pm_refs++, resume_fail ? -EIO : 0)
#define ufshcd_rpm_put_sync(hba) do { assert(pm_refs-- == 1); } while (0)
#define DEVICE_ATTR_ADMIN_RW(name) const char trial_attribute[] = #name
#include "shiba-storage-trial.h"
#pragma GCC diagnostic pop
#undef kfree_sensitive

enum first_fault {
	F_OK, F_CONNECT, F_SILENT, F_EARLY, F_WRONG_DST, F_DUPLICATE, F_WRITE,
	F_LAST, F_TX_ALLOC, F_TX_SHORT, F_DETACH, F_LATE_REQUEST, F_UNDERFLOW,
	F_DISCONNECT_READ, F_TX_FAIL, F_NO_NEXT, F_BAD_NEXT, F_LATE_NEXT, F_TOTAL,
};

static struct {
	struct tipc_chan chan;
	enum first_fault fault;
	bool counter_next;
	const void *input;
	u8 tx[sizeof(struct tipc_msg_hdr) + sizeof(struct shiba_storage_reply)];
	struct tipc_msg_buf mb;
	struct shiba_storage_reply packet;
	size_t queued;
	unsigned int allocated, returned, shutdown, destroyed;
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
	if (next && ipc.counter_next) {
		/* Synthetic follow-up of the class seen on the single-reply boot. */
		hdr->data[4]++;
		memset(hdr->data + 544, 0, 4);
		hdr->data[551] = RPMB_GET_WRITE_COUNTER;
	} else if (next || ipc.fault == F_LAST) {
		hdr->data[544] = hdr->data[545] = 255;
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
	assert(!first_lock && event == &first_event && timeout == REPLY_TIMEOUT);
	if (*event) {
		--*event;
		return 1;
	}
	/* A callback can run after expiry but before the waiter retakes the lock. */
	if (ipc.fault == F_LATE_REQUEST || ipc.fault == F_LATE_NEXT)
		deliver(ipc.fault == F_LATE_NEXT);
	return 0;
}

static struct tipc_msg_buf *tipc_chan_get_txbuf_timeout(struct tipc_chan *chan, long timeout)
{
	assert(!first_lock && chan == &ipc.chan && timeout == REPLY_TIMEOUT);
	if (ipc.fault == F_TX_ALLOC)
		return ERR_PTR(-ENOMEM);
	if (ipc.fault == F_DETACH)
		first_ops.handle_event(NULL, TIPC_CHANNEL_DISCONNECTED);
	assert(!ipc.allocated++);
	ipc.mb = (struct tipc_msg_buf){ ipc.tx, 0, sizeof(struct tipc_msg_hdr), sizeof(ipc.tx) };
	if (ipc.fault == F_TX_SHORT)
		ipc.mb.buf_sz -= 513;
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
	assert(chan == &ipc.chan && mb == &ipc.mb && !ipc.returned++);
	memset(ipc.tx, 0, sizeof(ipc.tx));
}

static int tipc_chan_queue_msg(struct tipc_chan *chan, struct tipc_msg_buf *mb)
{
	assert(!first_lock && chan == &ipc.chan && mb == &ipc.mb && !ipc.queued);
	if (ipc.fault == F_TX_FAIL)
		return -EIO;
	ipc.queued = mb->wpos - sizeof(struct tipc_msg_hdr);
	assert(ipc.queued == 24 + 512);
	memcpy(&ipc.packet, ipc.tx + sizeof(struct tipc_msg_hdr), ipc.queued);
	tipc_chan_put_txbuf(chan, mb);
	if (ipc.fault != F_NO_NEXT && ipc.fault != F_LATE_NEXT)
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
	ipc = (typeof(ipc)){ .input = input, .fault = fault };
	int ret = shiba_storage_first_read(dev, session, &next);

	assert(first.phase == FIRST_DONE && !first_lock && !first.chan);
	assert(!memchr_inv(first.request, 0, sizeof(first.request)));
	assert(ipc.destroyed && ipc.shutdown == (fault != F_CONNECT));
	assert(ipc.allocated == ipc.returned && !memchr_inv(ipc.tx, 0, sizeof(ipc.tx)));
	assert(shiba_storage_first_read(dev, session, &next) == -EALREADY);
	assert(sim.sends == before + (fault == F_OK || fault >= F_UNDERFLOW));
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
	} trials[] = {
		{ F_OK, "counter\n", 1 },
		{ F_NO_NEXT, "reply-timeout\n", 1 },
		{ F_BAD_NEXT, "followup-error\n", 1 },
		{ F_UNDERFLOW, "read-error\n", 1 },
		{ F_SILENT, "request-timeout\n", 0 },
		{ F_WRITE, "refused\n", 0 },
		{ F_CONNECT, "channel-error\n", 0 },
		{ F_OK, "invalid-setup\n", 0 },
		{ F_OK, "open-error\n", 0 },
		{ F_OK, "resume-error\n", 0 },
	};
	char buf[64];

	assert(!strcmp(trial_attribute, "shiba_storage_first"));
	for (size_t i = 0; i < sizeof(trials) / sizeof(trials[0]); i++) {
		const char *result = trials[i].result;
		bool cannot_open = !strcmp(result, "open-error\n");
		struct ufs_hba *hba = setup(trials[i].fault == F_UNDERFLOW ? UNDERFLOW : CLEAN);
		struct device *dev = hba->dev;

		first = (typeof(first)){};
		first_event = 0;
		trial_result = NULL;
		ipc = (typeof(ipc)){ .input = msg, .fault = trials[i].fault, .counter_next = true };
		resume_fail = !strcmp(result, "resume-error\n");
		hba->mcq_enabled = cannot_open;
		hba->dev_info.rpmb_region_size[0] = !strcmp(result, "invalid-setup\n") ? 64 : 128;
		admin = false;
		assert(shiba_storage_first_show(dev, NULL, buf) == -EACCES);
		assert(shiba_storage_first_store(dev, NULL, "read\n", 5) == -EACCES);
		admin = true;
		assert(shiba_storage_first_store(dev, NULL, "read\n", 5) == -ENODEV);
		hba->ufs_device_wlun = &sim.sdev;
		assert(shiba_storage_first_store(dev, NULL, "read", 4) == -EINVAL);
		assert(shiba_storage_first_store(dev, NULL, "read0", 5) == -EINVAL);
		assert(shiba_storage_first_show(dev, NULL, buf) == 5 && !strcmp(buf, "idle\n"));
		assert(!sim.sends && !pm_refs && !trial_lock);
		assert(shiba_storage_first_store(dev, NULL, "read\n", 5) == 5);
		assert(shiba_storage_first_store(dev, NULL, "read\n", 5) == -EALREADY);
		assert(shiba_storage_first_show(dev, NULL, buf) == (ssize_t)strlen(result));
		assert(!strcmp(buf, result) && !pm_refs && !sim.refs && !trial_lock);
		assert(sim.sends == trials[i].reads && sim.receives == sim.sends);
		if (!strcmp(result, "counter\n"))
			assert(ipc.queued == 536 && ipc.shutdown == 1 && ipc.destroyed == 1);
		if (cannot_open || resume_fail) {
			/* The trigger was consumed before a UFS claim existed. */
			assert(!hba->shiba_rpmb.owner && !hba->shiba_rpmb.closed);
			assert(sim.allocated == sim.freed && first.phase == FIRST_IDLE);
			assert(!pthread_mutex_destroy(&hba->shiba_rpmb.lock));
		} else {
			teardown(hba);
		}
	}
	puts("Trusty single-read trigger passed privilege, syntax, repeat and ten outcome checks");
}

static void check_first_channel(void)
{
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
