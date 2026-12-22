// SPDX-License-Identifier: GPL-2.0-only
/* The generated header contains the kernel's guard and queue entry.
 * Scsi_Host, the device tree and SCSI completion are memory-only fixtures.
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "queue-config.h"

#define IS_ENABLED(option) (option)
#if IS_ENABLED(CONFIG_SHIBA_UFS_READY_TEST) || IS_ENABLED(CONFIG_SHIBA_UFS_TRUSTY_READ)
#include <endian.h>
#include <pthread.h>
typedef uint16_t u16, __be16;
typedef uint32_t __be32;
typedef uint8_t u8;
#include <ufs/ufs.h>
enum {
	SCSI_W_LUN_BASE = 0xc100, UFS_UPIU_WLUN_ID = 0x80, UFS_UPIU_MAX_UNIT_NUM_ID = 0x7f,
	UFSHCD_STATE_OPERATIONAL = 0,
};
typedef pthread_mutex_t spinlock_t;
#define spin_lock_irqsave(lock, flags) do { (flags) = 0; assert(!pthread_mutex_lock(lock)); } while (0)
#define spin_unlock_irqrestore(lock, flags) do { (void)(flags); assert(!pthread_mutex_unlock(lock)); } while (0)
#endif

typedef uint64_t u64;
enum scsi_qc_status { REACHED_CONTROLLER = 1 };
struct device { const char *of_node; };
struct ufs_hba {
	struct device *dev;
	unsigned int ufshcd_state;
	unsigned int quirks;
	bool mcq_enabled;
	bool pm_op_in_progress, silence_err_logs;
	struct { unsigned last_hibern8_exit_tstamp; } ufs_stats;
#if IS_ENABLED(CONFIG_SHIBA_UFS_TRUSTY_READ)
	struct Scsi_Host *host;
	struct scsi_device *ufs_rpmb_wlun;
	struct scsi_device *ufs_device_wlun;
#endif
#if IS_ENABLED(CONFIG_SHIBA_UFS_TRUSTY_READ) || IS_ENABLED(CONFIG_SHIBA_UFS_READY_TEST)
	struct { bool b_advanced_rpmb_en; u8 rpmb_region_size[4]; } dev_info;
#endif
#include "queue-fields.h"
};
struct Scsi_Host { struct ufs_hba hba; };
struct scsi_device { u64 lun; unsigned sector_size; void *request_queue; };
struct scsi_cmnd {
	struct ufshcd_lrb *lrb;
	struct scsi_device *device;
	unsigned char cmnd[16];
	unsigned cmd_len, sc_data_direction, bytes, sense, done;
	bool passthrough;
	int tag;
	int result, allowed, sense_len;
	unsigned int resid_len;
	uint8_t sense_buffer[96];
};
static bool armed;

#define of_machine_is_compatible(name) (!strcmp(name, "google,ZUMA SHIBA"))
#define of_device_is_compatible(node, name) (!strcmp(name, "google,zumapro-ufs"))
#define of_node_full_name(node) (node)
#define shost_priv(host) (&(host)->hba)
#define scsi_bufflen(cmd) ((cmd)->bytes)
#define scsi_cmd_to_rq(cmd) (cmd)
#define blk_rq_is_passthrough(cmd) ((cmd)->passthrough)

bool shiba_ufs_root_write_enabled(void)
{
	return armed;
}

static void scsi_build_sense(struct scsi_cmnd *cmd, int desc, int key, int asc, int ascq)
{
	assert(!cmd->sense && !cmd->done && !desc && key == 7 && asc == 0x27 && !ascq);
	cmd->sense++;
}

static void scsi_done(struct scsi_cmnd *cmd)
{
	assert(cmd->sense == 1 && !cmd->done);
	cmd->done++;
}

/* The tail using the tag, error and hardware queue is deliberately omitted. */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-variable"
#include "queue-ops.h"
#pragma GCC diagnostic pop

