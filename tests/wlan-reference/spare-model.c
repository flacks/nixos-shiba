// SPDX-License-Identifier: GPL-2.0-only
/* Single-threaded, local-lock-held fixtures for wlan-spare.py. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef unsigned long long u64;
typedef long long atomic64_t;
typedef int local_trylock_t;
struct file;
struct kmem_cache {
	unsigned int sheaf_capacity;
};

struct slab_sheaf {
	struct kmem_cache *cache;
	unsigned int size;
	void *objects[60];
};

static struct kmem_cache cache, other;
static struct slab_sheaf sheaf;
static _Alignas(16) unsigned char arena[64 * 16];
static const char *error;
static unsigned int error_size, error_index;

static bool virt_addr_valid(const void *p)
{
	return p == &sheaf || (uintptr_t)p - (uintptr_t)arena < sizeof(arena);
}

static ssize_t simple_read_from_buffer(char *dst, size_t count, loff_t *pos,
				       const char *src, size_t len)
{
	assert(!*pos && len <= count);
	memcpy(dst, src, len);
	*pos += len;
	return len;
}

#define __user
#define noinline __attribute__((noinline))
#define READ_ONCE(v) (v)
#define unlikely(v) (v)
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define IS_ALIGNED(v, n) ((v) % (n) == 0)
#define atomic64_read(p) (*(p))
#define atomic64_read_acquire(p) (*(p))
#define atomic64_add(n, p) (*(p) += (n))
#define atomic64_inc(p) (++*(p))
#define atomic64_inc_return_release(p) (++*(p))
#define scnprintf snprintf
/* Capture each call site invocation instead of suppressing later errors. */
#define printk_deferred_once(fmt, stage, size, index) do { \
	error = (stage); error_size = (size); error_index = (index); \
} while (0)

#include "production.h"

static struct slub_percpu_sheaves pcs;

static void setup(unsigned int count, unsigned int capacity)
{
	cache.sheaf_capacity = capacity;
	sheaf = (struct slab_sheaf){ .cache = &cache, .size = count };
	for (unsigned int i = 0; i < ARRAY_SIZE(sheaf.objects); ++i)
		sheaf.objects[i] = arena + 16 * i;
	pcs = (struct slub_percpu_sheaves){ .spare = &sheaf };
}

static void expect_error(const char *stage, unsigned int size, unsigned int index,
			 bool save, bool flush)
{
	atomic64_t saved = shiba_saved, checked = shiba_checked, bad = shiba_bad;
	atomic64_t flushed = shiba_flush, objects = shiba_objects;

	error = NULL;
	if (save)
		shiba_spare_save(&cache, &pcs);
	else
		shiba_spare_check(&cache, &pcs, flush);
	assert(!pcs.shadow.owner);
	assert(error && !strcmp(error, stage));
	assert(error_size == size && error_index == index);
	assert(shiba_bad == bad + 1 && shiba_saved == saved && shiba_checked == checked);
	assert(shiba_flush == flushed && shiba_objects == objects);
}

static void valid_cases(void)
{
	char buf[256] = {};
	loff_t pos = 0;

	/* Only a full spare being sent to bulk free counts as a flush. */
	setup(0, 12);
	shiba_spare_save(&cache, &pcs);
	shiba_spare_check(&cache, &pcs, false);
	setup(5, 12);
	shiba_spare_save(&cache, &pcs);
	sheaf.objects[5] = NULL; /* Unused tail of a returned prefill. */
	shiba_spare_check(&cache, &pcs, false);
	for (unsigned int i = 0; i < 2; ++i) {
		unsigned int n = i ? 60 : 12;

		setup(n, n);
		shiba_spare_save(&cache, &pcs);
		shiba_spare_check(&cache, &pcs, true);
		assert(!pcs.shadow.owner);
	}
	assert(shiba_spare_read(NULL, buf, 1, &pos) == -EINVAL && !pos);
	assert(shiba_spare_read(NULL, buf, sizeof(buf), &pos) > 0);
	assert(!strcmp(buf, "saved=4 checked=4 flush=2 objects=72 bad=0\n"));
	assert(!shiba_spare_read(NULL, buf, sizeof(buf), &pos));
}

static void invalid_installs(void)
{
	setup(12, 12);
	shiba_spare_save(&cache, &pcs);
	assert(pcs.shadow.owner == &sheaf);
	pcs.spare = NULL;
	expect_error("install-owner", 0, 0, true, false);
	pcs.spare = (struct slab_sheaf *)(uintptr_t)16;
	expect_error("install-owner", 0, 0, true, false);
	pcs.spare = (struct slab_sheaf *)(arena + 1);
	expect_error("install-owner", 0, 0, true, false);
	setup(12, 12);
	sheaf.cache = &other;
	expect_error("install-header", 12, 0, true, false);
	setup(13, 12);
	expect_error("install-header", 13, 0, true, false);
	setup(60, 61);
	expect_error("install-header", 60, 0, true, false);
	setup(60, 60);
	sheaf.objects[59] = NULL;
	expect_error("install-entry", 60, 59, true, false);
	sheaf.objects[59] = arena + 1;
	expect_error("install-entry", 60, 59, true, false);
	sheaf.objects[59] = arena + sizeof(arena);
	expect_error("install-entry", 60, 59, true, false);
	assert(!pcs.shadow.owner);
}

static void invalid_removals(void)
{
	setup(12, 12);
	expect_error("remove-owner", 0, 0, false, true);
	shiba_spare_save(&cache, &pcs);
	pcs.spare = (struct slab_sheaf *)(uintptr_t)16;
	expect_error("remove-owner", 0, 0, false, true);
	setup(12, 12);
	shiba_spare_save(&cache, &pcs);
	sheaf.cache = &other;
	expect_error("remove-header", 12, 0, false, false);
	setup(60, 60);
	shiba_spare_save(&cache, &pcs);
	sheaf.size = 59;
	expect_error("remove-header", 59, 0, false, false);
	setup(60, 60);
	shiba_spare_save(&cache, &pcs);
	sheaf.size = 61;
	expect_error("remove-header", 61, 0, false, false);
	setup(11, 12);
	shiba_spare_save(&cache, &pcs);
	expect_error("remove-header", 11, 0, false, true);

	/* Valid, aligned addresses still have to match their original slots. */
	for (unsigned int i = 0; i < 60; ++i) {
		setup(60, 60);
		shiba_spare_save(&cache, &pcs);
		sheaf.objects[i] = arena + 16 * 60;
		expect_error("remove-entry", 60, i, false, true);
		assert(!pcs.shadow.owner);
	}
}

int main(void)
{
	valid_cases();
	invalid_installs();
	invalid_removals();
	puts("Spare sheaf snapshots, prefix bounds, owner, header and all 60 slots passed.");
	return 0;
}
