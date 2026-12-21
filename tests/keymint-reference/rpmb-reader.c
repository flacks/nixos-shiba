// SPDX-License-Identifier: GPL-2.0-only
/* Compile the actual Shiba transaction against a memory-only transport. */
#include <assert.h>
#include <endian.h>
#include <errno.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16, __be16;
typedef uint32_t __be32;
#define cpu_to_be16(x) htobe16(x)
#define be16_to_cpu(x) be16toh(x)
struct mutex { pthread_mutex_t native; };
#define mutex_init(m) assert(!pthread_mutex_init(&(m)->native, NULL))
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

struct fixture {
	struct shiba_rpmb_reader reader;
	struct shiba_rpmb_query query;
	struct rpmb_frame expected;
	struct shiba_rpmb_reply response;
	ssize_t sent, received;
	unsigned sends, receives;
	bool contend;
};

static void *compete(void *arg)
{
	struct fixture *f = arg;
	struct shiba_rpmb_reply reply;

	memset(&reply, 0xaa, sizeof(reply));
	assert(shiba_rpmb_read(&f->reader, &f->query, &reply) == -EBUSY);
	assert(!memchr_inv(&reply, 0, sizeof(reply)));
	return NULL;
}

static void contention(struct fixture *f)
{
	pthread_t other;

	if (f->contend) {
		assert(!pthread_create(&other, NULL, compete, f));
		assert(!pthread_join(other, NULL));
	}
}

static ssize_t send_frame(void *ctx, const struct rpmb_frame *frame)
{
	struct fixture *f = ctx;

	assert(f->sends == f->receives);
	f->sends++;
	assert(!memcmp(frame, &f->expected, 512));
	contention(f);
	return f->sent;
}

static ssize_t receive_frames(void *ctx, struct rpmb_frame *frames, size_t bytes)
{
	struct fixture *f = ctx;

	assert(f->sends == f->receives + 1);
	f->receives++;
	assert(bytes == (f->query.blocks == 2 ? 1024 : 512));
	assert(!memchr_inv(frames, 0, bytes));
	/* Fill the private staging buffer even on error to test containment. */
	memcpy(frames, &f->response, bytes);
	contention(f);
	return f->received;
}

static const struct shiba_rpmb_transport transport = {
	.send = send_frame,
	.receive = receive_frames,
};

static void init(struct fixture *f, const struct rpmb_frame *wire)
{
	*f = (struct fixture){ .expected = *wire, .sent = 512 };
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
	shiba_rpmb_reader_init(&f->reader, &transport, f);
}

static void finish(struct fixture *f)
{
	assert(!allocated);
	assert(!pthread_mutex_destroy(&f->reader.lock.native));
}

static void exchange(struct fixture *f, ssize_t expected)
{
	struct shiba_rpmb_reply reply;

	memset(&reply, 0xaa, sizeof(reply));
	assert(shiba_rpmb_read(&f->reader, &f->query, &reply) == expected);
	if (expected > 0)
		assert(!memcmp(&reply, &f->response, sizeof(reply)));
	else
		assert(!memchr_inv(&reply, 0, sizeof(reply)));
	assert(!allocated);
}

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
	assert(f.sends == 1 && f.receives == 1 && !f.reader.failed);
	finish(&f);
}

#ifdef READER_TEST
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
	assert(!f.sends && !f.receives && !f.reader.failed);
	f.query.address = UINT16_MAX - 1;
	no_memory = true;
	exchange(&f, -ENOMEM);
	no_memory = false;
	assert(!f.sends && !f.receives && !f.reader.failed);
	f.contend = true;
	exchange(&f, 1024);
	exchange(&f, 1024);
	assert(f.sends == 2 && f.receives == 2);
	finish(&f);
}

static void retired(struct fixture *f, ssize_t error, unsigned receives)
{
	exchange(f, error);
	assert(f->reader.failed);
	exchange(f, -ENODEV);
	assert(f->sends == 1 && f->receives == receives);
	finish(f);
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
	check_faults(&counter);
	check_faults(&read);
	check_faults(&pair);
	init(&f, &read);
	memset(f.response.frames[0].data, 0, 256);
	f.response.frames[0].result = htobe16(4);
	exchange(&f, 512);
	assert(!f.reader.failed);
	f.response.frames[0].result = 0;
	exchange(&f, 512);
	finish(&f);

	init(&f, &read);
	const struct shiba_rpmb_transport incomplete = { .send = send_frame };
	f.reader.transport = &incomplete;
	exchange(&f, -ENODEV);
	assert(!f.sends && !f.receives);
	finish(&f);
	puts("Shiba RPMB reader passed operation, bounds, contention, completion and reply checks");
	return 0;
}
#endif
