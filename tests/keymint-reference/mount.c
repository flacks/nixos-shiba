// SPDX-License-Identifier: GPL-2.0-only
/* Exercise fs_init_from_super after selection, before any transaction flush.
 * These are in-memory branch inputs, never a representation of disk bytes.
 */
#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "readonly.h"

typedef uint64_t data_block_t;
struct block_mac { unsigned id; };
struct mac { unsigned placeholder; };
struct block_tree { bool copy_on_write, allow_copy_on_write; };
struct block_set { struct block_tree block_tree; };
struct super_block_backup {
	unsigned flags;
	struct block_mac free, files, checkpoint;
};
struct super_block {
	unsigned flags, opt_flags, required_flags, fs_version, block_count;
	struct block_mac free, files, checkpoint;
	struct super_block_backup backup;
};
struct block_device {
	unsigned block_num_size, mac_size, block_count;
	bool tamper_detecting;
};

enum pending { NONE, INITIAL, CURRENT };
struct fs {
	const struct block_device *dev;
	struct block_tree files;
	struct block_set free;
	struct block_mac checkpoint;
	struct super_block_backup backup;
	unsigned reserved_count, super_block_version, block_num_size, mac_size;
	bool alternate_data, main_repaired, needs_full_scan, readable, writable;
	enum pending initial_super_block_tr;
	unsigned probes, roots, empty;
	bool probe_failure;
};

#define pr_init(...) ((void)0)
#define pr_err(...) ((void)0)
#define list_add_tail(...) ((void)0)
#define block_set_init(...) ((void)0)
#define block_set_deactivate(...) ((void)0)
#define fs_file_tree_init(...) ((void)0)
#define error_report_superblock_invalid(...) ((void)0)
#define fs_init_free_set(fs, set) ((fs)->empty++)

static bool block_probe(struct fs *fs, const struct block_mac *root, bool files)
{
	assert(root->id == (files ? 2 : 1));
	fs->probes++;
	return !fs->probe_failure;
}

static bool fs_set_roots(struct fs *fs, const struct block_mac *free_root,
			 const struct block_mac *files, const struct block_mac *checkpoint,
			 bool restore)
{
	/* block_probe checks the two roots before installation. */
	assert(fs->probes == 2 && !fs->probe_failure);
	assert(!restore || (checkpoint && checkpoint->id == 3));
	fs->roots++;
	return true;
}

/* These hooks record staging, not a completed storage operation. */
static bool write_initial_super_block(struct fs *fs)
{
	assert(fs->writable && !fs->initial_super_block_tr);
	fs->initial_super_block_tr = INITIAL;
	return true;
}

static void write_current_super_block(struct fs *fs, bool reinitialize)
{
	assert(!reinitialize && fs->writable && !fs->initial_super_block_tr);
	fs->initial_super_block_tr = CURRENT;
}

#include "mount-ops.h"

static const struct block_device device = {
	.block_count = MODEL_BLOCKS, .block_num_size = 2,
	.mac_size = sizeof(struct mac), .tamper_detecting = true,
};
static const struct super_block clean = {
	.block_count = MODEL_BLOCKS, .free.id = 1, .files.id = 2, .checkpoint.id = 3,
	.opt_flags = SUPER_BLOCK_OPT_FLAGS_HAS_FLAGS3 | SUPER_BLOCK_OPT_FLAGS_HAS_CHECKPOINT,
};

static struct fs mount_case(const struct block_device *dev, const struct super_block *super,
			    uint32_t flags, bool failed_probe)
{
	struct fs fs = { .dev = dev, .block_num_size = dev->block_num_size,
			 .mac_size = dev->mac_size, .probe_failure = failed_probe };

	/* The fixture models the primary metadata roots only. */
	assert(!(flags & FS_INIT_FLAGS_ALTERNATE_DATA));
	assert(!super || !(super->flags & SUPER_BLOCK_FLAGS_ALTERNATE));
	assert(!fs_init_from_super(&fs, super, flags));
	return fs;
}

int ro_clean_mount(uint32_t flags, unsigned blocks)
{
	assert(flags == FS_INIT_FLAGS_NONE && blocks > 3);
	struct block_device partition = device;
	struct super_block super = clean;
	partition.block_count = super.block_count = blocks;
	struct fs fs = mount_case(&partition, &super, flags, false);

	assert(fs.probes == 2 && fs.roots == 1 && !fs.empty);
	assert(fs.readable && fs.writable);
	return fs.initial_super_block_tr == NONE ? 0 : -1;
}

static void staged(uint32_t flags, bool failed_probe, enum pending expected)
{
	struct fs fs = mount_case(&device, &clean, flags, failed_probe);

	assert(fs.initial_super_block_tr == expected && fs.writable);
	/* A separate synthetic write at the proxy must still be refused. */
	assert(ro_require_write() < 0);
}

void ro_test_mounts(void)
{
	assert(!ro_clean_mount(FS_INIT_FLAGS_NONE, MODEL_BLOCKS));
	struct fs fs = mount_case(&device, NULL, FS_INIT_FLAGS_NONE, false);
	assert(fs.empty == 1 && !fs.roots && fs.writable && !fs.initial_super_block_tr);

	struct super_block larger = clean;
	larger.block_count++;
	fs = mount_case(&device, &larger, FS_INIT_FLAGS_NONE, false);
	assert(fs.readable && !fs.writable && !fs.initial_super_block_tr);

	staged(FS_INIT_FLAGS_DO_CLEAR, false, INITIAL);
	staged(FS_INIT_FLAGS_RECOVERY_CLEAR_ALLOWED, true, INITIAL);
	staged(FS_INIT_FLAGS_RESTORE_CHECKPOINT, false, CURRENT);
	puts("Trusty mount decisions passed clean, missing, shrunk, clear, recovery and restore cases");
}
