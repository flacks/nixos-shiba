// SPDX-License-Identifier: GPL-2.0-only
/* Run the kernel probe with a synchronous in-memory Trusty endpoint. */
#include <assert.h>
#include <endian.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

#include "handheld-storage-kind.h"
#define __packed __attribute__((packed))
#define DEFINE_MUTEX(n) bool n
#define mutex_lock(p) do { assert(!*(p)); *(p) = true; } while (0)
#define mutex_unlock(p) do { assert(*(p)); *(p) = false; } while (0)
#define lockdep_assert_held(p) assert(*(p))
#define DECLARE_COMPLETION(n) int n
#define complete(p) assert(++*(p) == 1)
#define REPLY_TIMEOUT 5000
#define msecs_to_jiffies(x) (x)
#define wait_for_completion_timeout(p, t) assert((t) == 5000 && *(p) <= 1)
#define IS_ERR(p) ((intptr_t)(p) < 0)
#define PTR_ERR(p) ((intptr_t)(p))
#define capable(cap) privileged
#define sysfs_emit(dst, ...) snprintf(dst, 64, __VA_ARGS__)
#define mb_avail_data(m) ((m)->wpos - (m)->rpos)

struct device;
struct device_attribute;
struct tipc_msg_buf { void *buf_va; size_t rpos, wpos, buf_sz; };
struct tipc_chan { u32 local, remote; };
struct tipc_chan_ops {
	void (*handle_event)(void *, int);
	struct tipc_msg_buf *(*handle_msg)(void *, struct tipc_msg_buf *);
};
enum { TIPC_CHANNEL_CONNECTED, TIPC_CHANNEL_DISCONNECTED, TIPC_CHANNEL_SHUTDOWN };
static bool privileged;
static struct tipc_chan *tipc_create_channel(struct device *, const struct tipc_chan_ops *, void *);
static int tipc_chan_connect(struct tipc_chan *, const char *);
static void tipc_chan_shutdown(struct tipc_chan *);
static void tipc_chan_destroy(struct tipc_chan *);
#include "probe.h"

enum scenario {
	GOOD, NO_CHAN, FAILED, NO_CONNECTION, NO_REQUEST, DENIED, LOST, OFFLINE,
	WRONG_PEER, ATTACHED, SHORT_HEADER, TOO_LONG, BAD_LENGTH, EARLY,
	WRONG_DST, ZERO_SRC, ZERO_WRONG_DST, ZERO_ATTACHED, ZERO_FLAGS,
	ZERO_RESERVED, ZERO_EARLY, ZERO_NO_LOCAL, ZERO_NO_PEER, ZERO_LAST, TOTAL,
};
static enum scenario scenario;
static struct tipc_chan endpoint;
static int created, closed, destroyed;

static struct tipc_chan *tipc_create_channel(struct device *dev, const struct tipc_chan_ops *ops,
					      void *arg)
{
	assert(ops == &storage_ops && !arg && ++created == 1);
	return scenario == NO_CHAN ? (void *)(intptr_t)-ENOENT : &endpoint;
}

static void message(void)
{
	u8 buf[sizeof(struct tipc_msg_hdr) + 552] = {};
	struct tipc_msg_hdr *hdr = (void *)buf;
	struct tipc_msg_buf mb = { buf, sizeof(*hdr), sizeof(buf), sizeof(buf) };

	hdr->src = scenario >= ZERO_SRC ? 0 : endpoint.remote + (scenario == WRONG_PEER);
	hdr->dst = endpoint.local + (scenario == WRONG_DST || scenario == ZERO_WRONG_DST);
	hdr->len = 552 - (scenario == BAD_LENGTH);
	hdr->shm_cnt = scenario == ATTACHED || scenario == ZERO_ATTACHED;
	hdr->flags = scenario == ZERO_FLAGS;
	hdr->reserved = scenario == ZERO_RESERVED;
	if (scenario == SHORT_HEADER)
		mb.wpos = mb.rpos - 1;
	if (scenario == TOO_LONG)
		mb.wpos++;
	hdr->data[0] = 16;
	hdr->data[12] = 40;
	hdr->data[13] = hdr->data[29] = hdr->data[33] = 2;
	hdr->data[551] = 2;
	if (scenario == ZERO_LAST) {
		hdr->data[544] = hdr->data[545] = 255;
		hdr->data[547] = 1;
		hdr->data[551] = 4;
	}
	assert(storage_ops.handle_msg(NULL, &mb) == &mb);
}

