// SPDX-License-Identifier: GPL-2.0-only
/* Run AOSP's storage client and filesystem over a disposable memory device.
 * Reads use fixture bytes after the wire check. No RPMB data or keys are used.
 */
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <lib/system_state/system_state.h>

#include "client.h"
#include "error_reporting.h"
#include "readonly.h"
#include "write-result.h"

enum { BLOCK_BYTES = 512, FILE_BYTES = 512, READ_BYTES = 32, SMALL_DISK = 32 };
static uint8_t disk[MODEL_BLOCKS][BLOCK_BYTES], snapshot[MODEL_BLOCKS][BLOCK_BYTES];
static struct key test_key;
static struct fs fs;
static struct storage_client_session session;
static const struct storage_fs_reqs tp = {
	.integrity = STORAGE_INTEGRITY_TAMPER_PROOF, .available_early = true, .persistent = true,
};
static const struct storage_op_flags pending = {};
static const struct storage_op_flags commit = { .complete_transaction = true };
static const char name[] = "test";
static uint8_t contents[FILE_BYTES];
static bool sealed, fail_next_read;
static unsigned reads, read_errors, writes, super_writes;

/* The test must never depend on a device identity, provisioning or metrics. */
int system_state_get_flag(enum system_state_flag flag, uint64_t *value)
{
	abort();
}

void do_error_report(enum trusty_storage_error_type type, const char *id,
		     enum trusty_block_type block)
{
	abort();
}

static void read_block(struct block_device *dev, data_block_t block)
{
	assert(block < dev->block_count);
	reads++;
	if (sealed) {
		/* Exercise a refused data read by requesting a pair outside the fixture. */
		uint16_t first = fail_next_read ? MODEL_RPMB_BLOCKS : RPMB_PER_BLOCK * block;
		int rc = ro_read_blocks(first, RPMB_PER_BLOCK);
		assert((rc < 0) == fail_next_read);
		if (rc < 0) {
			fail_next_read = false;
			read_errors++;
			block_cache_complete_read(dev, block, NULL, BLOCK_BYTES, BLOCK_READ_IO_ERROR);
			return;
		}
	}
	block_cache_complete_read(dev, block, disk[block], BLOCK_BYTES, BLOCK_READ_SUCCESS);
}

static void write_block(struct block_device *dev, data_block_t block, const void *data,
			size_t size, bool sync, bool ensure_no_checkpoint)
{
	assert(block < dev->block_count && size == BLOCK_BYTES);
	writes++;
	super_writes += block < 2;
	if (sealed) {
		/* The reference RPMB driver requests sync on every write. Only
		 * send the request shape, never the fixture contents.
		 */
		int rc = ro_write_blocks(block * RPMB_PER_BLOCK, RPMB_PER_BLOCK, true);
		enum block_write_error result = translate_write_error(rc);
		assert(rc < 0 && result == BLOCK_WRITE_FAILED);
		block_cache_complete_write(dev, block, result);
		return;
	}
	memcpy(disk[block], data, size);
	block_cache_complete_write(dev, block, BLOCK_WRITE_SUCCESS);
}

static struct block_device dev = {
	.start_read = read_block, .start_write = write_block,
	.block_size = BLOCK_BYTES,
	.block_num_size = 2, .mac_size = 2, .tamper_detecting = true,
	.io_ops = LIST_INITIAL_VALUE(dev.io_ops),
};

static void mount_disk(fs_init_flags32_t flags)
{
	static const struct trusty_peer_id_uuid peer = { .kind = TRUSTY_PEER_ID_KIND_UUID };

	reads = read_errors = writes = super_writes = 0;
	observed = (struct ro_counts){};
	memset(&fs, 0, sizeof(fs));
	assert(!fs_init(&fs, "test", tp, &test_key, &dev, &dev, NULL, NULL, flags));
	assert(fs.readable && fs.writable && !writes);
	assert(!storage_client_session_init_legacy(&session, &fs,
			(const struct trusty_peer_id *)&peer, sizeof(peer), tp));
}

static void unmount_disk(void)
{
	storage_client_session_destroy(&session);
	fs_destroy(&fs);
	block_cache_dev_destroy(&dev);
	assert(list_is_empty(&dev.io_ops));
	if (sealed) {
		assert(reads >= 2 && !fail_next_read && observed.data == reads - read_errors);
		assert(observed.refused == writes + read_errors);
		assert(!observed.counter && !observed.absent);
		assert(!memcmp(snapshot, disk, sizeof(disk)));
	}
}

