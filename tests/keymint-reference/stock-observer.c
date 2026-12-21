// SPDX-License-Identifier: GPL-2.0-only
/* Built-in diagnostic for the reference Android kernel only. */
#include <linux/dcache.h>
#include <linux/fs.h>
#include <linux/init.h>
#include <linux/mount.h>
#include <linux/shiba-proxy-open.h>
#include <linux/spinlock.h>
#include <linux/workqueue.h>
#include <scsi/scsi.h>
#include <scsi/scsi_device.h>
#include <scsi/scsi_eh.h>
#include <ufs/ufshcd.h>
#include <trace/events/scsi.h>
#include <trace/hooks/blk.h>
#include <trace/hooks/ufshcd.h>

#include "ufs-pattern.h"

static DEFINE_SPINLOCK(count_lock);
static struct ufs_counts counts;
static struct scsi_cmnd *first_out;
static struct ufs_response pending;
static struct shiba_open_counts opens;
static bool active, mounted;

bool shiba_proxy_active(void)
{
	return READ_ONCE(active);
}

void shiba_proxy_begin(enum shiba_backing id)
{
	unsigned long flags;

	spin_lock_irqsave(&count_lock, flags);
	if (active)
		shiba_open_begin(&opens, id);
	spin_unlock_irqrestore(&count_lock, flags);
}

void shiba_proxy_end(enum shiba_backing id, int rc)
{
	unsigned long flags;

	spin_lock_irqsave(&count_lock, flags);
	if (active)
		shiba_open_end(&opens, id, rc);
	spin_unlock_irqrestore(&count_lock, flags);
}

static void report_opens(const char *phase, const struct shiba_open_counts *s)
{
	pr_notice("shiba-ss %s first=%u pending=%u overlap=%u\n",
		  phase, s->first, s->pending, s->overlap);
	pr_notice("shiba-ss %s data=%u/%u/%u alt=%u/%u/%u\n", phase,
		  s->file[SS_DATA].ok, s->file[SS_DATA].absent, s->file[SS_DATA].other,
		  s->file[SS_ALT].ok, s->file[SS_ALT].absent, s->file[SS_ALT].other);
	pr_notice("shiba-ss %s persist=%u/%u/%u nsp=%u/%u/%u\n", phase,
		  s->file[SS_PERSIST].ok, s->file[SS_PERSIST].absent, s->file[SS_PERSIST].other,
		  s->file[SS_NSP].ok, s->file[SS_NSP].absent, s->file[SS_NSP].other);
}

static void report(const char *phase, const struct ufs_counts *s)
{
	/* One, two or more 512-byte frames. Keep the first UART line short. */
	pr_notice("shiba-ufs %s s=%u/%u/%u p=%u/%u/%u d=%u/%u/%u\n",
		  phase, s->singles.one, s->singles.two, s->singles.larger,
		  s->pairs.one, s->pairs.two, s->pairs.larger,
		  s->suffixes.one, s->suffixes.two, s->suffixes.larger);
	pr_notice("shiba-ufs %s single=%u paired=%u errors=%u incomplete=%u\n",
		  phase, s->single, s->paired, s->errors, ufs_incomplete(s));
	pr_notice("shiba-ufs %s hooks=%u good=%u echoed=%u tagged=%u\n",
		  phase, s->hooks, s->good, s->echoed, s->tagged);
	if (s->errors) {
		if (s->first_reset) {
			pr_notice("shiba-ufs %s reset status=%u sense=%u q0=%u one=%u\n",
				  phase, s->reset_status, s->reset_sense, s->reset_q0,
				  s->reset_one);
			pr_notice("shiba-ufs %s seen=%u dup=%u lun=%u rsp=%u echo=%u tag=%u code=%u check=%u\n",
				  phase, s->reset.seen, s->reset.duplicate, s->reset.lun,
				  s->reset.response, s->reset.echo, s->reset.tag,
				  s->reset.code, s->reset.check);
			pr_notice("shiba-ufs %s upiu=%u under=%u over=%u full=%u zero=%u\n",
				  phase, s->reset.matched, s->reset.underflow, s->reset.overflow,
				  s->reset.full, s->reset.zero);
		}
		pr_notice("shiba-ufs %s ua=%u first_reset=%u suffix1=%u suffix2=%u\n",
			  phase, s->attention, s->first_reset, s->discarded_one,
			  s->discarded_two);
		pr_notice("shiba-ufs %s bad=%u rejected=%u timeout=%u requeue=%u\n",
			  phase, s->bad_cmd, s->rejected, s->timed_out, s->requeue);
		pr_notice("shiba-ufs %s status=%u residual=%u sequence=%u split=%u\n",
			  phase, s->status, s->residual, s->sequence, s->split);
	}
}

/*
 * At SCSI dispatch completion this Android tree has not set sense_len
 * and its UFS driver does not propagate the residual count. Sample only
 * response metadata before the driver releases the local reference block.
 */
