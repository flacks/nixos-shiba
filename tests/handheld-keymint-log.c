// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
typedef uint8_t u8;

#define SZ_64K 65536U
#define is_power_of_2(n) ((n) && !((n) & ((n) - 1)))
#define READ_ONCE(x) (x)
#define memzero_explicit(p, n) memset((p), 0, (n))

#include "trusty-log.h"

static unsigned barriers;
static void rmb(void) { barriers++; }
#include "sample.h"

static void record(struct log_rb *log, const char *text)
{
	while (*text)
		log->data[log->alloc++ & (log->sz - 1)] = *text++;
	log->put = log->alloc;
}

int main(void)
{
	_Alignas(struct log_rb) unsigned char data[SZ_64K] = {};
	struct log_rb *log = (void *)data;
	struct log_reader r = {};

	for (unsigned n = 0; n <= SZ_64K; n++) {
		log->sz = n;
		assert(sample_log(&r, log) == (is_power_of_2(n) &&
			n <= SZ_64K - sizeof(*log) ? 0 : -EPROTO));
	}
	log->sz = 512;
	record(log, "KeyMint ready\nStora");
	assert(!sample_log(&r, log));
	assert(r.counts.lines == 1 && r.counts.keymint == 1 && !r.counts.storage);
	record(log, "ge: WAITing for RPMB proxy\nerror\n");
	assert(!sample_log(&r, log) && !sample_log(&r, log));
	assert(r.counts.lines == 3 && r.counts.keymint == 1 && r.counts.storage == 1);
	assert(r.counts.rpmb == 1 && r.counts.proxy == 1 && r.counts.wait == 1);
	assert(r.counts.storage_wait == 1 && r.counts.failure == 1 && !r.counts.panic);

	for (unsigned n = 0; n < 512; n++) {
		r = (struct log_reader){ .cursor = UINT32_MAX - n };
		log->put = log->alloc = r.cursor;
		record(log, "secure_deletion: timeout\nPANIC\n");
		assert(!sample_log(&r, log) && r.counts.lines == 2);
		assert(r.counts.storage_wait == 1 && r.counts.panic == 1 && !r.counts.overrun);
	}

	/* Pending writes that lap the reader invalidate even a complete line. */
	record(log, "RPMB\n");
	log->alloc += 512;
	assert(!sample_log(&r, log));
	assert(r.counts.overrun == 1 && !r.counts.rpmb);
	log->put = log->alloc;
	record(log, "corrupt\n");
	assert(!sample_log(&r, log) && r.counts.overrun == 2);
	record(log, "tail\nkeymaster\n");
	assert(!sample_log(&r, log) && r.counts.keymint == 1);
	for (int i = 0; i < 400; i++)
		record(log, "a");
	assert(!sample_log(&r, log));
	record(log, "storage wait\nok\n");
	assert(!sample_log(&r, log));
	assert(r.counts.long_lines == 1 && r.counts.storage_wait == 1);
	assert(r.counts.lines == 4 && barriers);
	puts("Trusty log counts, malformed sizes, partial lines, 512 wraps and overwrite cases passed");
}