static int tipc_chan_connect(struct tipc_chan *chan, const char *port)
{
	char buf[64];

	assert(chan == &endpoint && !strcmp(port, "com.android.trusty.storage.proxy"));
	assert(storage_probe_store(NULL, NULL, "observe\n", 8) == -EALREADY);
	assert(storage_probe_show(NULL, NULL, buf) == 8 && !strcmp(buf, "pending\n"));
	if (scenario == FAILED)
		return -EIO;
	if (scenario == NO_CONNECTION)
		return 0;
	if (scenario == EARLY || scenario == ZERO_EARLY)
		message();
	if (scenario == DENIED) {
		storage_event(NULL, TIPC_CHANNEL_DISCONNECTED);
		return 0;
	}
	storage_event(NULL, TIPC_CHANNEL_CONNECTED);
	if (scenario == NO_REQUEST)
		return 0;
	if (scenario == LOST || scenario == OFFLINE)
		storage_event(NULL, scenario == LOST ? TIPC_CHANNEL_DISCONNECTED : TIPC_CHANNEL_SHUTDOWN);
	message();
	storage_event(NULL, TIPC_CHANNEL_DISCONNECTED);
	return 0;
}

static void tipc_chan_shutdown(struct tipc_chan *chan)
{
	assert(chan == &endpoint && !storage_chan && ++closed == 1);
}

static void tipc_chan_destroy(struct tipc_chan *chan)
{
	assert(chan == &endpoint && ++destroyed == 1);
}

static void lifecycle(void)
{
	static const char *const expected[TOTAL] = {
		[GOOD] = "counter\n",
		[NO_CHAN] = "no-channel\n",
		[FAILED] = "connect-error\n",
		[NO_CONNECTION] = "connect-timeout\n",
		[NO_REQUEST] = "request-timeout\n",
		[DENIED] = "unavailable\n",
		[LOST] = "disconnected\n",
		[OFFLINE] = "disconnected\n",
		[ZERO_SRC] = "counter zero-source\n",
		[ZERO_LAST] = "read-last zero-source\n",
	};
	char buf[64];

	assert(storage_probe_show(NULL, NULL, buf) == -EACCES);
	assert(storage_probe_store(NULL, NULL, "observe\n", 8) == -EACCES);
	privileged = true;
	assert(storage_probe_store(NULL, NULL, "observe", 7) == -EINVAL);
	assert(storage_probe_store(NULL, NULL, "observe\0", 8) == -EINVAL);
	for (scenario = GOOD; scenario < TOTAL; scenario++) {
		const char *want = expected[scenario] ?: "invalid-envelope\n";

		endpoint.local = scenario == ZERO_NO_LOCAL ? 0 : 1024;
		endpoint.remote = scenario == ZERO_NO_PEER ? 0 : 1073;
		storage_started = false;
		storage_local = storage_peer = storage_done = created = closed = destroyed = 0;
		storage_zero_source = false;
		storage_result = NULL;
		assert(storage_probe_show(NULL, NULL, buf) == 5 && !strcmp(buf, "idle\n"));
		ssize_t rc = storage_probe_store(NULL, NULL, "observe\n", 8);
		assert(rc == (scenario == NO_CHAN ? -ENOENT : scenario == FAILED ? -EIO : 8));
		assert(storage_done == 1 && closed == (rc == 8) && destroyed == (rc != -ENOENT));
		message();
		assert(storage_probe_store(NULL, NULL, "observe\n", 8) == -EALREADY);
		assert(storage_probe_show(NULL, NULL, buf) > 0 && !strcmp(buf, want));
	}
}

int main(void)
{
	u8 bytes[553] = {};
	u8 *msg = bytes + 1;
	u8 *frame = msg + 40;

	lifecycle();
	msg[0] = 16;
	msg[12] = 40;
	msg[13] = msg[29] = msg[33] = 2;
	frame[511] = 2;
	memset(frame + 484, 0x5a, 16);
	assert(!strcmp(shiba_storage_kind(msg, 552), "counter"));
	for (size_t i = 0; i < 552; i++) {
		assert(!strcmp(shiba_storage_kind(msg, i), "invalid"));
		msg[i] ^= 1;
		bool opaque = (i >= 4 && i < 8) || (i >= 524 && i < 540);
		assert((!strcmp(shiba_storage_kind(msg, 552), "counter")) == opaque);
		msg[i] ^= 1;
	}
	frame[511] = 4;
	frame[507] = 1;
	assert(!strcmp(shiba_storage_kind(msg, 552), "read-single"));
	frame[504] = frame[505] = 255;
	assert(!strcmp(shiba_storage_kind(msg, 552), "read-last"));
	frame[507] = 2;
	msg[33] = 4;
	assert(!strcmp(shiba_storage_kind(msg, 552), "invalid"));
	frame[505]--;
	assert(!strcmp(shiba_storage_kind(msg, 552), "read-pair"));
	msg[25] = 2;
	assert(!strcmp(shiba_storage_kind(msg, 552), "reliable"));
	msg[0] = 4;
	assert(!strcmp(shiba_storage_kind(msg, 552), "file-open"));
	printf("Trusty first request passed %d channel cases, 552 truncations and 552 byte changes\n", TOTAL);
}
