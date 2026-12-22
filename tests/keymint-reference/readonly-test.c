// SPDX-License-Identifier: GPL-2.0-only
/* Pinned AOSP request and response handlers, in process or on a test socket. */
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <unistd.h>

#include "readonly.h"
#include "adapter-test.h"

typedef int handle_t;
typedef uint64_t ns_handle_t;
#define NO_ERROR 0
#define ERR_GENERIC (-1)
#define ERR_NOT_VALID (-3)
#define ERR_NOT_IMPLEMENTED (-4)
#define SS_DBG_IO(...) ((void)0)
#define SS_ERR(...) ((void)0)
#define countof(x) (sizeof(x) / sizeof((x)[0]))

struct ro_counts observed;
static handle_t channel = 1;
static unsigned capacity, fail_probe;
static bool external, adapter;
#ifdef SHIBA_ADAPTER_AUTH
static struct adapter_test device;

void ro_use_adapter(unsigned int blocks, unsigned int fail_at)
{
	assert(!external && !adapter);
	adapter = true;
	device = (struct adapter_test){
		.capacity = blocks, .fail_at = fail_at, .seal = test_seal_frames,
	};
}

static size_t adapter_serve(const void *wire, size_t size, struct ro_reply *reply)
{
	struct model_reply packet;

	assert(capacity == device.capacity);
	size_t n = test_ufs_exchange(&device, wire, size, &packet);

	memcpy(reply, &packet, sizeof(*reply));
	return n;
}

static unsigned frame_kind(const struct ro_reply *reply)
{
	struct rpmb_packet frame;

	memcpy(&frame, reply->payload, sizeof(frame));
	if (rpmb_get_u16(frame.req_resp) == RPMB_RESP_GET_COUNTER)
		return RO_COUNTER;
	assert(rpmb_get_u16(frame.req_resp) == RPMB_RESP_DATA_READ);
	return rpmb_get_u16(frame.result) == RPMB_RES_ADDR_FAILURE ? RO_MISS : RO_DATA;
}
#endif
#ifdef SHIBA_QUEUE_CLIENT
static bool queue_test;

void ro_use_queue(void)
{
	queue_test = true;
}
#endif

void ro_use_simulator(void)
{
	external = true;
}

void ro_configure(unsigned blocks, unsigned fail_at)
{
	assert(blocks <= UINT16_MAX + 1u);
	observed = (struct ro_counts){};
	capacity = blocks;
	fail_probe = fail_at;
}

static int sync_ipc_send_msg(handle_t session, struct iovec *tx, unsigned nt,
			     struct iovec *rx, unsigned nr)
{
	uint8_t wire[2048];
	struct ro_reply reply;
	size_t size = 0;

	assert(session == channel && nr == 2 && rx[0].iov_len == sizeof(reply.header));
	for (unsigned i = 0; i < nt; i++) {
		assert(tx[i].iov_len <= sizeof(wire) - size);
		if (tx[i].iov_len)
			memcpy(wire + size, tx[i].iov_base, tx[i].iov_len);
		size += tx[i].iov_len;
	}