static uint32_t open_create(const char *path, uint64_t expected_size)
{
	uint32_t file;
	uint64_t size;

	assert(!storage_file_open(&session, path, strlen(path), FILE_OPEN_CREATE,
				  false, pending, &file));
	assert(!storage_file_get_size(&session, file, pending, &size));
	assert(size == expected_size);
	return file;
}

static void seed_disk(unsigned blocks)
{
	assert(blocks <= MODEL_BLOCKS && list_is_empty(&dev.io_ops));
	sealed = false;
	dev.block_count = blocks;
	memset(disk, 0, sizeof(disk));
	memset(&test_key, 0x55, sizeof(test_key));
	for (size_t i = 0; i < sizeof(contents); i++)
		contents[i] = (uint8_t)(i + 1);
	mount_disk(FS_INIT_FLAGS_NONE);
	uint32_t file = open_create(name, 0);
	assert(!storage_file_write(&session, file, 0, contents, sizeof(contents), pending));
	assert(!storage_transaction_end(&session, commit));
	assert(writes > super_writes && super_writes);
	assert(!storage_file_close(&session, file, pending));
	file = open_create("empty", 0);
	assert(!storage_transaction_end(&session, commit));
	assert(!storage_file_close(&session, file, pending));
	unmount_disk();
	memcpy(snapshot, disk, sizeof(disk));
	sealed = true;
}

static void check_prefix(uint32_t file, const uint8_t *expected)
{
	uint8_t out[READ_BYTES];
	size_t len = sizeof(out);

	assert(!storage_file_read(&session, file, sizeof(out), 0, pending, out, &len));
	assert(len == sizeof(out) && !memcmp(out, expected, len));
}

static void read_existing(struct storage_op_flags finish)
{
	mount_disk(FS_INIT_FLAGS_NONE);
	uint32_t file = open_create(name, FILE_BYTES);
	unsigned before = reads;
	check_prefix(file, contents);
	assert(reads > before);
	assert(!storage_file_close(&session, file, pending));
	assert(!storage_transaction_end(&session, finish));
	assert(!transaction_is_active(&session.tr) && !session.tr.failed);
	unmount_disk();
	assert(!writes);
	printf("Trusty read-only transaction %s passed (%u reads, zero writes)\n",
	       finish.complete_transaction ? "commit" : "discard", reads);
}

static void refused_read(void)
{
	uint8_t out[READ_BYTES] = {};
	size_t len = sizeof(out);

	mount_disk(FS_INIT_FLAGS_NONE);
	uint32_t file = open_create(name, FILE_BYTES);
	fail_next_read = true;
	assert(storage_file_read(&session, file, sizeof(out), 0, pending, out, &len)
	       == STORAGE_ERR_GENERIC);
	assert(read_errors == 1 && session.tr.failed);
	assert(!memcmp(out, (uint8_t[READ_BYTES]){}, sizeof(out)));
	assert(!storage_transaction_end(&session, pending));
	check_prefix(file, contents);
	unmount_disk();
	assert(!writes);
}

enum finish { DISCARD, DISCONNECT, COMMIT, INLINE_COMMIT };

static void overwrite(enum finish how)
{
	uint8_t changed[READ_BYTES];
	memset(changed, 0xaa, sizeof(changed));
	mount_disk(FS_INIT_FLAGS_NONE);
	uint32_t file = open_create(name, FILE_BYTES);
	unsigned version = fs.super_block_version;

	if (how == INLINE_COMMIT) {
		/* A write with COMPLETE reports a generic error immediately.
		 * The transaction error stays visible until the client ends it.
		 */
		assert(storage_file_write(&session, file, 0, changed, sizeof(changed), commit)
		       == STORAGE_ERR_GENERIC);
		uint64_t size = UINT64_MAX;
		assert(storage_file_get_size(&session, file, pending, &size) == STORAGE_ERR_TRANSACT);
		assert(size == UINT64_MAX && session.tr.failed);
		assert(storage_transaction_end(&session, commit) == STORAGE_ERR_TRANSACT);
	} else {
		assert(!storage_file_write(&session, file, 0, changed, sizeof(changed), pending));
		check_prefix(file, changed);
		assert(!writes && transaction_is_active(&session.tr));
		if (how == COMMIT)
			assert(storage_transaction_end(&session, commit) == STORAGE_ERR_TRANSACT);
		else if (how == DISCARD)
			assert(!storage_transaction_end(&session, pending));
	}
	if (how != DISCONNECT) {
		assert(!session.tr.failed && !transaction_is_active(&session.tr));
		check_prefix(file, contents);
		assert(!storage_file_close(&session, file, pending));
	}
	assert(version == fs.super_block_version && !fs.initial_super_block_tr);
	unmount_disk();
	assert(writes == (how == COMMIT || how == INLINE_COMMIT) && !super_writes);
}