static void ufs_complete(void *unused, struct ufs_hba *hba, struct ufshcd_lrb *lrbp)
{
	const struct utp_upiu_rsp *rsp = lrbp->ucd_rsp_ptr;
	unsigned int dw0, result, segment, len, bytes, resid;
	unsigned long flags;
	bool response, echo, tag;

	if (!lrbp->cmd || !lrbp->cmd->device ||
	    lrbp->cmd->device->lun != (SCSI_W_LUN_BASE | 0x44) || !rsp)
		return;
	dw0 = be32_to_cpu(rsp->header.dword_0);
	result = be32_to_cpu(rsp->header.dword_1) & MASK_RSP_UPIU_RESULT;
	response = dw0 >> 24 == UPIU_TRANSACTION_RESPONSE;
	echo = ((dw0 >> 8) & 0xff) == lrbp->lun;
	tag = (int)(dw0 & 0xff) == lrbp->task_tag;

	spin_lock_irqsave(&count_lock, flags);
	if (!active)
		goto out;
	counts.hooks++;
	if (response && !result) {
		counts.good++;
		counts.echoed += echo;
		counts.tagged += tag;
	}
	if (first_out != lrbp->cmd)
		goto out;
	if (pending.seen) {
		pending = (struct ufs_response){ .seen = true, .duplicate = true };
		goto out;
	}
	pending.seen = true;
	pending.lun = lrbp->lun == 0xc4;
	pending.response = response;
	pending.echo = echo;
	pending.tag = tag;
	pending.code = !(result >> 8);
	pending.check = (result & 0xff) == SAM_STAT_CHECK_CONDITION;
	if (!pending.lun || !response || !pending.check)
		goto out;

	/* Keep diagnostic fields separate from the strict match verdict.
	 * The controller may not echo all request fields on an error.
	 */
	bytes = scsi_bufflen(lrbp->cmd);
	resid = be32_to_cpu(rsp->sr.residual_transfer_count);
	segment = be32_to_cpu(rsp->header.dword_2) & MASK_RSP_UPIU_DATA_SEG_LEN;
	len = be16_to_cpu(rsp->sr.sense_data_len);
	pending.matched = echo && tag && pending.code;
	pending.underflow = dw0 & (0x20U << 16);
	pending.overflow = dw0 & (0x40U << 16);
	pending.full = bytes && bytes == resid;
	pending.zero = !resid;
	pending.sense_len = len <= UFS_SENSE_SIZE && segment == len + 2 ? len : 0;
out:
	spin_unlock_irqrestore(&count_lock, flags);
}

static void observe(struct scsi_cmnd *cmd, enum ufs_stage stage)
{
	struct scsi_sense_hdr sense = {};
	unsigned long flags;
	bool out;
	enum ufs_event event;

	/* UFS well-known LUN 0xc4, mapped to SCSI 0xc144. Dispatch
	 * can run in a worker. Do not infer the issuer from current.
	 */
	if (cmd->device->lun != (SCSI_W_LUN_BASE | 0x44))
		return;
	out = cmd->cmnd[0] == SECURITY_PROTOCOL_OUT;
	if (!out && cmd->cmnd[0] != SECURITY_PROTOCOL_IN)
		return;

	if (stage == UFS_REJECTED)
		event = UFS_REJECT;
	else if (stage == UFS_TIMED_OUT)
		event = UFS_TIMEOUT;
	else if (cmd->cmd_len != 12 || cmd->cmnd[1] != 0xec ||
		 cmd->cmnd[2] != 0 || cmd->cmnd[3] != 1 ||
		 cmd->sc_data_direction != (out ? DMA_TO_DEVICE : DMA_FROM_DEVICE))
		event = UFS_BAD_CMD;
	else if (stage == UFS_DISPATCH)
		event = out ? OUT_START : IN_START;
	else if (host_byte(cmd->result) == DID_REQUEUE)
		event = UFS_REQUEUE;
	else if (cmd->result) {
		event = UFS_STATUS;
		if (host_byte(cmd->result) == DID_OK &&
		    scsi_status_is_check_condition(cmd->result) &&
		    scsi_command_normalize_sense(cmd, &sense) &&
		    !scsi_sense_is_deferred(&sense) && sense.sense_key == UNIT_ATTENTION)
			event = out && sense.asc == 0x29 ? UFS_RESET_OUT : UFS_ATTENTION;
	} else if (scsi_get_resid(cmd))
		event = UFS_RESIDUAL;
	else
		event = out ? OUT_DONE : IN_DONE;

	spin_lock_irqsave(&count_lock, flags);
	if (active) {
		unsigned int prior = counts.first_reset;

		ufs_event(&counts, event, event == IN_DONE ? scsi_bufflen(cmd) : 0);
		if (counts.first_reset != prior && first_out == cmd) {
			unsigned int len = pending.sense_len;

			counts.reset = pending;
			counts.reset_status = cmd->result == SAM_STAT_CHECK_CONDITION;
			counts.reset_sense = cmd->sense_buffer && len >= 8 &&
				cmd->sense_buffer[7] + 8U <= len &&
				(sense.response_code == 0x72 ||
				 (sense.response_code == 0x70 && cmd->sense_buffer[7] >= 6));
			counts.reset_q0 = counts.reset_sense && !sense.ascq;
			counts.reset_one = scsi_bufflen(cmd) == 512;
		}
		first_out = NULL;
		if (event == OUT_START && !counts.errors && !counts.single &&
		    !counts.paired && !counts.outs) {
			first_out = cmd;
			pending = (struct ufs_response){};
		}
	}
	spin_unlock_irqrestore(&count_lock, flags);
}

