// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the probe's exact CDB and call limit through the real queue policy.
 * The SCSI host, replies, and all completions remain in memory.
 */
#include <errno.h>
#include "ufs-queue.c"

typedef uint16_t u16;
typedef uint8_t u8;
enum {
	SCSI_W_LUN_BASE = 0xc100, UFS_UPIU_WLUN_ID = 0x80, UFS_UPIU_RPMB_WLUN = 0xc4,
	HZ = 250, REQ_OP_DRV_IN = 1, SAM_STAT_CHECK_CONDITION = 2, UNIT_ATTENTION = 6,
};
typedef int atomic_t;
#define ATOMIC_INIT(x) (x)
#define noinline __attribute__((noinline))
#define pr_info(...) ((void)0)
static int atomic_xchg(int *value, int next)
{
	int prior = *value;

	*value = next;
	return prior;
}

struct scsi_sense_hdr {
	u8 response_code, sense_key, asc, ascq;
};
struct scsi_exec_args {
	struct scsi_sense_hdr *sshdr;
	int *resid;
};

struct result {
	int status, resid;
	struct scsi_sense_hdr sense;
	unsigned int expected;
};
static const struct result cases[] = {
	{ .expected = 2 },
	{ 2, 0, { 0x70, 6, 0x29, 0 }, 2 },
	{ 2, 0, { 0x72, 6, 0x29, 0 }, 2 },
	{ 2, 0, { 0x71, 6, 0x29, 0 }, 1 },
	{ 2, 0, { 0x73, 6, 0x29, 0 }, 1 },
	{ 2, 0, { 0x70, 6, 0x29, 1 }, 1 },
	{ 2, 0, { 0x70, 6, 0x28, 0 }, 1 },
	{ 2, 0, { 0x70, 5, 0x29, 0 }, 1 },
	{ 0x10002, 0, { 0x70, 6, 0x29, 0 }, 1 },
	{ 0, 0, { 0x70, 6, 0x29, 0 }, 1 },
	{ .resid = 1, .expected = 1 },
	{ .status = -ETIMEDOUT, .expected = 1 },
	{ .status = 2, .expected = 1 },
};
static const struct result *reply;
static unsigned int calls;

static int scsi_execute_cmd(struct scsi_device *sdev, const unsigned char *cdb,
			    int op, void *buf, unsigned int len, int timeout, int retries,
			    const struct scsi_exec_args *args)
{
	const unsigned char tur[6] = { TEST_UNIT_READY };

	assert(++calls <= 2 && sdev->lun == 0xc144);
	assert(!memcmp(cdb, tur, sizeof(tur)) && op == REQ_OP_DRV_IN && !buf && !len);
	assert(timeout == 2 * HZ && !retries);
	assert(!rejected(cdb, sizeof(tur), DMA_NONE, 0, sdev->lun, true, false));
	assert(!*args->resid && !args->sshdr->response_code);
	*args->resid = reply->resid;
	*args->sshdr = reply->sense;
	return reply->status;
}

#include "ready-ops.h"

int main(int argc, char **argv)
{
	struct scsi_device dev = {};
	unsigned int i;

	if (argc == 1) {
		printf("%zu\n", sizeof(cases) / sizeof(*cases));
		return 0;
	}
	assert(argc == 2 && sscanf(argv[1], "%u", &i) == 1 && i < sizeof(cases) / sizeof(*cases));
	reply = &cases[i];
	shiba_ufs_ready_test(&dev);
	assert(!calls);
	dev.lun = 0xc144;
	shiba_ufs_ready_test(&dev);
	assert(calls == reply->expected);
	shiba_ufs_ready_test(&dev);
	assert(calls == reply->expected);
	return 0;
}
