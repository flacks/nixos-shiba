// SPDX-License-Identifier: GPL-2.0-only
/* Replay a supplied response and data buffer after synthetic completion.
 * No command is created or submitted. The two lengths are independent.
 */
#include <stddef.h>
#include <scsi/scsi_device.h>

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
