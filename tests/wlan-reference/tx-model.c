// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the real DHD enqueue, scheduling, dequeue and retry functions. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
typedef struct flow_queue {
	void *head, *tail;
	uint16 len, max;
	unsigned int failures;
	int (*cb)(struct flow_queue *, void *);
} flow_queue_t;
typedef struct {
	bool active;
	int status;
	void *prot_info;
	flow_queue_t queue;
	struct {
		int tid, ifindex, num_tx_dropped;
	} flow_info;
} flow_ring_node_t;
typedef struct {
	bool flowid_allocator;
	unsigned int max_tx_flowid;
	int dequeue_prec_map, tcpack_sup_mode;
	unsigned long txpath_mem;
} dhd_pub_t;
struct dhd_bus {
	dhd_pub_t *dhd;
	unsigned int max_submission_rings;
};
struct packet {
	void *next;
	bool posted, freed;
};

enum {
	BCME_OK, BCME_ERROR = -1, BCME_NORESOURCE = -22, BCME_NOTREADY = -25,
	FLOW_RING_STATUS_OPEN = 0, FLOW_RING_STATUS_CREATE_PENDING = 1,
	FLOW_RING_STATUS_DELETE_PENDING = 3, FLOW_RING_STATUS_STA_FREEING = 7,
};

static flow_ring_node_t ring;
static dhd_pub_t pub;
static struct dhd_bus bus = { .dhd = &pub, .max_submission_rings = 1 };
static bool locked, compete, congested;
static int completion_result, posts;
static void after_unlock(void);
bool agg_h2d_db_enab;

/* The handheld build uses the PCIe path with a per-flow BH spinlock. */
#define DHD_LOSSLESS_ROAMING
#define DHD_MEM_STATS
#define DHDTCPACK_SUPPRESS
#define AGG_H2D_DB
#define TCPACK_SUP_HOLD 1
#define ASSERT assert
#define BCMFASTPATH(fn) fn
#define INLINE inline
#define TRUE true
#define FALSE false
#define DHD_TRACE(args)
#define DHD_INFO(args)
#define DHD_ERROR(args)
#define DHD_ERROR_RLMT(args)
#define DHD_FLOW_RING(dhd, id) (&ring)
#define DHD_PKT_GET_FLOWID(pkt) 0
#define DHD_FLOW_QUEUE_FULL(q) ((q)->len >= (q)->max)
#define FLOW_QUEUE_PKT_NEXT(p) (((struct packet *)(p))->next)
#define FLOW_QUEUE_PKT_SETNEXT(p, x) (FLOW_QUEUE_PKT_NEXT(p) = (x))
#define DHD_CUMM_CTR_INCR(p) assert(locked)
#define DHD_CUMM_CTR_DECR(p) assert(locked)
#define DHD_FLOWRING_LOCK(lock, f) do { assert(!locked); locked = true; (f) = 1; } while (0)
#define DHD_FLOWRING_UNLOCK(lock, f) do { assert(locked && (f)); after_unlock(); } while (0)
#define DHD_MEM_STATS_LOCK(lock, f) do { assert(locked); (f) = 1; } while (0)
#define DHD_MEM_STATS_UNLOCK(lock, f) assert(locked && (f))
#define PKTORPHAN(p)
#define PKTLEN(osh, p) 1
#define PKTCFREE(osh, p, send) discard(p)
#define dhd_prot_txdata_write_flush(dhd, id) assert(locked)
#define dhd_prot_schedule_aggregate_h2d_db(dhd, id) assert(locked)
#define dhd_tcpack_check_xmit(dhd, pkt) BCME_OK

static void discard(struct packet *pkt)
{
	assert(!locked && !pkt->posted && !pkt->freed);
	pkt->freed = true;
}

static int dhd_prot_txdata(dhd_pub_t *dhd, struct packet *pkt, int ifidx)
{
	assert(locked && !pkt->posted && !pkt->freed);
	if (congested)
		return BCME_NORESOURCE;
	pkt->posted = true;
	posts++;
	return BCME_OK;
}

#include "tx-path.h"

/* Run the competing completion at its first legal entry into the ring. */
static void after_unlock(void)
{
	bool empty = false;

	locked = false;
	if (compete) {
		compete = false;
		completion_result = dhd_bus_schedule_queue(&bus, 0, true, 64, &empty);
	}
}

