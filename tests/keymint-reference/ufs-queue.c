// SPDX-License-Identifier: GPL-2.0-only
/* The generated header contains the kernel's guard and queue entry.
 * Scsi_Host, the device tree and SCSI completion are memory-only fixtures.
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint64_t u64;
enum scsi_qc_status { REACHED_CONTROLLER = 1 };
struct device { const char *of_node; };
struct ufs_hba { struct device *dev; };
struct Scsi_Host { struct ufs_hba hba; };
struct scsi_device { u64 lun; unsigned sector_size; };
struct scsi_cmnd {
	struct scsi_device *device;
	unsigned char cmnd[16];
	unsigned cmd_len, sc_data_direction, bytes, sense, done;
	bool passthrough;
	int tag;
};
static bool armed;

#define IS_ENABLED(option) (option)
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
	struct scsi_device sdev = { lun, 4096 };
	struct scsi_cmnd cmd = {
		.device = &sdev, .cmd_len = len, .sc_data_direction = dir,
		.bytes = bytes, .passthrough = passthrough,
	};

	assert(len <= sizeof(cmd.cmnd));
	memcpy(cmd.cmnd, cdb, len);
	armed = root;
	int result = ufshcd_queuecommand(&host, &cmd);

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
	assert(!rejected(ready, 6, DMA_NONE, 0, 0xc144, true, false));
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
	puts("Shiba UFS queue passed no-data readiness and three malformed controls");
	return 0;
}
#endif
