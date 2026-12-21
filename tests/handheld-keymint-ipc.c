// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the transport's actual queue and completion paths with fake virtqueues. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef unsigned int atomic_t;
typedef uint16_t u16;
#define atomic_inc(p) (++*(p))
#define atomic_read(p) (*(p))
#define mutex_lock(p) ((void)0)
#define mutex_unlock(p) ((void)0)
#define wake_up_interruptible_all(p) ((void)0)
#define sg_init_one(s, m, n) ((void)0)
#define virtqueue_kick_prepare(q) false
#define virtqueue_notify(q) assert(false)
#define virtqueue_kick(q) ((void)0)
#define handle_dropped_mb(v, b) (++drops)
#define _put_txbuf_locked(v, b) false
#define _handle_rxbuf(v, b, n) ((void)(b), 0)
#define VDS_ONLINE 1
#define GFP_KERNEL 0
#define capable(c) admin
#define sysfs_emit(b, ...) snprintf(b, 512, __VA_ARGS__)
#define dev_to_virtio(d) ((d)->vdev)
#define virtio_has_feature(d, bit) ((d)->packed)
#define virtqueue_get_vring(q) (&(q)->ring)
#define virtqueue_is_broken(q) ((q)->broken)
#define READ_ONCE(x) (x)
#define virtio16_to_cpu(d, x) (x)
static bool admin;
static unsigned drops;

struct device_attribute;
struct scatterlist { int unused; };
struct virtio_device { void *priv; bool packed; };
struct device { struct virtio_device *vdev; };
struct index_field { u16 idx; };
struct vring {
	unsigned num;
	struct index_field *avail, *used;
};
struct tipc_msg_buf {
#include "tx-kind.h"
};
struct virtqueue {
	struct virtio_device *vdev;
	struct vring ring;
	bool broken;
	struct tipc_msg_buf *next;
	unsigned len;
};

static int virtqueue_add_outbuf(struct virtqueue *q, struct scatterlist *sg,
				int count, struct tipc_msg_buf *mb, int flags)
{
	assert(sg && count == 1 && flags == GFP_KERNEL);
	if (q->next)
		return -ENOSPC;
	q->next = mb;
	return 0;
}

static struct tipc_msg_buf *virtqueue_get_buf(struct virtqueue *q, unsigned *len)
{
	struct tipc_msg_buf *mb = q->next;

	*len = q->len;
	q->next = NULL;
	return mb;
}

#include "counts.h"
struct tipc_virtio_dev {
	int state;
	struct virtqueue *txvq, *rxvq;
	struct tipc_counts counts;
};
#include "ipc.h"

int main(void)
{
	struct virtio_device vdev = {};
	struct device dev = { &vdev };
	struct virtqueue tx = { .vdev = &vdev }, rx = { .vdev = &vdev };
	struct tipc_virtio_dev vds = { .txvq = &tx, .rxvq = &rx };
	struct index_field avail = { 17 }, used = { 1 };
	struct tipc_msg_buf reused = {}, other = {};
	char buf[512] = {};

	vdev.priv = &vds;
	assert(keymint_ipc_counts_show(&dev, NULL, buf) == -EPERM && !buf[0]);
	assert(keymint_rx_ring_show(&dev, NULL, buf) == -EPERM && !buf[0]);
	tipc_mark_tx(&reused, TIPC_TX_CONNECT);
	assert(vds_queue_txbuf(&vds, &reused) == -ENODEV);
	vds.state = VDS_ONLINE;
	assert(!vds_queue_txbuf(&vds, &reused));
	tipc_mark_tx(&other, TIPC_TX_DATA);
	assert(vds_queue_txbuf(&vds, &other) == -ENOSPC);
	_txvq_cb(&tx);
	rx.next = &other;
	_rxvq_cb(&rx);
	tipc_mark_tx(&reused, TIPC_TX_DATA);
	assert(!vds_queue_txbuf(&vds, &reused));
	assert(vds.counts.queued[TIPC_TX_DATA] == 1);
	assert(!vds.counts.returned[TIPC_TX_DATA]);
	_txvq_cb(&tx);
	_txvq_cb(&tx);
	assert(!vds_queue_txbuf(&vds, &reused));
	tx.len = (unsigned)-EIO;
	_txvq_cb(&tx);
	tx.len = 0;
	tipc_mark_tx(&reused, TIPC_TX_DISCONNECT);
	assert(!vds_queue_txbuf(&vds, &reused));
	_txvq_cb(&tx);
	assert(drops == 1);
	admin = true;
	assert(keymint_ipc_counts_show(&dev, NULL, buf) > 0);
	assert(!strcmp(buf, "connect=1 connect_done=1 connect_drop=0 "
		       "data=2 data_done=1 data_drop=1 close=1 close_done=1 close_drop=0 "
		       "queue_errors=2 rx=1 conn_rsp=0 connected=0 peer_close=0 "
		       "data_rx=0 delivered=0 connect_timeout=0\n"));
	puts("Trusty IPC counter access, queue errors, buffer reuse, drops and returns passed");
	vdev.packed = true;
	assert(keymint_rx_ring_show(&dev, NULL, buf) == -EOPNOTSUPP);
	vdev.packed = false;
	rx.ring = (struct vring){ 16, &avail, &used };
	assert(keymint_rx_ring_show(&dev, NULL, buf) > 0);
	assert(!strcmp(buf, "size=16 avail=17 used=1 consumed=1 pending=0 posted=16 "
		       "callbacks=1 refill_errors=0 broken=0\n"));
	/* A completed buffer across the 16-bit boundary must remain pending. */
	vds.counts.rx = 2 * UINT16_MAX + 1;
	avail.idx = 15;
	used.idx = 0;
	rx.next = &other;
	for (int i = 0; i < 2; i++) {
		assert(keymint_rx_ring_show(&dev, NULL, buf) > 0);
		assert(!strcmp(buf, "size=16 avail=15 used=0 consumed=65535 pending=1 posted=15 "
			       "callbacks=1 refill_errors=0 broken=0\n"));
		assert(rx.next == &other && !used.idx && avail.idx == 15);
	}
	_rxvq_cb(&rx);
	rx.broken = true;
	vds.counts.refill_errors++;
	assert(keymint_rx_ring_show(&dev, NULL, buf) > 0);
	assert(!strcmp(buf, "size=16 avail=15 used=0 consumed=0 pending=0 posted=15 "
		       "callbacks=2 refill_errors=1 broken=1\n"));
	puts("Trusty RX split ring, passive reads, wrap, pending and refill cases passed");
}
