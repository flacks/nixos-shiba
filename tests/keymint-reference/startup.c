// SPDX-License-Identifier: GPL-2.0-only
/* Model early mounts and record port registration. No devices, keys or Trusty IPC. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "declarations.h"
#include "readonly.h"
#include "adapter-test.h"

#define HAS_RPMB 1
#define RPMB_BUF_SIZE sizeof(((struct rpmb_packet *)0)->data)
#define SS_DBG_IO(...) ((void)0)
#define BLOCK_SIZE_RPMB_BLOCKS RPMB_PER_BLOCK
#define BLOCK_COUNT_RPMB (run.discover ? 0 : MODEL_BLOCKS + (run.fault == OVERSIZE))
#define BLOCK_COUNT_MAIN 64
#define INVALID_IPC_HANDLE (-1)
#define NO_ERROR 0
#define ERR_NOT_IMPLEMENTED (-2)
#define SS_ERR(...) ((void)0)

typedef int handle_t;
typedef int hwkey_session_t;
typedef uint64_t data_block_t;
struct key;
struct rpmb_key;
struct rpmb_state;

struct block_device {
	unsigned block_size, block_count;
	bool rpmb;
};
struct block_device_ns {
	struct block_device dev;
	int ipc_handle;
	uint64_t ns_handle;
};
struct block_device_rpmb { struct block_device dev; };
struct fs { bool active; };
struct block_device_tipc {
	int ipc_handle;
	struct rpmb_state *rpmb_state;
	struct block_device_ns dev_ns, dev_ns_tdp, dev_ns_nsp;
	struct block_device_rpmb dev_rpmb, dev_ns_rpmb, dev_ns_tdp_rpmb;
	struct fs tr_state_rpmb, tr_state_ns, tr_state_ns_tdp, tr_state_ns_nsp;
};

enum storage_filesystem_type {
	STORAGE_TP, STORAGE_TDEA, STORAGE_TD, STORAGE_TDP, STORAGE_NSP, STORAGE_FILESYSTEMS_COUNT,
};
struct tipc_hset { unsigned ports; };
struct client_port_context {
	struct fs *tr_state;
	enum storage_filesystem_type reqs;
};
struct storage_tipc_service {
	struct client_port_context fs_rpmb, fs_rpmb_boot, fs_ns, fs_tdp, fs_nsp;
};

enum backing { MISSING, SIZE_ERROR, EMPTY, READ_ERROR, PRESENT, READ_ONLY };
enum tp_fault { NO_FAULT, MOUNT_FAILURE, OVERSIZE, REQUIRE_WRITE };
static struct {
	enum backing backing;
	enum tp_fault fault;
	bool persist, missing_nsp, discover;
	unsigned opens, alternate_opens, probes, td_flags, td_mounts, persist_opens, nsp_opens;
	unsigned capacity, size_probes;
} run;

/* Only the read-only case sends the size probe through the host service.
 * Key setup and the filesystem remain outside the model.
 */
#define rpmb_init(...) 0
#define rpmb_key_init(...) 0
#define rpmb_uninit(...) ((void)0)
#define block_cache_dev_destroy(...) ((void)0)
#define block_device_tipc_init_dev_rpmb(d, state, base, count, user) do { \
	(d)->dev.rpmb = true; (d)->dev.block_count = (count); \
} while (0)
#define ns_close_file(...) ((void)0)
#define fs_destroy(fs) ((fs)->active = false)
#define FS_CHECK_NO_ERROR 0
#define fs_check(fs) FS_CHECK_NO_ERROR

/* Send every discovery probe through the pinned message client. */
static int rpmb_read(struct rpmb_state *state, void *buf, uint16_t block, unsigned count)
{
	run.size_probes++;
	assert(count == 1 && run.size_probes <= 32);
	if (run.discover && run.size_probes == 1)
		assert(block == UINT16_MAX);
	return run.backing == READ_ONLY ? ro_probe(block) : 0;
}

