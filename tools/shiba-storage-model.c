// SPDX-License-Identifier: GPL-2.0-only
/* Synthetic storage only. No forwarding of arbitrary outbound frames. */
#include <string.h>
#include "shiba-storage-model.h"

_Static_assert(__BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__, "little-endian storage IPC");
_Static_assert(sizeof(struct model_header) == 24, "storage wire header");
_Static_assert(sizeof(struct model_transfer) == 16, "transfer header");
_Static_assert(sizeof(struct model_frame) == 512, "RPMB frame");

static unsigned absent_file(const uint8_t *body, size_t n)
{
	uint32_t flags;

	if (n < sizeof(flags))
		return MODEL_INVALID;
	memcpy(&flags, body, sizeof(flags));
	body += sizeof(flags);
	n -= sizeof(flags);
	if (flags == MODEL_CREATE &&
	    ((n == sizeof("0") - 1 && !memcmp(body, "0", n)) ||
	     (n == sizeof("alternate/0") - 1 && !memcmp(body, "alternate/0", n)) ||
	     (n == sizeof("persist/0") - 1 && !memcmp(body, "persist/0", n))))
		return MODEL_ABSENT;
	return MODEL_DENIED;
}

static unsigned be16(const uint8_t field[2])
{
	return ((unsigned)field[0] << 8) | field[1];
}

struct query {
	enum ro_kind kind;
	unsigned first, count;
};

static unsigned decode(const uint8_t *body, size_t n, struct query *query)
{
	struct model_transfer transfer;
	struct model_frame frame, expected = { 0 };

	if (n < sizeof(transfer))
		return MODEL_INVALID;
	memcpy(&transfer, body, sizeof(transfer));
	if (transfer.reliable_write_size)
		return MODEL_DENIED;
	if (transfer.reserved || transfer.write_size != sizeof(frame) ||
	    n != sizeof(transfer) + sizeof(frame))
		return MODEL_INVALID;
	memcpy(&frame, body + sizeof(transfer), sizeof(frame));

	/* Require the complete shape sent by the pinned UFS client. */
	memcpy(expected.nonce, frame.nonce, sizeof(frame.nonce));
	memcpy(expected.operation, frame.operation, sizeof(frame.operation));
	switch (be16(frame.operation)) {
	case MODEL_COUNTER:
		*query = (struct query){ RO_COUNTER, 0, 1 };
		break;
	case MODEL_READ:
		*query = (struct query){ RO_DATA, be16(frame.address), be16(frame.count) };
		if (!query->count || query->count > 2 || query->first + query->count > 65536u)
			return MODEL_INVALID;
		memcpy(expected.address, frame.address, sizeof(frame.address));
		memcpy(expected.count, frame.count, sizeof(frame.count));
		break;
	default:
		return MODEL_DENIED;
	}
	if (transfer.read_size != query->count * sizeof(frame) ||
	    memcmp(&frame, &expected, sizeof(frame)))
		return MODEL_INVALID;
	return MODEL_OK;
}

static unsigned simulate(struct query query, struct model_reply *reply, unsigned capacity)
{
	unsigned limit = capacity ? capacity : MODEL_RPMB_BLOCKS;

	if (limit > 65536u)
		return MODEL_INVALID;
	if (query.first + query.count > limit) {
		/* Only a one-block probe can report a synthetic device miss.
		 * A pair crossing the end must fail without partial data.
		 */
		if (!capacity || query.count != 1)
			return MODEL_INVALID;
		query.kind = RO_MISS;
	}
	for (unsigned i = 0; i < query.count; i++) {
		uint8_t *tag = reply->payload + i * sizeof(struct model_frame);

		tag[0] = query.kind;
		tag[1] = (query.first + i) >> 8;
		tag[2] = query.first + i;
	}
	reply->header.size += query.count * sizeof(struct model_frame);
	return MODEL_OK;
}

size_t shiba_storage_model(const void *request, size_t length, struct model_reply *reply,
			   unsigned capacity)
{
	struct model_header msg;
	struct query query;

	*reply = (struct model_reply){ 0 };
	if (length < sizeof(msg))
		return 0;
	memcpy(&msg, request, sizeof(msg));
	reply->header.cmd = msg.cmd | MODEL_RESPONSE;
	reply->header.op_id = msg.op_id;
	reply->header.size = sizeof(msg);
	const uint8_t *body = (const uint8_t *)request + sizeof(msg);
	size_t n = length - sizeof(msg);

	if (msg.size != length || msg.reserved || msg.result || (msg.cmd & MODEL_RESPONSE))
		reply->header.result = MODEL_INVALID;
	else if (msg.flags)
		reply->header.result = MODEL_DENIED;
	else if (msg.cmd == MODEL_OPEN)
		reply->header.result = absent_file(body, n);
	else if (msg.cmd == MODEL_SEND) {
		reply->header.result = decode(body, n, &query);
		if (reply->header.result == MODEL_OK)
			reply->header.result = simulate(query, reply, capacity);
	} else
		reply->header.result = MODEL_DENIED;
	return reply->header.size;
}
