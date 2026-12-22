/* SPDX-License-Identifier: GPL-2.0-only */
/* Minimal in-memory transport for both storage channel tests. */
#define __packed __attribute__((packed))
#define DEFINE_MUTEX(n) bool n
#define mutex_lock(p) do { assert(!*(p)); *(p) = true; } while (0)
#define mutex_unlock(p) do { assert(*(p)); *(p) = false; } while (0)
#define lockdep_assert_held(p) assert(*(p))
#define DECLARE_COMPLETION(n) int n
#define REPLY_TIMEOUT 5000
#define msecs_to_jiffies(x) (x)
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
static struct tipc_chan *tipc_create_channel(struct device *, const struct tipc_chan_ops *, void *);
static int tipc_chan_connect(struct tipc_chan *, const char *);
static void tipc_chan_shutdown(struct tipc_chan *);
static void tipc_chan_destroy(struct tipc_chan *);
#include "tipc-header.h"
#include "shiba-storage-ipc.h"