	size_t n;
#ifdef SHIBA_ADAPTER_AUTH
	if (adapter) {
		n = adapter_serve(wire, size, &reply);
		if (!n) {
			observed.refused++;
			return ERR_IO;
		}
	} else
#endif
		n = ro_serve(wire, size, &reply, capacity);
#ifdef SHIBA_QUEUE_CLIENT
	if (queue_test) {
		assert(!external && !fail_probe && !reply.header.result);
		assert(n == sizeof(reply.header) + sizeof(struct rpmb_packet));
		assert(reply.payload[0] == RO_MISS);
		check_denied_probe(wire + sizeof(reply.header), size - sizeof(reply.header));
		/* Discard the synthetic miss before the reference client sees it. */
		memset(reply.payload, 0, sizeof(reply.payload));
		reply.header.result = STORAGE_ERR_ACCESS;
		n = reply.header.size = sizeof(reply.header);
	}
#endif
	if (external) {
		struct ro_reply packet;

		assert(capacity == 32768);
		if (send(STDIN_FILENO, wire, size, MSG_NOSIGNAL) != (ssize_t)size ||
		    recv(STDIN_FILENO, &packet, sizeof(packet), MSG_TRUNC) != (ssize_t)n) {
			observed.refused++;
			return ERR_IO;
		}
		assert(!memcmp(&packet, &reply, n));
		memcpy(&reply, &packet, n);
#ifdef SHIBA_QUEUE_CLIENT
		if (reply.header.result == STORAGE_NO_ERROR) {
			size_t offset = sizeof(struct storage_msg) + sizeof(struct storage_rpmb_send_req);

			assert(size == offset + sizeof(struct rpmb_packet));
			check_reader_query(wire + offset, size - offset,
					   n - sizeof(reply.header), reply.payload[0] == RO_MISS);
		}
#endif
	}
	assert(n >= sizeof(reply.header) && n <= sizeof(reply) && n == reply.header.size);
	size_t bytes = n - sizeof(reply.header);
	assert(bytes <= rx[1].iov_len);
	memcpy(rx[0].iov_base, &reply.header, sizeof(reply.header));
	if (reply.header.result) {
		assert(!bytes);
		if (reply.header.result == STORAGE_ERR_NOT_FOUND)
			observed.absent++;
		else
			observed.refused++;
	} else {
		assert(bytes == sizeof(struct rpmb_packet) || bytes == 2 * sizeof(struct rpmb_packet));
		unsigned kind = reply.payload[0];
#ifdef SHIBA_ADAPTER_AUTH
		if (adapter)
			kind = frame_kind(&reply);
#endif
		if (!external && !adapter && fail_probe && kind != RO_COUNTER &&
		    observed.data + observed.misses + 1 == fail_probe) {
			observed.refused++;
			return ERR_IO;
		}
		memcpy(rx[1].iov_base, reply.payload, bytes);
		if (kind == RO_COUNTER)
			observed.counter++;
		else if (kind == RO_MISS)
			observed.misses++;
		else {
			assert(kind == RO_DATA);
			observed.data++;
		}
	}
	return n;
}

#include "wire-client.h"

int ro_open(int handle, const char *name, uint64_t *file, bool create)
{
	return ns_open_file(handle, name, file, create);
}

int ro_read_blocks(uint16_t block, unsigned count)
{
	struct rpmb_packet req = {
		.nonce.byte = { 1, 2, 3 },
		.address = rpmb_u16(block),
		.block_count = rpmb_u16(count),
		.req_resp = rpmb_u16(RPMB_REQ_DATA_READ),
	};
	uint8_t data[MAX_PACKET_COUNT][sizeof(req)];

	assert(count <= MAX_PACKET_COUNT);
	memset(data, 0xcc, sizeof(data));
	int rc = rpmb_send(&channel, NULL, 0, &req, sizeof(req), data,
			   count * sizeof(req), false, false);
	if (rc) {
		for (size_t i = 0; i < sizeof(data); i++)
			assert(((uint8_t *)data)[i] == 0xcc);
		/* ERR_IO and host -ENOENT share a value. Only an explicit
		 * device miss below may advance the size search.
		 */
		return -EIO;
	}
	/* A single response must not touch the unused second receive slot. */
	if (count == 1) {
		static const uint8_t untouched[sizeof(req)] = { [0 ... sizeof(req) - 1] = 0xcc };

		assert(!memcmp(data[1], untouched, sizeof(untouched)));
	}
#ifdef SHIBA_ADAPTER_AUTH
	if (adapter) {
		int result = test_verify_frames(data, count, RPMB_RESP_DATA_READ, &req.nonce, block);

		if (block >= capacity) {
			assert(count == 1 && result == -ENOENT);
			return -ENOENT;
		}
		assert(!result && block + count <= capacity);
		for (unsigned i = 0; i < count; i++) {
			struct rpmb_packet frame;

			memcpy(&frame, data[i], sizeof(frame));
			assert(frame.data[0] == 0x51 + i && rpmb_get_u16(frame.block_count) == count);
		}
		return 0;
	}
#endif
	for (unsigned i = 0; i < count; i++) {
		struct ro_marker marker;

		memcpy(&marker, data[i], sizeof(marker));
		assert(rpmb_get_u16(marker.address) == block + i);
		if (marker.kind == RO_MISS) {
			assert(capacity && block >= capacity && count == 1);
			return -ENOENT;
		}
		assert(marker.kind == RO_DATA && block + i < (capacity ? capacity : MODEL_RPMB_BLOCKS));
	}
	return 0;
}