static void reset(void)
{
	assert(!locked && !compete);
	ring = (flow_ring_node_t){
		.active = true, .prot_info = &pub,
		.queue = { .max = 2, .cb = dhd_flow_queue_overflow },
	};
	pub = (dhd_pub_t){ .flowid_allocator = true, .dequeue_prec_map = 1 };
	congested = false;
	posts = 0;
}

static int submit(struct packet *pkt)
{
	int ret = dhd_bus_txdata(&bus, pkt, 0);

	assert(!locked);
	return ret;
}

static void test_race(void)
{
	struct packet p = {};

	reset();
	compete = true;
	assert(submit(&p) == (FIXED ? BCME_OK : BCME_NOTREADY));
	assert(completion_result == (FIXED ? BCME_NOTREADY : BCME_OK));
	assert(posts == 1 && p.posted && !p.freed && ring.queue.len == 0);
	assert(!ring.flow_info.num_tx_dropped);
}

static void test_full(void)
{
	struct packet first = {}, second = {}, third = {};

	reset();
	ring.queue.max = 1;
	congested = true;
	assert(submit(&first) == BCME_OK);
	assert(ring.queue.head == &first && ring.queue.len == 1);
	assert(submit(&second) == BCME_NORESOURCE);
	assert(second.freed && !first.freed && ring.flow_info.num_tx_dropped == 1);
	assert(ring.queue.failures == 2 && posts == 0);

	/* A drain may make room for the retry. It is queued exactly once. */
	congested = false;
	assert(submit(&third) == BCME_OK);
	assert(posts == 1 && first.posted && !third.posted && !third.freed);
	assert(ring.queue.failures == 3 && ring.queue.head == &third);
	assert(dhd_bus_schedule_queue(&bus, 0, false, 0, NULL) == BCME_OK);
	assert(posts == 2 && third.posted && !ring.queue.len);
}

static void test_pending(void)
{
	struct packet one = {}, two = {}, three = {};
	bool empty = true;

	reset();
	ring.status = FLOW_RING_STATUS_CREATE_PENDING;
	assert(submit(&one) == BCME_OK && submit(&two) == BCME_OK);
	assert(submit(&three) == BCME_NORESOURCE && three.freed);
	assert(!posts && ring.queue.len == 2 && ring.queue.failures == 1);
	assert(dhd_bus_schedule_queue(&bus, 0, true, 1, &empty) == BCME_NOTREADY);
	ring.status = FLOW_RING_STATUS_OPEN;
	assert(dhd_bus_schedule_queue(&bus, 0, true, 1, &empty) == BCME_OK);
	assert(!empty && one.posted && !two.posted);
	assert(dhd_bus_schedule_queue(&bus, 0, true, 1, &empty) == BCME_OK);
	assert(empty && two.posted && !locked);
}

static void test_other_paths(void)
{
	struct packet inactive = {}, closing = {}, roaming = {}, missing = {};
	bool empty = false;

	reset();
	assert(dhd_bus_schedule_queue(&bus, 0, true, 1, &empty) == BCME_NOTREADY);
	assert(!empty && !locked);
	ring.active = false;
	assert(submit(&inactive) == BCME_ERROR && inactive.freed);
	ring.active = true;
	ring.status = FLOW_RING_STATUS_DELETE_PENDING;
	assert(submit(&closing) == BCME_ERROR && closing.freed);
	assert(ring.flow_info.num_tx_dropped == 2 && !posts);

	reset();
	pub.dequeue_prec_map = 0;
	assert(submit(&roaming) == BCME_OK && !posts && ring.queue.len == 1);
	pub.dequeue_prec_map = 1;
	assert(dhd_bus_schedule_queue(&bus, 0, true, 1, &empty) == BCME_OK);
	assert(empty && roaming.posted && !locked);
	ring.prot_info = NULL;
	assert(submit(&missing) == BCME_NOTREADY && !missing.posted && !missing.freed);
	assert(!locked && ring.queue.head == &missing);
}

int main(void)
{
	test_race();
	test_full();
	test_pending();
	test_other_paths();
	puts(FIXED ? "DHD TX single-lock drain passed" : "Reproduced DHD TX false drop");
}
