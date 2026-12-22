// SPDX-License-Identifier: GPL-2.0-only
/* Check the standalone model's wire layout against the pinned AOSP headers. */
#include <string.h>
#include "readonly.h"

#define SAME(a, b) _Static_assert((unsigned)(a) == (unsigned)(b), #a " != " #b)
#define OFFSET(a, b, x, y) SAME(offsetof(struct a, x), offsetof(struct b, y))
#define HEADER(x, y) OFFSET(model_header, storage_msg, x, y)
#define TRANSFER(x, y) OFFSET(model_transfer, storage_rpmb_send_req, x, y)
#define FRAME(x, y) OFFSET(model_frame, rpmb_packet, x, y)

SAME(MODEL_OPEN, STORAGE_FILE_OPEN);
SAME(MODEL_SEND, STORAGE_RPMB_SEND);
SAME(MODEL_RESPONSE, STORAGE_RESP_BIT);
SAME(MODEL_CREATE, STORAGE_FILE_OPEN_CREATE);
SAME(MODEL_COUNTER, RPMB_REQ_GET_COUNTER);
SAME(MODEL_READ, RPMB_REQ_DATA_READ);
SAME(MODEL_OK, STORAGE_NO_ERROR);
SAME(MODEL_IO, STORAGE_ERR_GENERIC);
SAME(MODEL_INVALID, STORAGE_ERR_NOT_VALID);
SAME(MODEL_DENIED, STORAGE_ERR_ACCESS);
SAME(MODEL_ABSENT, STORAGE_ERR_NOT_FOUND);

SAME(sizeof(struct storage_file_open_req), sizeof(uint32_t));
SAME(sizeof(struct model_header), sizeof(struct storage_msg));
HEADER(cmd, cmd);
HEADER(op_id, op_id);
HEADER(flags, flags);
HEADER(size, size);
HEADER(result, result);
HEADER(reserved, __reserved);
SAME(sizeof(struct model_transfer), sizeof(struct storage_rpmb_send_req));
TRANSFER(reliable_write_size, reliable_write_size);
TRANSFER(write_size, write_size);
TRANSFER(read_size, read_size);
TRANSFER(reserved, __reserved);
SAME(sizeof(struct model_frame), sizeof(struct rpmb_packet));
FRAME(nonce, nonce);
FRAME(counter, write_counter);
FRAME(address, address);
FRAME(count, block_count);
FRAME(result, result);
FRAME(operation, req_resp);
SAME(sizeof(struct model_reply), sizeof(struct ro_reply));
OFFSET(model_reply, ro_reply, payload, payload);
SAME(sizeof(struct ro_marker), 3);

size_t ro_serve(const void *request, size_t length, struct ro_reply *reply, unsigned capacity)
{
	struct model_reply model;
	size_t size = shiba_storage_model(request, length, &model, capacity);

	memcpy(reply, &model, sizeof(model));
	return size;
}
