// SPDX-License-Identifier: GPL-2.0-only
/* Single-threaded SLUB fixtures for wlan-skb-path.py. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef unsigned int gfp_t, kmalloc_token_t;
typedef unsigned long long u64, atomic64_t;
typedef void kmem_buckets;
struct file;
struct inode;
struct task_struct { int refs; };
struct sk_buff { bool pfmemalloc; };
struct sheaf { unsigned size; void *objects[1]; };
struct slub_percpu_sheaves { struct sheaf *main; };
struct kmem_cache { struct slub_percpu_sheaves *cpu_sheaves; };
struct slab { struct kmem_cache *slab_cache; };

#define SZ_2K 2048
static _Alignas(SZ_2K) char direct[SZ_2K], refill[SZ_2K], slow[SZ_2K];
static struct sheaf main_sheaf, spare;
static struct slub_percpu_sheaves pcs = { &main_sheaf }, other_cpu = { &spare };
static struct kmem_cache cache = { &pcs }, wrong_cache;
static struct slab page = { &cache };
static struct task_struct owner, other, *current = &owner;
static bool busy, reject, irq, invalid, nonslab, warned;
static void *sample, *fallback = slow;

#define __fastpath_inline inline
#define unlikely(v) (v)
#define likely(v) (v)
#define IS_ENABLED(option) 0
#define NUMA_NO_NODE (-1)
#define numa_mem_id() 0
#define page_to_nid(page) 0
#define stat(s, event) ((void)0)
#define local_trylock(lock) (!busy)
#define local_unlock(lock) ((void)0)
#define this_cpu_ptr(p) (p)
#define __pcs_replace_empty_main(s, p, gfp, flags) (spare.size ? &other_cpu : NULL)
#define slab_pre_alloc_hook(s, flags) (s)
#define kfence_alloc(s, size, flags) sample
#define apply_strict_numa_policy(node) (node)
#define ___slab_alloc(s, flags, node, ac) fallback
#define maybe_wipe_obj_freeptr(s, ptr) ((void)0)
#define slab_post_alloc_hook(s, flags, n, ptr, ac) do { if (reject) *(ptr) = NULL; } while (0)
#define SLAB_ALLOC_DEFAULT 0
#define KMALLOC_MAX_CACHE_SIZE 8192
#define __kmalloc_large_node_noprof(size, flags, node) NULL
#define ZERO_SIZE_PTR NULL
#define kasan_kmalloc(s, ptr, size, flags) (ptr)
#define trace_kmalloc(...) ((void)0)
#define IS_ALIGNED(v, n) ((v) % (n) == 0)
#define virt_addr_valid(ptr) (!invalid)
#define virt_to_slab(ptr) (assert(!invalid && (ptr) != direct + 1), nonslab ? NULL : &page)

static struct kmem_cache *kmalloc_slab(size_t n, void *b, gfp_t flags,
                                       kmalloc_token_t token, unsigned af)
{
    assert(n == SZ_2K && !b && flags == 3 && token == 7 && af == SLAB_ALLOC_DEFAULT);
    return &cache;
}

#define atomic64_inc(p) (++*(p))
#define atomic64_read(p) (*(p))
#define pr_err_once(msg) (warned = true)
#define in_task() (!irq)
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v, x) ((v) = (x))
#define DEFINE_SPINLOCK(name) bool name
#define spin_lock(p) do { assert(!*(p)); *(p) = true; } while (0)
#define spin_unlock(p) do { assert(*(p)); *(p) = false; } while (0)
#define get_task_struct(t) (++(t)->refs)
#define put_task_struct(t) (--(t)->refs)
#define scnprintf snprintf
#define __user
#define simple_read_from_buffer(dst, size, pos, buf, len) \
    (memcpy(dst, buf, len), *(pos) += (len), (len))

/* Supply a rounded size so the real kmalloc_reserve selects the call site. */
#define SKB_HEAD_ALIGN(n) (n)
#define SKB_SMALL_HEAD_CACHE_SIZE 512
#define KMALLOC_NOT_NORMAL_BITS 0
#define kmem_cache_alloc_node(...) NULL
#define kmalloc_size_roundup(n) (n)
#define alloc_hooks(call) (call)
#define __GFP_NOMEMALLOC 1
#define __GFP_NOWARN 2
#define _RET_IP_ 42
#define __kmalloc_token(n) 7
static char ordinary, reserve;
#define kmalloc_node_track_caller(...) (&ordinary)
#define kmalloc_pfmemalloc(...) (&reserve)