int ro_probe(uint16_t block)
{
	return ro_read_blocks(block, 1);
}

int ro_write_blocks(uint16_t block, unsigned count, bool commit)
{
	struct rpmb_packet write[MAX_PACKET_COUNT] = {};
	struct rpmb_packet result = { .req_resp = rpmb_u16(RPMB_REQ_RESULT_READ) };
	uint8_t data[sizeof(result)];

	assert(count && count <= MAX_PACKET_COUNT);
	for (unsigned i = 0; i < count; i++) {
		write[i].req_resp = rpmb_u16(RPMB_REQ_DATA_WRITE);
		write[i].address = rpmb_u16(block);
		write[i].block_count = rpmb_u16(count);
	}
	memset(data, 0xcc, sizeof(data));
	int rc = rpmb_send(&channel, write, count * sizeof(write[0]), &result, sizeof(result),
			   data, sizeof(data), commit, false);
	for (size_t i = 0; i < sizeof(data); i++)
		assert(data[i] == 0xcc);
	return rc;
}

int ro_require_write(void)
{
	return ro_write_blocks(0, 1, true);
}

struct request {
	struct storage_msg header;
	struct storage_rpmb_send_req transfer;
	struct rpmb_packet frame;
};

static int should_not_dispatch(void *ctx, const struct model_query *query, uint8_t *response)
{
	assert(0);
	return -EIO;
}

static void denied(const void *wire, size_t size)
{
	struct model_reply reply;

	memset(&reply, 0xaa, sizeof(reply));
	size_t n = shiba_storage_dispatch(wire, size, &reply, capacity, should_not_dispatch, NULL);
#ifdef SHIBA_ADAPTER_AUTH
	if (adapter) {
		struct model_reply actual;

		assert(test_ufs_exchange(&device, wire, size, &actual) == n);
		assert(!memcmp(&actual, &reply, sizeof(reply)));
	}
#endif
	if (size < sizeof(reply.header)) {
		assert(!n);
	} else {
		assert(n == sizeof(reply.header) && n == reply.header.size);
		assert(reply.header.result && (reply.header.cmd & STORAGE_RESP_BIT));
	}
	for (size_t i = 0; i < sizeof(reply.payload); i++)
		assert(!reply.payload[i]);
}

static int partial_reply(void *ctx, const struct model_query *query, uint8_t *response)
{
	assert(query->kind == RO_DATA && query->first == 4 && query->count == 1);
	memset(response, 0xaa, sizeof(struct model_frame));
	return *(int *)ctx;
}

