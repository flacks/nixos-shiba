/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SHIBA_ADAPTER_TEST_H
#define SHIBA_ADAPTER_TEST_H

#include "../../tools/shiba-storage-model.h"

/* The virtual device and reference client share a fixed test key. */
struct adapter_test {
	unsigned int capacity, fail_at;
	void (*seal)(void *frames, size_t count);
};
model_read_fn test_ufs_read;
void test_seal_frames(void *frames, size_t count);
int test_verify_frames(const void *frames, size_t count, uint16_t type,
		       const void *nonce, uint16_t address);
void ro_use_adapter(unsigned int capacity, unsigned int fail_at);

#endif