static void create_missing(bool flush)
{
	const char missing[] = "missing";
	mount_disk(FS_INIT_FLAGS_NONE);
	uint32_t file = open_create(missing, 0);
	assert(!storage_file_close(&session, file, pending));
	assert(!writes);
	if (flush)
		assert(storage_transaction_end(&session, commit) == STORAGE_ERR_TRANSACT);
	else
		assert(!storage_transaction_end(&session, pending));
	file = UINT32_MAX;
	assert(storage_file_open(&session, missing, strlen(missing), FILE_OPEN_NO_CREATE,
				 false, pending, &file) == STORAGE_ERR_NOT_FOUND);
	assert(file == UINT32_MAX);
	unmount_disk();
	assert(writes == flush && !super_writes);
}

static void initialize_file(bool empty)
{
	/* Replay the shape of the provider's initialization with test bytes.
	 * A missing file and an existing empty one must remain distinct.
	 */
	const char *path = empty ? "empty" : "missing";
	const uint8_t zeros[16] = {};
	mount_disk(FS_INIT_FLAGS_NONE);
	uint32_t file = open_create(path, 0);
	assert(!storage_file_set_size(&session, file, FILE_BYTES, pending));
	assert(!storage_file_write(&session, file, 0, contents, READ_BYTES, pending));
	for (size_t off = READ_BYTES; off < FILE_BYTES; off += sizeof(zeros))
		assert(!storage_file_write(&session, file, off, zeros, sizeof(zeros), pending));
	check_prefix(file, contents);
	assert(!writes);
	assert(storage_transaction_end(&session, commit) == STORAGE_ERR_TRANSACT);
	assert(!storage_file_close(&session, file, pending));
	unmount_disk();
	/* The smaller fixture hits the reserve check before the cache flush. */
	assert(writes == (dev.block_count != SMALL_DISK) && !super_writes);

	mount_disk(FS_INIT_FLAGS_NONE);
	enum storage_err status = storage_file_open(&session, path, strlen(path),
						    FILE_OPEN_NO_CREATE, false, pending, &file);
	assert(status == (empty ? STORAGE_NO_ERROR : STORAGE_ERR_NOT_FOUND));
	if (empty) {
		uint64_t size;
		assert(!storage_file_get_size(&session, file, pending, &size) && !size);
	}
	unmount_disk();
	assert(!writes);
}

static void pending_clear(void)
{
	/* Only the in-memory view is cleared. The special transaction must
	 * run first on each flush, including the retry after a refused write.
	 */
	mount_disk(FS_INIT_FLAGS_DO_CLEAR);
	assert(fs.initial_super_block_tr);
	for (unsigned i = 0; i < 2; i++) {
		uint32_t file = open_create(name, 0);
		assert(!storage_file_close(&session, file, pending));
		assert(writes == i);
		assert(storage_transaction_end(&session, commit) == STORAGE_ERR_TRANSACT);
		assert(fs.initial_super_block_tr && !fs.initial_super_block_tr->failed);
		assert(writes == i + 1 && super_writes == writes);
	}
	unmount_disk();
	assert(writes == 2);
}

int main(void)
{
	setvbuf(stdout, NULL, _IOLBF, 0);
	crypt_init();
	block_cache_init();
	seed_disk(SMALL_DISK);
	initialize_file(false);
	puts("Trusty read-only small disk stopped before flush, zero writes");
	seed_disk(MODEL_BLOCKS);
	read_existing(pending);
	read_existing(commit);
	refused_read();
	puts("Trusty read-only transaction refused read and same-session retry passed");
	overwrite(DISCARD);
	overwrite(DISCONNECT);
	overwrite(COMMIT);
	overwrite(INLINE_COMMIT);
	puts("Trusty read-only overwrite passed discard, disconnect, deferred and inline commit");
	create_missing(false);
	create_missing(true);
	initialize_file(false);
	initialize_file(true);
	puts("Trusty read-only initial commit refused for missing and empty files, remount passed");
	pending_clear();
	puts("Trusty read-only missing file and pending superblock retry passed");
	read_existing(pending);
	block_cache_destroy();
	crypt_shutdown();
	return 0;
}
