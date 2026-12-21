/* SPDX-License-Identifier: GPL-2.0-only */
#include <ufs/ufshci.h>

#define be16_to_cpu(x) be16toh(x)
#define be32_to_cpu(x) be32toh(x)
#define min_t(type, a, b) ((type)(a) < (type)(b) ? (type)(a) : (type)(b))

struct ufshcd_lrb {
	struct utp_upiu_rsp *ucd_rsp_ptr;
	struct utp_transfer_req_desc *utr_descriptor_ptr;
};

/* Keep the kernel's status and sense conversion. No hardware work, error
 * dumps or timer updates are needed to exercise these completions.
 */
typedef uint32_t u32;
#define scsi_cmd_priv(cmd) ((cmd)->lrb)
#define fallthrough __attribute__((fallthrough))
#define ktime_set(s, ns) 0
#define ufshcd_eh_in_progress(hba) ((void)(hba), false)
#define schedule_work(work) assert(sizeof(#work) && false)
#define dev_err(dev, fmt, ...) do { \
	(void)(dev); \
	if (0) \
		printf(fmt, ##__VA_ARGS__); \
} while (0)
#define dev_warn(dev, ...) do { \
	(void)(dev); \
	if (0) \
		printf(__VA_ARGS__); \
} while (0)
#define ufshcd_print_evt_hist(hba) ((void)(hba))
#define ufshcd_print_host_state(hba) ((void)(hba))
#define ufshcd_hex_dump(...) ((void)0)
#define ufshcd_print_tr(...) ((void)0)
#define host_byte(result) (((result) >> 16) & 0xff)
#include "ready-status.h"
#undef scsi_cmd_priv
