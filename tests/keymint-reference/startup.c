// SPDX-License-Identifier: GPL-2.0-only
/* Model early mounts and record port registration. No storage, keys or IPC. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "declarations.h"

#define HAS_RPMB 1
#define HAS_FS_NSP 0
#define BLOCK_SIZE_RPMB_BLOCKS 1
#define BLOCK_COUNT_RPMB 64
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

struct block_device {
	unsigned block_size, block_count;
	bool rpmb;
};
struct block_device_ns {
	struct block_device dev;
	int ipc_handle, ns_handle;
};
struct block_device_rpmb { struct block_device dev; };
struct fs { bool active; };
struct block_device_tipc {
	int ipc_handle;
	struct block_device_ns dev_ns, dev_ns_tdp;
	struct block_device_rpmb dev_rpmb, dev_ns_rpmb, dev_ns_tdp_rpmb;
	struct fs tr_state_rpmb, tr_state_ns, tr_state_ns_tdp;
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

enum backing { MISSING, SIZE_ERROR, EMPTY, READ_ERROR, PRESENT };
static struct {
	enum backing backing;
	bool persist, fail_tp;
	unsigned opens, probes, td_flags, td_mounts, persist_opens;
} run;

/* Only model the success or failure of TP initialization. No RPMB frames. */
#define rpmb_init(...) 0
#define rpmb_key_init(...) 0
#define rpmb_check(...) 0
#define rpmb_search_size(...) BLOCK_COUNT_RPMB
#define rpmb_uninit(...) ((void)0)
#define block_cache_dev_destroy(...) ((void)0)
#define block_device_tipc_init_dev_rpmb(d, ...) ((d)->dev.rpmb = true)
#define ns_close_file(...) ((void)0)
#define fs_destroy(fs) ((fs)->active = false)

static void block_device_tipc_init_dev_ns(struct block_device_ns *d, int handle, bool user)
{
	d->ipc_handle = handle;
	d->dev.block_size = 4096;
}

static int ns_open_file(int handle, const char *name, int *out, bool create)
{
	assert(create);
	if (!strcmp(name, ns_filename)) {
		run.opens++;
		*out = 1;
		return run.backing == MISSING ? -1 : 0;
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

/* Stop before the mount. Record what the real caller asks fs_init to do. */
static int mount_request(struct fs *fs, const char *id, const struct block_device *super,
			 unsigned flags)
{
	assert(super->rpmb);
	if (!strcmp(id, file_system_id_td)) {
		run.td_mounts++;
		run.td_flags = flags;
	} else {
		assert(!flags);
		if (!strcmp(id, file_system_id_tp) && run.fail_tp)
			return -1;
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

static void check(enum backing backing, bool persist, bool fail_tp)
{
	struct block_device_tipc ctx = { 0 };
	struct storage_tipc_service service = { 0 };
	struct tipc_hset hset = { 0 };
	bool td = backing != MISSING && backing != SIZE_ERROR;
	bool early_failure = fail_tp || (USE_EARLY_TDP && !persist);
	bool need_persist = HAS_FS_TDP && (USE_EARLY_TDP || td);

	run = (typeof(run)){ .backing = backing, .persist = persist, .fail_tp = fail_tp };
	int ret = block_device_tipc_init(&ctx, 1, NULL, NULL, 0);
	assert(run.opens == !early_failure);
	assert(run.persist_opens == (!fail_tp && need_persist));
	assert(run.probes == (!early_failure && td));
	assert(run.td_mounts == run.probes);
	bool clear = run.td_mounts && (backing == EMPTY || backing == READ_ERROR);
	assert(run.td_flags == (clear ? FS_INIT_FLAGS_DO_CLEAR : FS_INIT_FLAGS_NONE));

	if (early_failure || backing == SIZE_ERROR || (need_persist && !persist)) {
		assert(ret < 0);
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
		ports |= (1u << STORAGE_TDP) | (1u << STORAGE_NSP);
		struct fs *expected = HAS_FS_TDP ? &ctx.tr_state_ns_tdp : &ctx.tr_state_rpmb;
		assert(service.fs_tdp.tr_state == expected && expected->active);
	}
	assert(hset.ports == ports);
}

int main(void)
{
	for (int i = MISSING; i <= PRESENT; i++)
		for (int persist = 0; persist <= 1; persist++)
			for (int fail = 0; fail <= 1; fail++)
				check(i, persist, fail);
	printf("Trusty storage dedicated TDP=%d early TDP=%d passed 20 synthetic cases\n",
	       HAS_FS_TDP, USE_EARLY_TDP);
	return 0;
}