#include "production.h"

static void check(void *ptr, void *expected, enum shiba_path path)
{
    struct sk_buff skb = {0};
    unsigned size = SZ_2K;
    u64 before = shiba_all[path];

    main_sheaf = (struct sheaf){ !!ptr, {ptr} };
    assert(kmalloc_reserve(&size, 0, NUMA_NO_NODE, &skb) == expected);
    assert(skb.pfmemalloc == (expected == &reserve));
    assert(shiba_all[path] == before + 1);
}

int main(void)
{
    char buf[512] = {0};
    loff_t pos = 0;
    unsigned n = SZ_2K;
    struct sk_buff skb = {0};
    const struct slab_alloc_context plain = {0};

    /* Unrelated SLUB callers have no provenance output. */
    main_sheaf = (struct sheaf){ 1, {direct} };
    assert(slab_alloc_node(&cache, 0, NUMA_NO_NODE, &plain) == direct);
    assert(kmalloc_reserve(&n, 0, NUMA_NO_NODE, NULL) == &ordinary);
    n *= 2;
    assert(kmalloc_reserve(&n, 0, NUMA_NO_NODE, &skb) == &ordinary);
    check(direct, direct, SHIBA_DIRECT);
    assert(!shiba_path_open(NULL, NULL) && owner.refs == 1);
    check(direct, direct, SHIBA_DIRECT);
    spare = (struct sheaf){ 1, {refill} };
    check(NULL, refill, SHIBA_EMPTY);
    assert(!spare.size);
    check(NULL, slow, SHIBA_FALLBACK);
    busy = true;
    check(direct, slow, SHIBA_FALLBACK);
    assert(main_sheaf.size == 1);
    busy = false;
    sample = direct;
    check(NULL, direct, SHIBA_OTHER);
    sample = NULL;
    fallback = NULL;
    check(NULL, &reserve, SHIBA_MISS);
    reject = true;
    check(direct, &reserve, SHIBA_MISS);
    reject = false;

    assert(!warned);
    check(direct + 1, direct + 1, SHIBA_BAD);
    invalid = true;
    check(direct, direct, SHIBA_BAD);
    invalid = false;
    nonslab = true;
    check(direct, direct, SHIBA_BAD);
    nonslab = false;
    page.slab_cache = &wrong_cache;
    check(direct, direct, SHIBA_BAD);
    page.slab_cache = &cache;
    assert(warned);

    irq = true;
    check(direct, direct, SHIBA_DIRECT);
    irq = false;
    current = &other;
    check(direct, direct, SHIBA_DIRECT);
    assert(shiba_path_open(NULL, NULL) == -EBUSY);
    assert(shiba_path_read(NULL, buf, sizeof(buf), &pos) == -EPERM);
    current = &owner;
    assert(shiba_path_read(NULL, buf, 1, &pos) == -EINVAL && !pos);
    assert(shiba_path_read(NULL, buf, sizeof(buf), &pos) > 0);
    assert(!strcmp(buf, "all direct=4 empty=1 fallback=2 other=1 miss=2 bad=4\n"
                        "task direct=1 empty=1 fallback=2 other=1 miss=2 bad=4\n"));
    assert(!shiba_path_read(NULL, buf, sizeof(buf), &pos));
    current = &other;
    assert(!shiba_path_release(NULL, NULL) && !owner.refs);
    assert(!shiba_path_open(NULL, NULL) && other.refs == 1);
    for (int i = 0; i < SHIBA_PATHS; ++i)
        assert(!shiba_task[i]);
    assert(!shiba_path_release(NULL, NULL) && !other.refs);
    puts("Shiba skb paths, fallback, bad metadata and reader accounting passed");
    return 0;
}
