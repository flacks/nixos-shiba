// SPDX-License-Identifier: GPL-2.0-only
/* Memory-only pages and requests for the kernel code in block-map.h. */
typedef unsigned int gfp_t;
enum { PAGE_SHIFT = 12, PAGE_SIZE = 1 << PAGE_SHIFT, SECTOR_SHIFT = 9, __GFP_ZERO = 16 };
struct page;
struct bio_vec {
	void *bv_page;
	unsigned int bv_offset, bv_len;
};
struct bio {
	void *bi_private;
	void (*bi_end_io)(struct bio *);
	struct bio_vec vec[2];
	unsigned int count;
	bool bounce;
};
struct req_iterator { unsigned int i; };
struct bvec_iter_all { unsigned int i; };

#define rq_for_each_segment(bv, rq, it) \
	for ((it).i = 0; (it).i < (rq)->bio->count && ((bv) = (rq)->bio->vec[(it).i], 1); (it).i++)
#define bio_for_each_segment_all(bv, bio, it) \
	for ((it).i = 0; (it).i < (bio)->count && ((bv) = &(bio)->vec[(it).i], 1); (it).i++)
#define req_op(rq) ((rq)->op)
#define op_is_write(op) ((op) == REQ_OP_DRV_OUT)
#define object_is_on_stack(p) false
#define queue_max_hw_sectors(q) 8U
#define page_address(page) ((void *)(page))

static void blk_mq_map_bio_put(struct bio *bio)
{
	free(bio);
}

static void memset_page(void *page, size_t offset, int val, size_t len)
{
	assert(offset + len <= PAGE_SIZE);
	memset((u8 *)page + offset, val, len);
}

static void memcpy_from_bvec(char *p, const struct bio_vec *bv)
{
	memcpy(p, (u8 *)bv->bv_page + bv->bv_offset, bv->bv_len);
}

static struct bio *blk_rq_map_bio_alloc(struct request *rq, int pages, gfp_t flags)
{
	assert(rq == &sim.rq && !rq->bio && flags == GFP_NOIO && pages >= 1 && pages <= 2);
	if (sim.fault == REPLY_ALLOCATION && rq->op == REQ_OP_DRV_IN)
		return NULL;
	return calloc(1, sizeof(struct bio));
}

static struct page *alloc_page(gfp_t flags)
{
	assert(flags == (GFP_NOIO | __GFP_ZERO));
	void *page = aligned_alloc(PAGE_SIZE, PAGE_SIZE);
	assert(page);
	return memset(page, 0, PAGE_SIZE);
}

static void __bio_add_page(struct bio *bio, struct page *page, unsigned int size, unsigned int offset)
{
	assert(!bio->count && !offset && (size == 512 || size == 1024));
	bio->bounce = true;
	bio->vec[bio->count++] = (struct bio_vec){ page, offset, size };
}

static void bio_free_pages(struct bio *bio)
{
	if (bio->count) {
		assert(bio->bounce && bio->count == 1);
		free(bio->vec[0].bv_page);
	}
}

static struct bio *bio_map_kern(struct request *rq, void *data, unsigned int size, gfp_t flags)
{
	struct bio *bio = blk_rq_map_bio_alloc(rq, 1, flags);

	if (!bio)
		return ERR_PTR(-ENOMEM);
	/* Split a direct pair to exercise iteration and a nonzero offset. */
	assert(size == 512 || size == 1024);
	for (unsigned int i = 0; i < size; i += 512)
		bio->vec[bio->count++] = (struct bio_vec){ data, i, 512 };
	bio->bi_end_io = blk_mq_map_bio_put;
	return bio;
}

static int blk_rq_append_bio(struct request *rq, struct bio *bio)
{
	assert(!rq->bio && bio->count && bio->bi_end_io);
	if (sim.fault == MAPPING)
		return -EIO;
	if (bio->bounce)
		sim.bounced++;
	else
		sim.direct++;
	rq->bio = bio;
	rq->buffer = bio->vec[0].bv_page;
	for (unsigned int i = 0; i < bio->count; i++)
		rq->cmd.bytes += bio->vec[i].bv_len;
	rq->cmd.sc_data_direction = op_is_write(rq->op) ? DMA_TO_DEVICE : DMA_FROM_DEVICE;
	return 0;
}

#include "block-map.h"
