/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SHIBA_STORAGE_MODEL_H
#define SHIBA_STORAGE_MODEL_H

#include <stddef.h>
#include <stdint.h>

/* Little-endian storage IPC subset. The reference build checks this layout
 * against AOSP. Frame fields inside the payload use big-endian byte order.
 */
struct model_header {
	uint32_t cmd, op_id, flags, size, result, reserved;
};
struct model_transfer {
	uint32_t reliable_write_size, write_size, read_size, reserved;
};
struct model_frame {
	uint8_t prefix[484], nonce[16], counter[4], address[2], count[2], result[2], operation[2];
};
struct model_reply {
	struct model_header header;
	uint8_t payload[2 * sizeof(struct model_frame)];
};

/* Test tags, never authenticated responses. */
enum ro_kind { RO_COUNTER = 1, RO_DATA, RO_MISS };
enum {
	MODEL_OPEN = 4, MODEL_SEND = 16, MODEL_RESPONSE = 1, MODEL_CREATE = 1,
	MODEL_COUNTER = 2, MODEL_READ = 4,
	MODEL_OK = 0, MODEL_IO = 1, MODEL_INVALID = 2, MODEL_DENIED = 4, MODEL_ABSENT = 5,
	MODEL_BLOCKS = 64, RPMB_PER_BLOCK = 2, MODEL_RPMB_BLOCKS = MODEL_BLOCKS * RPMB_PER_BLOCK,
};

/* Only the validated read fields reach the simulated device. Count is
 * the expected number of response frames, including one for a counter.
 */
struct model_query {
	enum ro_kind kind;
	unsigned first, count;
	uint8_t nonce[16];
};
typedef int model_read_fn(void *ctx, const struct model_query *query, uint8_t *response);
size_t shiba_storage_dispatch(const void *request, size_t length, struct model_reply *reply,
			      unsigned capacity, model_read_fn *read, void *ctx);

/* A zero capacity selects the bounded refusal control in the host tests. */
size_t shiba_storage_model(const void *request, size_t length, struct model_reply *reply,
			   unsigned capacity);

#endif
