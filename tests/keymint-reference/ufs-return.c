// SPDX-License-Identifier: GPL-2.0-only
/* Replay supplied responses and run the opt-in queue in memory. */
#include <stddef.h>
#include <scsi/scsi_device.h>

/* The startup binary also links the ordinary handheld queue controls. */
#define shiba_ufs_root_write_enabled adapter_root_write_enabled
#define check_security_cdb adapter_security_cdb
#define check_queue_controls adapter_queue_controls
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-parameter"
#include "ufs-queue.c"
#include "ufs-status.h"
#pragma GCC diagnostic pop

#define blk_mq_req_flags_t unsigned int
#include "return-args.h"
#define unlikely(x) (x)
#define scsi_normalize_sense(...) assert(0)

int shiba_test_scsi_return(struct utp_upiu_rsp *rsp, unsigned int ocs,
			   void *buffer, unsigned int bufflen, int *reported_resid)
{
	struct ufs_hba hba = { .quirks = ZUMAPRO_QUIRKS };
	struct utp_transfer_req_desc desc = { .header.ocs = ocs };
	struct ufshcd_lrb lrb = { rsp, &desc };
	struct scsi_cmnd cmd = { .lrb = &lrb }, *scmd = &cmd;
	const struct scsi_exec_args options = { .resid = reported_resid };
	const struct scsi_exec_args *args = &options;
	int ret;

	cmd.result = ufshcd_transfer_rsp_status(&hba, scmd, NULL);
#include "return-tail.h"
	return ret;
}

#include "ufs-adapter.c"