static void check_wire(void)
{
	const struct request good = {
		.header = { .cmd = STORAGE_RPMB_SEND, .size = sizeof(struct request), .op_id = 7 },
		.transfer = { .write_size = sizeof(struct rpmb_packet),
			      .read_size = sizeof(struct rpmb_packet) },
		.frame = { .req_resp = rpmb_u16(RPMB_REQ_DATA_READ),
			   .block_count = rpmb_u16(1), .address = rpmb_u16(4) },
	};
	struct ro_reply reply;
	uint8_t raw[sizeof(good) + 2] = { 0 };

	memcpy(raw + 1, &good, sizeof(good));
	size_t n = ro_serve(raw + 1, sizeof(good), &reply, capacity);
	const uint8_t expected[sizeof(reply.payload)] = { RO_DATA, 0, 4 };

	assert(n == sizeof(reply.header) + sizeof(good.frame));
	assert(reply.header.op_id == 7 && !reply.header.result);
	assert(!memcmp(reply.payload, expected, sizeof(expected)));
	for (int result = -1; result <= 1024; result++) {
		struct model_reply out;

		if (result == 512)
			continue;
		n = shiba_storage_dispatch(&good, sizeof(good), &out, 32768, partial_reply, &result);
		assert(n == sizeof(out.header) && out.header.size == n && out.header.op_id == 7);
		assert(out.header.result == STORAGE_ERR_GENERIC);
		for (size_t i = 0; i < sizeof(out.payload); i++)
			assert(!out.payload[i]);
	}
	for (size_t n = 0; n < sizeof(good); n++)
		denied(raw + 1, n);
	denied(raw + 1, sizeof(good) + 1);
	/* Also present short frames whose outer length is consistent. */
	for (size_t n = sizeof(good.header); n < sizeof(raw); n++) {
		if (n == sizeof(good))
			continue;
		struct storage_msg header = good.header;
		header.size = n;
		memcpy(raw + 1, &header, sizeof(header));
		denied(raw + 1, n);
	}

	/* A well-sized ordinary OUT is insufficient evidence for a read. */
	for (unsigned op = 0; op <= UINT16_MAX; op++) {
		struct request r = good;
		r.frame.req_resp = rpmb_u16(op);
		if (op != RPMB_REQ_DATA_READ)
			denied(&r, sizeof(r));
	}
	for (unsigned cmd = 0; cmd <= STORAGE_READY_FOR_CLIENTS + 1; cmd++) {
		struct request r = good;
		r.header.cmd = cmd;
		if (cmd != STORAGE_RPMB_SEND)
			denied(&r, sizeof(r));
	}

#define REFUSE(field, value) do { struct request r = good; r.field = (value); \
				  denied(&r, sizeof(r)); } while (0)
	for (unsigned bit = 0; bit < 32; bit++)
		REFUSE(header.flags, 1u << bit);
	REFUSE(header.cmd, UINT32_MAX);
	REFUSE(header.result, STORAGE_ERR_GENERIC);
	REFUSE(header.__reserved, 1);
	REFUSE(header.size, UINT32_MAX);
	REFUSE(transfer.reliable_write_size, sizeof(good.frame));
	REFUSE(transfer.__reserved, 1);
	REFUSE(transfer.write_size, UINT32_MAX);
	REFUSE(transfer.read_size, 0);
	REFUSE(transfer.read_size, UINT32_MAX);
	REFUSE(transfer.read_size, 2 * sizeof(good.frame));
	REFUSE(frame.data[0], 1);
	REFUSE(frame.key_mac.byte[0], 1);
	REFUSE(frame.pad[0], 1);
	REFUSE(frame.result, rpmb_u16(1));
	REFUSE(frame.write_counter.byte[0], 1);
	REFUSE(frame.block_count, rpmb_u16(0));
	REFUSE(frame.block_count, rpmb_u16(MAX_PACKET_COUNT + 1));
	if (!capacity)
		REFUSE(frame.address, rpmb_u16(UINT16_MAX));
	struct request beyond = good;
	beyond.frame.address = rpmb_u16(UINT16_MAX);
	beyond.frame.pad[1] = 1;
	denied(&beyond, sizeof(beyond));
#undef REFUSE
}

static void test_counter(void)
{
	struct rpmb_packet counter = {
		.req_resp = rpmb_u16(RPMB_REQ_GET_COUNTER),
		.nonce.byte = { [0] = 0x12, [15] = 0x34 },
	};
	uint8_t data[sizeof(counter)];

	assert(!rpmb_send(&channel, NULL, 0, &counter, sizeof(counter), data,
			  sizeof(data), false, false));
#ifdef SHIBA_ADAPTER_AUTH
	if (adapter) {
		struct rpmb_packet frame;

		memcpy(&frame, data, sizeof(frame));
		assert(!test_verify_frames(data, 1, RPMB_RESP_GET_COUNTER, &counter.nonce, 0));
		assert(observed.counter == 1 && rpmb_get_u32(frame.write_counter) == 17);
		return;
	}
#endif
	assert(observed.counter == 1 && data[0] == RO_COUNTER);
}