static void block_device_tipc_init_dev_ns(struct block_device_ns *d, int handle, bool user)
{
	d->ipc_handle = handle;
	d->dev.block_size = 4096;
}

static int ns_open_file(int handle, const char *name, uint64_t *out, bool create)
{
	assert(create);
	if (run.backing == READ_ONLY) {
		/* The first Shiba proxy has neither the primary nor the alternate
		 * data file. Early TDP must try its persistent file before either.
		 */
		if (USE_EARLY_TDP) {
			assert(!observed.absent && !strcmp(name, tdp_filename));
		} else if (!observed.absent) {
			assert(!strcmp(name, ns_filename));
		} else {
			assert(STORAGE_NS_ALTERNATE_SUPERBLOCK_ALLOWED && observed.absent == 1);
			assert(!strcmp(name, ns_alternate_filename));
		}
		return ro_open(handle, name, out, create);
	}
	if (!strcmp(name, ns_filename)) {
		run.opens++;
		*out = 1;
		return run.backing == MISSING ? -1 : 0;
	}
	if (!strcmp(name, ns_alternate_filename)) {
		assert(run.opens == 1 && run.backing == MISSING);
		run.alternate_opens++;
		return -1;
	}
	if (!strcmp(name, nsp_filename)) {
		run.nsp_opens++;
		*out = 3;
		return run.missing_nsp ? -1 : 0;
	}
	assert(!strcmp(name, tdp_filename));
	run.persist_opens++;
	*out = 2;
	return run.persist ? 0 : -1;
}

static int ns_get_max_size(int handle, int file, data_block_t *size)
{
	*size = 4096 * BLOCK_COUNT_MAIN;
	return file == 1 && run.backing == SIZE_ERROR ? -1 : 0;
}

static int ns_read_pos(int handle, int file, int pos, uint8_t *buf, size_t len)
{
	assert(file == 1 && !pos && len == 1);
	run.probes++;
	*buf = 0;
	return run.backing == EMPTY ? 0 : run.backing == READ_ERROR ? -1 : 1;
}

/* Model the selected superblock only for the normal read-only TP case. */
static int mount_request(struct fs *fs, const char *id, const struct block_device *super,
			 unsigned flags)
{
	bool nsp = !strcmp(id, file_system_id_nsp);
	assert(super->rpmb == !nsp);
	if (nsp) {
		assert(HAS_FS_NSP && flags == (FS_INIT_FLAGS_RECOVERY_CLEAR_ALLOWED |
					       FS_INIT_FLAGS_ALLOW_TAMPERING));
	} else if (!strcmp(id, file_system_id_td)) {
		run.td_mounts++;
		run.td_flags = flags;
	} else {
		assert(!flags);
		if (!strcmp(id, file_system_id_tp)) {
			unsigned blocks = run.capacity ? run.capacity / RPMB_PER_BLOCK : MODEL_BLOCKS;
			/* One reserved block plus two for each TD and dedicated TDP pair. */
			assert(super->block_count == blocks - (HAS_FS_TDP ? 5 : 3));
			if (run.fault == MOUNT_FAILURE)
				return -1;
			if (run.fault == REQUIRE_WRITE)
				return ro_require_write();
			if (run.backing == READ_ONLY && ro_clean_mount(flags, super->block_count))
				return -1;
		}
	}
	fs->active = true;
	return 0;
}

#define fs_init(fs, id, reqs, key, dev, super, mac, cp, flags) \
	(assert(!(mac)), mount_request(fs, id, super, flags))
#define storage_filesystem_type_reqs(type) (type)
#define port_name(type) (type)
#define client_create_port(hset, ctx, type) ((hset)->ports |= 1u << (type), 0)
#define ipc_port_destroy(...) ((void)0)
#include "reference.h"