static bool rejected(const uint8_t *cdb, unsigned len, unsigned dir, unsigned bytes,
		     u64 lun, bool passthrough, bool root)
{
	struct device dev = { "/shiba-ufs-handoff/ufs@13200000" };
	struct Scsi_Host host = { .hba.dev = &dev };
	struct scsi_device sdev = { .lun = lun, .sector_size = 4096 };
	struct scsi_cmnd cmd = {
		.device = &sdev, .cmd_len = len, .sc_data_direction = dir,
		.bytes = bytes, .passthrough = passthrough,
	};

	assert(len <= sizeof(cmd.cmnd));
	memcpy(cmd.cmnd, cdb, len);
	armed = root;
#if IS_ENABLED(CONFIG_SHIBA_UFS_READY_TEST)
	assert(!pthread_mutex_init(&host.hba.shiba_ready.lock, NULL));
#elif IS_ENABLED(CONFIG_SHIBA_UFS_TRUSTY_READ)
	assert(!pthread_mutex_init(&host.hba.shiba_rpmb.lock, NULL));
#endif
	int result = ufshcd_queuecommand(&host, &cmd);
#if IS_ENABLED(CONFIG_SHIBA_UFS_READY_TEST)
	shiba_ready_revoke(&host.hba);
	assert(!pthread_mutex_destroy(&host.hba.shiba_ready.lock));
#elif IS_ENABLED(CONFIG_SHIBA_UFS_TRUSTY_READ)
	assert(!pthread_mutex_destroy(&host.hba.shiba_rpmb.lock));
#endif

	assert(result == 0 || result == REACHED_CONTROLLER);
	assert(cmd.sense == !result && cmd.done == !result);
	return result == 0;
}

bool check_security_cdb(const uint8_t *cdb, unsigned len, unsigned dir, unsigned bytes)
{
	assert(len == 12 && cdb[1] == 0xec && !cdb[2] && cdb[3] == 1);
	assert(!cdb[4] && !cdb[5] && !cdb[10] && !cdb[11]);
	assert(cdb[0] == SECURITY_PROTOCOL_OUT || cdb[0] == SECURITY_PROTOCOL_IN);
	assert(dir == (cdb[0] == SECURITY_PROTOCOL_OUT ? DMA_TO_DEVICE : DMA_FROM_DEVICE));
	assert(bytes && !(bytes % 512));
	for (unsigned i = 0; i < 4; i++)
		assert(cdb[9 - i] == (uint8_t)(bytes >> (8 * i)));

	bool denied = false;
	for (unsigned flags = 0; flags < 8; flags++) {
		denied = rejected(cdb, len, dir, bytes, flags & 1 ? 0xc144 : 0,
				  flags & 2, flags & 4);
		assert(denied);
	}
	/* Last case is the RPMB LUN with passthrough and root writes armed. */
	return denied;
}

void check_queue_controls(void)
{
	const uint8_t ready[7] = { TEST_UNIT_READY };
	const uint8_t read[10] = { READ_10, [8] = 1 };
	uint8_t write[10] = { WRITE_10, [8] = 1 };

	/* Check the existing no-data readiness path before considering a
	 * transport. This fixture stops before any device command.
	 */
#if IS_ENABLED(CONFIG_SHIBA_UFS_READY_TEST) || IS_ENABLED(CONFIG_SHIBA_UFS_TRUSTY_READ)
	assert(rejected(ready, 6, DMA_NONE, 0, 0xc144, true, false));
#else
	assert(!rejected(ready, 6, DMA_NONE, 0, 0xc144, true, false));
#endif
	assert(rejected(ready, 7, DMA_NONE, 0, 0xc144, true, false));
	assert(rejected(ready, 6, DMA_TO_DEVICE, 1, 0xc144, true, false));
	assert(rejected(ready, 6, DMA_FROM_DEVICE, 1, 0xc144, true, false));

	for (unsigned i = 0; i < 4; i++)
		write[5 - i] = SHIBA_UFS_ROOT_START_LBA >> (8 * i);
	assert(!rejected(read, 10, DMA_FROM_DEVICE, 4096, 0, false, false));
	assert(rejected(write, 10, DMA_TO_DEVICE, 4096, 0, false, false));
	assert(!rejected(write, 10, DMA_TO_DEVICE, 4096, 0, false, true));
	assert(rejected(write, 10, DMA_TO_DEVICE, 4096, 0, true, true));
	assert(rejected(write, 10, DMA_TO_DEVICE, 4096, 0xc144, false, true));
}

#ifdef QUEUE_STANDALONE
int main(void)
{
	uint8_t cdb[12] = { 0, 0xec, 0, 1 };

	check_queue_controls();
	for (unsigned i = 0; i < 2; i++) {
		cdb[0] = i ? SECURITY_PROTOCOL_OUT : SECURITY_PROTOCOL_IN;
		for (unsigned blocks = 1; blocks <= 4; blocks *= 2) {
			cdb[8] = blocks * 2;
			check_security_cdb(cdb, sizeof(cdb), i ? DMA_TO_DEVICE : DMA_FROM_DEVICE,
					   blocks * 512);
		}
	}
	puts("Shiba UFS queue passed 48 SECURITY PROTOCOL denials and five root controls");
	puts("Shiba UFS queue passed readiness policy and three malformed controls");
	return 0;
}
#endif
