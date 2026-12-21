// SPDX-License-Identifier: GPL-2.0-only
/* In-process transport for the pinned AOSP request and response handlers. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <sys/uio.h>

#include "readonly.h"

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

	size_t n = ro_serve(wire, size, &reply);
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
		assert(bytes);
		memcpy(rx[1].iov_base, reply.payload, bytes);
		if (reply.payload[0] == 0xff)
			observed.counter++;
		else
			observed.data++;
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
	for (size_t i = 0; i < MAX_PACKET_COUNT; i++)
		for (size_t j = 0; j < sizeof(req); j++)
			assert(data[i][j] == (!rc && i < count ? block + i : 0xcc));
	return rc;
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

static void denied(const void *wire, size_t size)
{
	struct ro_reply reply;

	memset(&reply, 0xaa, sizeof(reply));
	size_t n = ro_serve(wire, size, &reply);
	if (size < sizeof(reply.header)) {
		assert(!n);
	} else {
		assert(n == sizeof(reply.header) && n == reply.header.size);
		assert(reply.header.result && (reply.header.cmd & STORAGE_RESP_BIT));
	}
	for (size_t i = 0; i < sizeof(reply.payload); i++)
		assert(!reply.payload[i]);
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
	assert(ro_serve(raw + 1, sizeof(good), &reply) == sizeof(reply.header) + sizeof(good.frame));
	assert(reply.header.op_id == 7 && !reply.header.result && reply.payload[0] == 4);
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
	REFUSE(frame.address, rpmb_u16(UINT16_MAX));
#undef REFUSE
}

void ro_test(void)
{
	struct rpmb_packet counter = { .req_resp = rpmb_u16(RPMB_REQ_GET_COUNTER) };
	uint8_t data[sizeof(counter)];
	uint64_t file = UINT64_MAX;

	assert(!rpmb_send(&channel, NULL, 0, &counter, sizeof(counter), data,
			  sizeof(data), false, false));
	assert(observed.counter == 1 && data[0] == 0xff);
	assert(!ro_probe(0) && !ro_read_blocks(MODEL_RPMB_BLOCKS - 2, 2));
	assert(ro_probe(MODEL_RPMB_BLOCKS) < 0 && ro_read_blocks(MODEL_RPMB_BLOCKS - 1, 2) < 0);
	assert(ro_require_write() == ERR_GENERIC && ro_write_blocks(0, 1, false) == ERR_GENERIC);
	assert(ro_write_blocks(2, 2, true) == ERR_GENERIC && ro_write_blocks(2, 2, false) == ERR_GENERIC);
	assert(ns_open_file(channel, "0", &file, true) < 0 && file == UINT64_MAX);
	assert(ns_open_file(channel, "persist/0", &file, true) < 0 && file == UINT64_MAX);
	assert(ns_open_file(channel, "0/other", &file, true) < 0 && file == UINT64_MAX);
	assert(observed.absent == 2 && observed.refused == 7 && observed.data == 2);
	assert(!ro_probe(0));
	check_wire();
	puts("Trusty read-only host proxy passed AOSP requests, refusals and frame checks");
}