static unsigned expected_absent(void)
{
	return !USE_EARLY_TDP && STORAGE_NS_ALTERNATE_SUPERBLOCK_ALLOWED ? 2 : 1;
}

static void check(enum backing backing, bool persist, enum tp_fault fault)
{
	struct block_device_tipc ctx = { 0 };
	struct storage_tipc_service service = { 0 };
	struct tipc_hset hset = { 0 };
	bool td = backing != MISSING && backing != SIZE_ERROR && backing != READ_ONLY;
	bool fail_tp = fault != NO_FAULT;
	bool early_failure = fail_tp || (USE_EARLY_TDP && !persist);
	bool need_persist = HAS_FS_TDP && (USE_EARLY_TDP || td);

	run = (typeof(run)){ .backing = backing, .persist = persist, .fault = fault };
	observed = (struct ro_counts){};
	int ret = block_device_tipc_init(&ctx, 1, NULL, NULL, 0);
	if (fault == OVERSIZE) {
		assert(ret < 0 && !ctx.tr_state_rpmb.active);
		assert(observed.refused == 1 && !observed.data && !observed.absent);
		return;
	}
	if (backing == READ_ONLY) {
		assert(observed.data == 1 && !observed.counter);
		assert(observed.absent == (fail_tp ? 0 : expected_absent()));
		assert(observed.refused == fail_tp);
	} else {
		assert(run.opens == !early_failure);
		assert(run.alternate_opens == (STORAGE_NS_ALTERNATE_SUPERBLOCK_ALLOWED &&
					       !early_failure && backing == MISSING));
		assert(run.persist_opens == (!fail_tp && need_persist));
	}
	assert(run.probes == (!early_failure && td));
	assert(run.td_mounts == run.probes);
	bool clear = run.td_mounts && (backing == EMPTY || backing == READ_ERROR);
	assert(run.td_flags == (clear ? FS_INIT_FLAGS_DO_CLEAR : FS_INIT_FLAGS_NONE));

	if (early_failure || backing == SIZE_ERROR || (need_persist && !persist)) {
		assert(ret < 0);
		assert(!ctx.tr_state_rpmb.active);
		return;
	}

	assert(!ret);
	assert(!storage_tipc_service_init(&service, &ctx, &hset));
	unsigned ports = (1u << STORAGE_TP) | (1u << STORAGE_TDEA);
	assert(service.fs_rpmb.tr_state == &ctx.tr_state_rpmb && ctx.tr_state_rpmb.active);
	assert(service.fs_rpmb_boot.tr_state == &ctx.tr_state_rpmb);
	if (td) {
		ports |= 1u << STORAGE_TD;
		assert(service.fs_ns.tr_state == &ctx.tr_state_ns && ctx.tr_state_ns.active);
	}
	if (!HAS_FS_TDP || need_persist) {
		ports |= 1u << STORAGE_TDP;
		struct fs *expected = HAS_FS_TDP ? &ctx.tr_state_ns_tdp : &ctx.tr_state_rpmb;
		assert(service.fs_tdp.tr_state == expected && expected->active);
		if (!HAS_FS_NSP) {
			ports |= 1u << STORAGE_NSP;
			assert(service.fs_nsp.tr_state == expected);
		}
	}
	if (HAS_FS_NSP && td) {
		ports |= 1u << STORAGE_NSP;
		assert(run.nsp_opens == 1 && ctx.tr_state_ns_nsp.active);
		assert(service.fs_nsp.tr_state == &ctx.tr_state_ns_nsp);
	} else {
		assert(!run.nsp_opens);
	}
	assert(hset.ports == ports);
	block_device_tipc_destroy(&ctx);
	assert(!ctx.tr_state_rpmb.active && !ctx.tr_state_ns.active &&
	       !ctx.tr_state_ns_tdp.active && !ctx.tr_state_ns_nsp.active);
}

/* Count one-frame probes only. No counter reads or filesystem traffic.
 * Check the full nonempty address space against the pinned search.
 */
