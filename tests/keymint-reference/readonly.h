/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SHIBA_TEST_READONLY_H
#define SHIBA_TEST_READONLY_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "storage.h"
#include "frames.h"

/* Synthetic host service. No device handle, filesystem or transport backend. */
enum { MODEL_BLOCKS = 64 };
struct ro_reply {
	struct storage_msg header;
	uint8_t payload[MAX_PACKET_COUNT * sizeof(struct rpmb_packet)];
};

size_t ro_serve(const void *request, size_t length, struct ro_reply *reply);

/* In-process AOSP client used by the startup model. */
struct ro_counts {
	unsigned counter, data, absent, refused;
};
extern struct ro_counts observed;
int ro_open(int handle, const char *name, uint64_t *file, bool create);
int ro_probe(uint16_t block);
int ro_require_write(void);
int ro_clean_mount(uint32_t flags);
void ro_test_mounts(void);
void ro_test(void);

#endif
