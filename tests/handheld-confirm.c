// SPDX-License-Identifier: GPL-2.0-only
/* The SCSI device, digest function, locking and execution environment are models. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8;
typedef int blk_status_t;
enum {
	READ_10 = 0x28, WRITE_10 = 0x2a, SYNCHRONIZE_CACHE = 0x35,
	SHA256_DIGEST_SIZE = 32, HZ = 100, DMA_TO_DEVICE = 1, DMA_NONE = 3,
	REQ_OP_DRV_IN, REQ_OP_DRV_OUT, GFP_NOIO, GFP_KERNEL, RQF_QUIET
};
struct host { bool dma_dev; };
struct scsi_device { struct host *host; int lun, sector_size; void *request_queue; };
struct scsi_exec_args { int *resid; };
struct scsi_cmnd {
	struct scsi_device *device;
	unsigned int sc_data_direction, bytes, cmd_len, result, allowed, resid;
	bool passthrough;
	u8 cmnd[10];
};
struct request { struct scsi_cmnd cmd; unsigned int timeout, rq_flags; u8 *data; };
static struct host host = { true };
static struct scsi_device device = { &host, 3, 4096, NULL };
static struct request request;
static u8 disk[8192], original[8192], expected[32];
static int reads, writes, flushes, fail_read, corrupt_read, fail_command, resid_read;

#define DEFINE_MUTEX(name) int name
#define lockdep_assert_held(lock) ((void)(lock))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, val) ((x) = (val))
#define xchg(p, v) __atomic_exchange_n(p, v, __ATOMIC_SEQ_CST)
#define shiba_ufs_controller_matches(x) (x)
#define scsi_bufflen(cmd) ((cmd)->bytes)
#define blk_rq_is_passthrough(c) ((c)->passthrough)
#define scsi_cmd_to_rq(c) (c)
#define scsi_get_resid(c) ((c)->resid)
#define kzalloc(n, flags) calloc(1, n)
#define kfree_sensitive(p) free(p)
#define IS_ERR(p) (!(p))
#define PTR_ERR(p) (-ENOMEM)
#define blk_mq_rq_to_pdu(rq) (&(rq)->cmd)
#define blk_mq_free_request(rq) assert((rq) == &request)

static struct scsi_cmnd *cmpxchg(struct scsi_cmnd **addr, struct scsi_cmnd *v,
				 struct scsi_cmnd *replacement)
{
	__atomic_compare_exchange_n(addr, &v, replacement, false, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
	return v;
}

static void sha256(const u8 *buf, size_t len, u8 *out)
{
	assert(len == sizeof(disk));
	memset(out, memcmp(buf, original, len) ? 1 : 0, 32);
}

static int scsi_execute_cmd(struct scsi_device *s, const u8 *cdb, int op, u8 *buf,
			    size_t len, int timeout, int retries, const struct scsi_exec_args *args)
{
	assert(s == &device && op == REQ_OP_DRV_IN && len == sizeof(disk));
	assert(!memcmp(cdb, (u8[]){READ_10,0,0,0,0,6,0,0,2,0}, 10));
	assert(timeout && !retries);
	memcpy(buf, disk, len);
	if (++reads == corrupt_read)
		buf[len-1] ^= 0x80;
	*args->resid = reads == resid_read;
	return reads == fail_read ? -EIO : 0;
}

static struct request *scsi_alloc_request(void *queue, int op, int flags)
{
	assert(!queue && op == REQ_OP_DRV_OUT && !flags);
	memset(&request, 0, sizeof(request));
	request.cmd.device = &device;
	request.cmd.passthrough = true;
	request.cmd.sc_data_direction = DMA_NONE;
	return &request;
}

static int blk_rq_map_kern(struct request *rq, u8 *data, size_t len, int flags)
{
	assert(rq == &request && len == 4096 && flags == GFP_NOIO);
	rq->data = data;
	rq->cmd.sc_data_direction = DMA_TO_DEVICE;
	rq->cmd.bytes = len;
	return 0;
}

static blk_status_t blk_execute_rq(struct request *, bool);

struct partition_meta_info { const char *volname, *uuid; };
struct gendisk { bool live, ro; int sectors, open_mutex; };
struct block_device {
	struct gendisk *bd_disk;
	struct partition_meta_info *bd_meta_info;
	int part, start, sectors;
};
struct scsi_disk {
	struct scsi_device *device;
	struct gendisk *disk;
	bool write_prot, cache_override;
};
struct device { struct scsi_disk *sdkp; };
struct device_attribute { int unused; };
struct file { struct block_device *bdev; };
static struct partition_meta_info meta = { "devinfo", "id" };
static struct gendisk lun = { true, true, 8192, 0 };
static struct block_device partition = { &lun, &meta, 1, 48, 16 };
static struct file opened = { &partition };
static struct scsi_disk sdkp = { &device, &lun, true, false };
static struct device dev = { &sdkp };
static bool admin = true, armed = true;
#define disk_live(d) ((d)->live)
#define get_disk_ro(d) ((d)->ro)
#define get_capacity(d) ((d)->sectors)
#define bdev_partno(b) ((b)->part)
#define get_start_sect(b) ((b)->start)
#define bdev_nr_sectors(b) ((b)->sectors)
#define uuid_is_valid(uuid) (!!(uuid))
#define to_scsi_disk(d) ((d)->sdkp)
#define capable(cap) admin
#define shiba_ufs_data_guard_active() true
#define shiba_ufs_root_write_enabled() armed
#define part_devt(d, n) (n)
#define BLK_OPEN_READ 1
#define bdev_file_open_by_dev(t, flags, holder, ops) ((flags) == 1 ? &opened : NULL)
#define file_bdev(f) ((f)->bdev)
#define mutex_lock(l) assert(!(*(l))++)
#define mutex_unlock(l) assert(--(*(l)) == 0)
#define fput(f) assert((f) == &opened)
static int hex2bin(u8 *out, const char *text, size_t n)
{
	for (size_t i = 0; i < n; i++) {
		if (text[2*i] != '0' || text[2*i+1] != '0')
			return -EINVAL;
		out[i] = 0;
	}
	return 0;
}
#pragma GCC diagnostic ignored "-Wunused-parameter"
#pragma GCC diagnostic ignored "-Wsign-compare"
#include "driver.h"

static blk_status_t blk_execute_rq(struct request *rq, bool head)
{
	struct scsi_cmnd *cmd = &rq->cmd;
	struct scsi_cmnd impostor = *cmd;

	assert(head && rq->timeout && !cmd->allowed && cmd->cmd_len == 10);
	assert(!shiba_slot_admit(&impostor));
	for (int i = 0; i < 10; i++) {
		cmd->cmnd[i] ^= 1;
		assert(!shiba_slot_admit(cmd));
		cmd->cmnd[i] ^= 1;
	}
#define DENY_CHANGE(x) do { (x) ^= 1; assert(!shiba_slot_admit(cmd)); (x) ^= 1; } while (0)
	DENY_CHANGE(host.dma_dev);
	DENY_CHANGE(device.lun);
	DENY_CHANGE(device.sector_size);
	DENY_CHANGE(cmd->bytes);
	DENY_CHANGE(cmd->sc_data_direction);
	DENY_CHANGE(cmd->cmd_len);
	DENY_CHANGE(cmd->passthrough);
	assert(shiba_slot_admit(cmd));
	assert(!shiba_slot_admit(cmd));
	if (rq->data) {
		assert(!memcmp(cmd->cmnd, (u8[]){WRITE_10,0,0,0,0,6,0,0,1,0}, 10));
		assert(!writes++ && !flushes);
		memcpy(disk, rq->data, 4096);
	} else {
		assert(!memcmp(cmd->cmnd, (u8[]){SYNCHRONIZE_CACHE,0,0,0,0,0,0,0,0,0}, 10));
		assert(writes == 1 && !flushes++);
	}
	return fail_command == writes + flushes;
}

static void reset(void)
{
	for (size_t i = 0; i < sizeof(disk); i++)
		disk[i] = (u8)(i * 29);
	memcpy(disk, (u8[]){'D','E','V','I',3,0,19,0}, 8);
	disk[48] = disk[52] = 2;
	disk[49] = 10;
	disk[53] = 12;
	memcpy(original, disk, sizeof(disk));
	reads = writes = flushes = fail_read = corrupt_read = resid_read = fail_command = 0;
	spent = false;
}

int main(void)
{
	char input[74] = "apply-b ";

	memset(input+8, '0', 64);
	input[72] = '\n';
	reset();
#define submit(n) shiba_slot_confirm_store(&dev, NULL, input, n)
	for (size_t n = 0; n < sizeof(input)-1; n++)
		assert(submit(n) == -EINVAL);
	assert(submit(sizeof(input)) == -EINVAL);
	input[6] = 'a';
	assert(submit(73) == -EINVAL);
	input[6] = 'b';
	input[19] = 'g';
	assert(submit(73) == -EINVAL);
	input[19] = '0';
#define REJECT(x) do { (x) ^= 1; assert(submit(73) < 0); (x) ^= 1; } while (0)
	REJECT(admin);
	REJECT(armed);
	REJECT(host.dma_dev);
	REJECT(device.lun);
	REJECT(device.sector_size);
	REJECT(lun.live);
	REJECT(lun.ro);
	REJECT(sdkp.write_prot);
	REJECT(sdkp.cache_override);
	REJECT(lun.sectors);
	REJECT(partition.start);
	REJECT(partition.sectors);
	REJECT(partition.part);
	meta.volname = "other";
	assert(submit(73) < 0);
	meta.volname = "devinfo";
	assert(!reads && !spent);
	memcpy(input, "check-b ", 8);
	assert(submit(73) == 73 && !writes && !spent);
	memcpy(input, "apply-b ", 8);
	assert(submit(73) == 73 && writes == 1 && flushes == 1);
	assert(submit(73) == -EALREADY && !slot_lock && !lun.open_mutex);
	reset();
	assert(!slot_transaction(&device, expected, false));
	assert(reads == 2 && !spent && !writes && !memcmp(original, disk, sizeof(disk)));
	assert(!slot_transaction(&device, expected, true));
	assert(writes == 1 && flushes == 1 && reads == 5 && spent);
	original[53] = 14;
	assert(!memcmp(original, disk, sizeof(disk)));
	assert(slot_transaction(&device, expected, true) == -EALREADY);
	for (int i = 0; i < 56; i++) {
		if (i >= 8 && (i < 48 || i == 50 || i == 51 || i >= 54))
			continue;
		for (int b = 0; b < 256; b++) {
			reset();
			if (b == disk[i] || (i == 48 && b == 3) ||
			    (i == 52 && b >= 1 && b <= 3))
				continue;
			original[i] = disk[i] = b;
			assert(slot_transaction(&device, expected, true) == -ESTALE);
			assert(!writes && !spent);
		}
	}
	for (int android = 2; android <= 3; android++) {
		for (int left = 1; left <= 3; left++) {
			reset();
			disk[48] = original[48] = android;
			disk[52] = original[52] = left;
			assert(!slot_transaction(&device, expected, false));
			assert(!writes && !memcmp(original, disk, sizeof(disk)));
			assert(!slot_transaction(&device, expected, true));
			original[53] = 14;
			assert(!memcmp(original, disk, sizeof(disk)));
		}
	}
	reset();
	disk[8191] ^= 1;
	assert(slot_transaction(&device, expected, true) == -ESTALE && !writes);
	for (int i = 1; i <= 3; i++) {
		reset();
		fail_read = i;
		assert(slot_transaction(&device, expected, true) == -EIO && spent == (i == 3));
		reset();
		resid_read = i;
		assert(slot_transaction(&device, expected, true) == -EIO && spent == (i == 3));
		reset();
		corrupt_read = i;
		assert(slot_transaction(&device, expected, true) < 0 && spent == (i == 3));
	}
	for (int i = 1; i <= 2; i++) {
		reset();
		fail_command = i;
		assert(slot_transaction(&device, expected, true) == -EIO && spent);
		assert(slot_transaction(&device, expected, true) == -EALREADY);
		assert(!pending_write && !pending_flush && writes == 1);
	}
	puts("Shiba slot B transaction, request identity and fault cases passed (modeled device)");
}
