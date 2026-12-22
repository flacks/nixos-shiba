/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SHIBA_TEST_READONLY_H
#define SHIBA_TEST_READONLY_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "storage.h"
#include "frames.h"
#include "../../tools/shiba-storage-model.h"

/* Host test tags only. The remainder of each frame is zero. */
struct ro_marker {
	uint8_t kind;
	struct rpmb_u16 address;
};
struct ro_reply {
	struct storage_msg header;
	uint8_t payload[MAX_PACKET_COUNT * sizeof(struct rpmb_packet)];
};

/* A zero capacity selects the original bounded transport refusal control. */
size_t ro_serve(const void *request, size_t length, struct ro_reply *reply, unsigned capacity);

/* AOSP client used by the startup model. */
#define ERR_IO (-2)
struct ro_counts {
	unsigned counter, data, absent, refused, misses;
};
extern struct ro_counts observed;
void ro_use_simulator(void);
#ifdef SHIBA_QUEUE_CLIENT
void ro_use_queue(void);
void check_denied_probe(const void *body, size_t length);
void check_reader_query(const void *frame, size_t bytes, size_t response_bytes, bool miss);
void check_ufs_session_end(unsigned int expected);
#endif
void ro_test_session(unsigned blocks);
void ro_configure(unsigned capacity, unsigned fail_probe);
int ro_open(int handle, const char *name, uint64_t *file, bool create);
int ro_read_blocks(uint16_t block, unsigned count);
int ro_probe(uint16_t block);
int ro_write_blocks(uint16_t block, unsigned count, bool commit);
int ro_require_write(void);
int ro_clean_mount(uint32_t flags, unsigned blocks);
void ro_test_mounts(void);
void ro_test(void);

#endif