#ifdef SHIBA_ADAPTER_AUTH
void ro_first_read(bool fail)
{
	uint64_t file = UINT64_MAX;
	unsigned blocks = UINT16_MAX + 1u;

	/* Only the request class was observed. Use a synthetic address. */
	ro_use_adapter(blocks, fail ? 1 : 0);
	device.first = true;
	ro_configure(blocks, 0);
	if (fail) {
		assert(ro_probe(4) == -EIO);
		assert(!observed.data && observed.refused == 1 && !observed.misses);
		check_ufs_session_end(1);
		return;
	}
	assert(!ro_probe(4) && observed.data == 1);
	check_wire();
	assert(ro_write_blocks(4, 1, false) == ERR_GENERIC);
	assert(ro_write_blocks(4, 2, true) == ERR_GENERIC);
	assert(ns_open_file(channel, "0", &file, true) < 0 && file == UINT64_MAX);
	assert(ns_open_file(channel, "alternate/0", &file, true) < 0 && file == UINT64_MAX);
	assert(ns_open_file(channel, "persist/0", &file, true) < 0 && file == UINT64_MAX);
	assert(ns_open_file(channel, "0/other", &file, true) < 0 && file == UINT64_MAX);
	assert(ns_open_file(channel, "alternate/0", &file, false) < 0 && file == UINT64_MAX);
	assert(observed.absent == 3 && observed.refused == 4);
	assert(!ro_probe(UINT16_MAX) && observed.data == 2 && !observed.misses);
	test_counter();
	check_ufs_session_end(3);
}
#endif

void ro_test_session(unsigned blocks)
{
	assert(blocks >= 2 && blocks <= UINT16_MAX + 1u);
	ro_configure(blocks, 0);
	test_counter();
	assert(!ro_read_blocks(blocks - 2, 2));
	assert(ro_read_blocks(blocks - 1, 2) == -EIO);
	assert(ro_write_blocks(2, 2, false) == ERR_GENERIC);
	assert(ro_require_write() == ERR_GENERIC);
	assert(!ro_probe(0) && observed.refused == 3);
}

void ro_test(void)
{
	uint64_t file = UINT64_MAX;

	test_counter();
	assert(!ro_probe(0) && !ro_read_blocks(MODEL_RPMB_BLOCKS - 2, 2));
	assert(ro_probe(MODEL_RPMB_BLOCKS) < 0 && ro_read_blocks(MODEL_RPMB_BLOCKS - 1, 2) < 0);
	assert(ro_require_write() == ERR_GENERIC && ro_write_blocks(0, 1, false) == ERR_GENERIC);
	assert(ro_write_blocks(2, 2, true) == ERR_GENERIC && ro_write_blocks(2, 2, false) == ERR_GENERIC);
	assert(ns_open_file(channel, "0", &file, true) < 0 && file == UINT64_MAX);
	assert(ns_open_file(channel, "alternate/0", &file, true) < 0 && file == UINT64_MAX);
	assert(ns_open_file(channel, "persist/0", &file, true) < 0 && file == UINT64_MAX);
	assert(observed.absent == 3);
	assert(ns_open_file(channel, "0/other", &file, true) < 0 && file == UINT64_MAX);
	assert(ns_open_file(channel, "alternate/00", &file, true) < 0 && file == UINT64_MAX);
	assert(ns_open_file(channel, "alternate/0", &file, false) < 0 && file == UINT64_MAX);
	assert(observed.absent == 3 && observed.refused == 9 && observed.data == 2);
	assert(!ro_probe(0));
	check_wire();
	ro_configure(32768, 0);
	check_wire();
	assert(!ro_probe(255) && !ro_probe(511) && !ro_read_blocks(32766, 2));
	assert(ro_probe(32768) == -ENOENT && ro_probe(UINT16_MAX) == -ENOENT);
	assert(ro_read_blocks(32767, 2) == -EIO && ro_probe(0) == 0);
	assert(!observed.counter && observed.data == 4 && observed.misses == 2 && observed.refused == 1);
	ro_configure(65536, 0);
	assert(!ro_read_blocks(UINT16_MAX - 1, 2) && !ro_probe(UINT16_MAX));
	assert(ro_read_blocks(UINT16_MAX, 2) == -EIO);
	assert(ro_require_write() == ERR_GENERIC && ro_write_blocks(0, 1, false) == ERR_GENERIC);
	assert(observed.data == 2 && !observed.misses && observed.refused == 3);
	ro_configure(0, 0);
	puts("Trusty read-only host proxy passed AOSP requests, refusals and frame checks");
}