static void start(void *unused, struct scsi_cmnd *cmd)
{
	observe(cmd, UFS_DISPATCH);
}

static void done(void *unused, struct scsi_cmnd *cmd)
{
	observe(cmd, UFS_COMPLETE);
}

static void rejected(void *unused, struct scsi_cmnd *cmd, int rc)
{
	observe(cmd, UFS_REJECTED);
}

static void timed_out(void *unused, struct scsi_cmnd *cmd)
{
	observe(cmd, UFS_TIMED_OUT);
}

static void mount_done(void *unused, struct path *path, struct vfsmount *mnt)
{
	const char *type = mnt->mnt_sb->s_type->name;
	char buf[sizeof("/data")];
	char *name;
	struct ufs_counts before;
	struct shiba_open_counts prior;
	unsigned long flags;
	bool first;

	if (strcmp(type, "f2fs") && strcmp(type, "ext4"))
		return;
	name = d_absolute_path(path, buf, sizeof(buf));
	if (IS_ERR(name) || strcmp(name, "/data"))
		return;
	spin_lock_irqsave(&count_lock, flags);
	first = active && !mounted;
	if (first) {
		mounted = true;
		prior = opens;
		opens = (struct shiba_open_counts){ .overlap = !!prior.pending };
		before = counts;
		first_out = NULL;
		counts = (struct ufs_counts){};
		if (ufs_incomplete(&before))
			ufs_event(&counts, UFS_SPLIT, 0);
	}
	spin_unlock_irqrestore(&count_lock, flags);
	if (first) {
		report_opens("before-data", &prior);
		report("before-data", &before);
	}
}

static void stop(struct work_struct *work)
{
	unsigned long flags;

	spin_lock_irqsave(&count_lock, flags);
	WRITE_ONCE(active, false);
	first_out = NULL;
	spin_unlock_irqrestore(&count_lock, flags);

	unregister_trace_android_vh_do_new_mount_fc(mount_done, NULL);
	unregister_trace_android_vh_ufs_compl_command(ufs_complete, NULL);
	unregister_trace_scsi_dispatch_cmd_timeout(timed_out, NULL);
	unregister_trace_scsi_dispatch_cmd_error(rejected, NULL);
	unregister_trace_scsi_dispatch_cmd_done(done, NULL);
	unregister_trace_scsi_dispatch_cmd_start(start, NULL);
	tracepoint_synchronize_unregister();
	report_opens(mounted ? "after-data" : "no-mount", &opens);
	report(mounted ? "after-data" : "no-mount", &counts);
}

static DECLARE_DELAYED_WORK(finish, stop);

static int __init shiba_ufs_init(void)
{
	if (register_trace_scsi_dispatch_cmd_start(start, NULL))
		goto failed;
	if (register_trace_scsi_dispatch_cmd_done(done, NULL))
		goto undo_start;
	if (register_trace_scsi_dispatch_cmd_error(rejected, NULL))
		goto undo_done;
	if (register_trace_scsi_dispatch_cmd_timeout(timed_out, NULL))
		goto undo_error;
	if (register_trace_android_vh_ufs_compl_command(ufs_complete, NULL))
		goto undo_timeout;
	if (register_trace_android_vh_do_new_mount_fc(mount_done, NULL))
		goto undo_ufs;
	spin_lock_irq(&count_lock);
	WRITE_ONCE(active, true);
	spin_unlock_irq(&count_lock);
	pr_notice("shiba-ufs armed\n");
	schedule_delayed_work(&finish, 60 * HZ);
	return 0;

undo_ufs:
	unregister_trace_android_vh_ufs_compl_command(ufs_complete, NULL);
undo_timeout:
	unregister_trace_scsi_dispatch_cmd_timeout(timed_out, NULL);
undo_error:
	unregister_trace_scsi_dispatch_cmd_error(rejected, NULL);
undo_done:
	unregister_trace_scsi_dispatch_cmd_done(done, NULL);
undo_start:
	unregister_trace_scsi_dispatch_cmd_start(start, NULL);
failed:
	pr_notice("shiba-ufs unavailable\n");
	return 0;
}
late_initcall(shiba_ufs_init);