static void probe_counts(void)
{
	unsigned histogram[33] = {};

	for (unsigned capacity = 1; capacity <= UINT16_MAX + 1u; capacity++) {
		run = (typeof(run)){ .backing = READ_ONLY, .discover = true };
		ro_configure(capacity, 0);
		assert(rpmb_search_size(NULL, 0) == capacity);
		assert(run.size_probes && run.size_probes < sizeof(histogram) / sizeof(*histogram));
		assert(observed.data + observed.misses == run.size_probes && !observed.refused);
		histogram[run.size_probes]++;
		if (capacity < UINT16_MAX + 1u)
			assert(observed.misses && run.size_probes >= 3);
	}
	/* Eleven probes, for example, cannot identify a unique capacity. */
	assert(histogram[1] == 1 && !histogram[2] && histogram[3] == 1);
	assert(histogram[4] == 1 && histogram[11] == 34);
	ro_configure(0, 0);
	puts("Trusty storage size search through the read-only proxy passed all 65536 nonempty capacities");
}

struct discovery {
	const char *name;
	unsigned capacity, probes, misses, fail_at;
};

static const struct discovery scenarios[] = {
	{ "bounded", 0, 1, 0, 0 },
	{ "small", MODEL_RPMB_BLOCKS, 11, 10, 0 },
	{ "four", 16384, 4, 3, 0 },
	{ "three", 32768, 3, 2, 0 },
	{ "one", UINT16_MAX + 1u, 1, 0, 0 },
	{ "io-only", UINT16_MAX + 1u, 1, 0, 1 },
	{ "io-first", 32768, 1, 0, 1 },
	{ "io-after-miss", 32768, 2, 1, 2 },
	{ "io-after-hit", 32768, 3, 1, 3 },
};

static bool discover_size(const struct discovery *scenario)
{
	struct block_device_tipc ctx = {};
	struct storage_tipc_service service = {};
	struct tipc_hset hset = {};
	unsigned capacity = scenario->capacity;

	run = (typeof(run)){ .backing = READ_ONLY, .discover = true, .capacity = capacity };
	ro_configure(capacity, scenario->fail_at);
	int ret = block_device_tipc_init(&ctx, 1, NULL, NULL, 0);
	assert(!observed.counter && observed.data + observed.misses + observed.refused == run.size_probes);
	assert(run.size_probes == scenario->probes && observed.misses == scenario->misses);
	if (!capacity || scenario->fail_at || !strcmp(scenario->name, "queue")) {
		/* A transport error stops the search, even after a device miss. */
		assert(observed.refused == 1 && !observed.absent);
		assert(ret < 0 && !ctx.tr_state_rpmb.active && !ctx.dev_rpmb.dev.rpmb);
	} else {
		assert(!observed.refused && observed.absent == expected_absent());
		assert((ret < 0) == USE_EARLY_TDP);
	}
	if (!ret) {
		assert(!storage_tipc_service_init(&service, &ctx, &hset));
		assert(hset.ports == ((1u << STORAGE_TP) | (1u << STORAGE_TDEA)));
		assert(service.fs_rpmb.tr_state == &ctx.tr_state_rpmb && ctx.tr_state_rpmb.active);
		block_device_tipc_destroy(&ctx);
	} else
		assert(ret < 0 && !ctx.tr_state_rpmb.active);
	ro_configure(0, 0);
	return hset.ports & (1u << STORAGE_TP);
}

static void missing_nsp(void)
{
	struct block_device_tipc ctx = {};

	run = (typeof(run)){ .backing = PRESENT, .persist = true, .missing_nsp = true };
	assert(block_device_tipc_init(&ctx, 1, NULL, NULL, 0) < 0);
	assert(run.nsp_opens == 1 && run.persist_opens == 1 && run.td_mounts == 1);
	assert(!ctx.tr_state_rpmb.active && !ctx.tr_state_ns.active &&
	       !ctx.tr_state_ns_tdp.active && !ctx.tr_state_ns_nsp.active);
}

