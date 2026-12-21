// SPDX-License-Identifier: GPL-2.0-only
/* Host-only storage proxy. The only data source is a fixed synthetic pattern.
 * No command forwarding, files, device nodes or authenticated RPMB responses.
 */
#include <string.h>
#include "readonly.h"

_Static_assert(sizeof(struct storage_msg) == 24, "storage wire header");
_Static_assert(sizeof(struct storage_rpmb_send_req) == 16, "RPMB transfer header");
_Static_assert(sizeof(struct rpmb_packet) == 512, "RPMB frame");
_Static_assert(offsetof(struct ro_reply, payload) == sizeof(struct storage_msg), "reply padding");

static enum storage_err absent_file(const uint8_t *body, size_t n)
{
	struct storage_file_open_req open;

	if (n < sizeof(open))
		return STORAGE_ERR_NOT_VALID;
	memcpy(&open, body, sizeof(open));
	body += sizeof(open);
	n -= sizeof(open);
	/* Only the two missing-file probes used by the early startup fixture. */
	if (open.flags == STORAGE_FILE_OPEN_CREATE &&
	    ((n == sizeof("0") - 1 && !memcmp(body, "0", n)) ||
	     (n == sizeof("persist/0") - 1 && !memcmp(body, "persist/0", n))))
		return STORAGE_ERR_NOT_FOUND;
	return STORAGE_ERR_ACCESS;
}

static enum storage_err read_request(const uint8_t *body, size_t n, struct ro_reply *reply)
{
	struct storage_rpmb_send_req transfer;
	struct rpmb_packet frame;

	if (n < sizeof(transfer))
		return STORAGE_ERR_NOT_VALID;
	memcpy(&transfer, body, sizeof(transfer));
	if (transfer.reliable_write_size)
		return STORAGE_ERR_ACCESS;
	if (transfer.__reserved || transfer.write_size != sizeof(frame) ||
	    n != sizeof(transfer) + sizeof(frame))
		return STORAGE_ERR_NOT_VALID;
	memcpy(&frame, body + sizeof(transfer), sizeof(frame));

	/* Compare against the complete request shape sent by the pinned UFS
	 * client. The nonce is opaque. Never treat an arbitrary OUT as a read.
	 */
	struct rpmb_packet expected = { .nonce = frame.nonce, .req_resp = frame.req_resp };
	unsigned first = 0xff, count = 1;

	switch (rpmb_get_u16(frame.req_resp)) {
	case RPMB_REQ_GET_COUNTER:
		break;
	case RPMB_REQ_DATA_READ:
		first = rpmb_get_u16(frame.address);
		count = rpmb_get_u16(frame.block_count);
		if (!count || count > MAX_PACKET_COUNT || first >= MODEL_RPMB_BLOCKS ||
		    count > MODEL_RPMB_BLOCKS - first)
			return STORAGE_ERR_NOT_VALID;
		expected.address = frame.address;
		expected.block_count = frame.block_count;
		break;
	default:
		return STORAGE_ERR_ACCESS;
	}
	if (transfer.read_size != count * sizeof(frame) || memcmp(&frame, &expected, sizeof(frame)))
		return STORAGE_ERR_NOT_VALID;

	/* Opaque markers for the transport tests only. */
	for (unsigned i = 0; i < count; i++)
		memset(reply->payload + i * sizeof(frame), first + i, sizeof(frame));
	reply->header.size += transfer.read_size;
	return STORAGE_NO_ERROR;
}

size_t ro_serve(const void *request, size_t length, struct ro_reply *reply)
{
	struct storage_msg msg;

	*reply = (struct ro_reply){};
	if (length < sizeof(msg))
		return 0;
	memcpy(&msg, request, sizeof(msg));
	reply->header.cmd = msg.cmd | STORAGE_RESP_BIT;
	reply->header.op_id = msg.op_id;
	reply->header.size = sizeof(msg);
	const uint8_t *body = (const uint8_t *)request + sizeof(msg);
	size_t n = length - sizeof(msg);

	if (msg.size != length || msg.__reserved || msg.result || (msg.cmd & STORAGE_RESP_BIT))
		reply->header.result = STORAGE_ERR_NOT_VALID;
	else if (msg.flags)
		reply->header.result = STORAGE_ERR_ACCESS;
	else if (msg.cmd == STORAGE_FILE_OPEN)
		reply->header.result = absent_file(body, n);
	else if (msg.cmd == STORAGE_RPMB_SEND)
		reply->header.result = read_request(body, n, reply);
	else
		reply->header.result = STORAGE_ERR_ACCESS;
	return reply->header.size;
}
