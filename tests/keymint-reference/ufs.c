// SPDX-License-Identifier: GPL-2.0-only
/* Execute the reference UFS command sequencing against an in-memory sink. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "storage.h"
#include "ufs-pattern.h"

struct watcher;
static struct ufs_counts counts;
static bool retry;
static unsigned int calls;

/* Run the observer's real filter and callbacks with synthetic SCSI metadata. */
static bool active = true;
enum { SECURITY_PROTOCOL_IN = 0xa2, SECURITY_PROTOCOL_OUT = 0xb5,
       SCSI_W_LUN_BASE = 0xc100, DMA_TO_DEVICE = 1, DMA_FROM_DEVICE = 2 };
struct scsi_device {
	unsigned int lun;
};
struct scsi_cmnd {
	struct scsi_device *device;
	unsigned int cmd_len, sc_data_direction, result, resid;
	unsigned char cmnd[4];
};
static struct scsi_device device = { .lun = 0xc144 };
#define scsi_get_resid(cmd) ((cmd)->resid)
#define spin_lock_irqsave(lock, flags) ((flags) = 0)
#define spin_unlock_irqrestore(lock, flags) ((void)(flags))
#include "observer-ops.h"

/* Include neither the ioctl interface nor a real file descriptor. */
enum { SG_IO, SG_DXFER_TO_DEV, SG_DXFER_FROM_DEV, SCSI_RES_OK, SCSI_RES_RETRY };
typedef struct {
	struct scsi_cmnd cmd;
} sg_io_hdr_t;

static void set_sg_io_hdr(sg_io_hdr_t *h, int direction, unsigned char len,
			  unsigned char sense_len, unsigned int size, void *ignored,
			  unsigned char *cdb, void *sense)
{
	assert(len == 12 && cdb[1] == 0xec && !cdb[2] && cdb[3] == 1);
	assert(direction == SG_DXFER_TO_DEV || direction == SG_DXFER_FROM_DEV);
	assert(cdb[0] == (direction == SG_DXFER_TO_DEV ? 0xb5 : 0xa2));
	h->cmd = (struct scsi_cmnd){
		.device = &device, .cmd_len = len,
		.sc_data_direction = direction == SG_DXFER_TO_DEV ? DMA_TO_DEVICE : DMA_FROM_DEVICE,
	};
	memcpy(h->cmd.cmnd, cdb, sizeof(h->cmd.cmnd));
}

static int sink(int fd, int op, sg_io_hdr_t *h)
{
	assert(fd == -1 && op == SG_IO);
	calls++;
	start(NULL, &h->cmd);
	h->cmd.result = retry ? 2 : 0;
	done(NULL, &h->cmd);
	return 0;
}

static int check_sg_io_hdr(sg_io_hdr_t *h, int *remaining)
{
	if (!retry)
		return SCSI_RES_OK;
	assert(*remaining > 0);
	retry = false;
	return SCSI_RES_RETRY;
}

#define ioctl sink
#define TEMP_FAILURE_RETRY(expr) (expr)
#define ALOGE(...) ((void)0)
#define watch_progress(...) ((void)0)
#define acquire_wake_lock(...) 0
#define release_wake_lock(...) 0
static unsigned char read_buf[4096];
#include "ufs-ops.h"

static void request(unsigned int reliable, unsigned int reads)
{
	struct {
		struct storage_rpmb_send_req header;
		uint8_t unused[4096];
	} req = { .header = {
		.reliable_write_size = reliable * 512,
		.write_size = 512,
		.read_size = reads * 512,
	} };

	calls = 0;
	assert(send_ufs_rpmb_req(-1, &req.header, NULL) == 0);
}

int main(void)
{
	active = false;
	request(0, 1);
	active = true;
	device.lun = 0;
	request(1, 1);
	device.lun = 0xc144;
	assert(!counts.errors && !counts.single && !counts.paired && !ufs_incomplete(&counts));

	request(0, 1);
	assert(calls == 2 && counts.single == 1);
	request(0, 4);
	assert(calls == 2 && counts.single == 2);
	request(1, 1);
	assert(calls == 3 && counts.paired == 1);
	request(4, 1);
	assert(calls == 3 && counts.paired == 2);
	assert(!counts.errors && !ufs_incomplete(&counts));

	/* Retrying the first OUT of a read also takes three commands. */
	retry = true;
	request(0, 1);
	assert(calls == 3 && counts.single == 2 && counts.paired == 2);
	assert(counts.errors == 1 && !ufs_incomplete(&counts));
	request(0, 1);
	assert(counts.single == 3 && counts.errors == 1);

	struct scsi_cmnd cmd = {
		.device = &device, .cmd_len = 12, .sc_data_direction = DMA_TO_DEVICE,
		.cmnd = { 0xb5, 0xec, 0, 1 },
	};
	counts = (struct ufs_counts){};
	start(NULL, &cmd);
	rejected(NULL, &cmd, 1);
	start(NULL, &cmd);
	timed_out(NULL, &cmd);
	start(NULL, &cmd);
	cmd.resid = 1;
	done(NULL, &cmd);
	cmd.cmnd[3] = 2;
	start(NULL, &cmd);
	assert(counts.errors == 4 && !counts.single && !counts.paired);

	/* Reject overlaps, unmatched completions, missing OUT, and overflow. */
	const enum ufs_event bad[][6] = {
		{ OUT_START, OUT_START },
		{ OUT_START, IN_DONE },
		{ IN_DONE },
		{ IN_START, IN_DONE },
		{ OUT_START, OUT_DONE, OUT_START, OUT_DONE, OUT_START, OUT_DONE },
	};
	const int lengths[] = { 2, 2, 1, 2, 6 };
	for (unsigned int i = 0; i < sizeof(lengths) / sizeof(*lengths); i++) {
		counts = (struct ufs_counts){};
		for (int j = 0; j < lengths[i]; j++)
			ufs_event(&counts, bad[i][j]);
		assert(counts.errors && !counts.single && !counts.paired);
	}
	counts = (struct ufs_counts){};
	ufs_event(&counts, OUT_START);
	assert(ufs_incomplete(&counts));
	ufs_event(&counts, OUT_DONE);
	assert(ufs_incomplete(&counts));
	ufs_event(&counts, IN_START);
	assert(ufs_incomplete(&counts));
	puts("Trusty UFS command patterns, retries and incomplete groups passed");
	return 0;
}