int main(int argc, char **argv)
{
	/* The provider test consumes just the measured TP registration bit. */
	if (argc != 1) {
		bool external = argc == 3 && !strcmp(argv[1], "--simulate");
		bool direct = false;
#ifdef SHIBA_ADAPTER_AUTH
		direct = argc == 3 && !strcmp(argv[1], "--ufs-adapter");
		if (direct && (!strcmp(argv[2], "first-read") || !strcmp(argv[2], "first-underflow"))) {
			ro_first_read(!strcmp(argv[2], "first-underflow"));
			return 0;
		}
#endif
		assert(HAS_FS_NSP && (argc == 2 || external || direct));
#ifdef SHIBA_QUEUE_CLIENT
		if (!external && !strcmp(argv[1], "queue")) {
			const struct discovery denied = { "queue", 32768, 1, 0, 0 };

			ro_use_queue();
			assert(!discover_size(&denied));
			puts("unavailable");
			return 0;
		}
#endif
		if (external)
			ro_use_simulator();
		for (size_t i = 0; i < sizeof(scenarios) / sizeof(*scenarios); i++) {
			if (!strcmp(argv[argc - 1], scenarios[i].name)) {
#ifdef SHIBA_ADAPTER_AUTH
				if (direct)
					ro_use_adapter(scenarios[i].capacity, scenarios[i].fail_at);
#endif
				bool ready = discover_size(&scenarios[i]);

				if ((external || direct) && ready)
					ro_test_session(scenarios[i].capacity);
#ifdef SHIBA_QUEUE_CLIENT
				if (external || direct) {
					/* A failed socket reply never reaches the mirror.
					 * A UFS failure consumes the attempt on the device.
					 */
					unsigned int n = scenarios[i].probes - (external && scenarios[i].fail_at);
					check_ufs_session_end(n + (ready ? 3 : 0));
				}
#endif
				puts(ready ? "TP" : "unavailable");
				return 0;
			}
		}
		return 1;
	}
	if (!HAS_FS_TDP) {
		ro_test();
		ro_test_mounts();
	}
	for (int i = MISSING; i <= PRESENT; i++)
		for (int persist = 0; persist <= 1; persist++)
			for (int fail = NO_FAULT; fail <= MOUNT_FAILURE; fail++)
				check(i, persist, fail);
	printf("Trusty storage dedicated TDP=%d early TDP=%d NSP=%d alternate=%d passed 20 synthetic cases\n",
	       HAS_FS_TDP, USE_EARLY_TDP, HAS_FS_NSP, STORAGE_NS_ALTERNATE_SUPERBLOCK_ALLOWED);
	if (HAS_FS_NSP) {
		missing_nsp();
		if (!USE_EARLY_TDP && STORAGE_NS_ALTERNATE_SUPERBLOCK_ALLOWED)
			probe_counts();
		for (size_t i = 0; i < sizeof(scenarios) / sizeof(*scenarios); i++) {
			const struct discovery *s = &scenarios[i];
			bool ready = discover_size(s);

			printf("Trusty storage discovery early TDP=%d capacity=%u probes=%u "
			       "misses=%u fault=%u ports=%s\n", USE_EARLY_TDP, s->capacity,
			       s->probes, s->misses, s->fail_at, ready ? "TP,TDEA" : "none");
		}
	}
	check(READ_ONLY, false, NO_FAULT);
	check(READ_ONLY, false, OVERSIZE);
	check(READ_ONLY, false, REQUIRE_WRITE);
	printf("Trusty read-only startup dedicated TDP=%d early TDP=%d NSP=%d passed probe, oversize and required-write cases\n",
	       HAS_FS_TDP, USE_EARLY_TDP, HAS_FS_NSP);
	return 0;
}
