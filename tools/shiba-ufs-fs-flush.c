/* One checked whole-LUN flush after the fixed filesystem worker has closed DM. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/capability.h>
#include <linux/fs.h>
#include <linux/magic.h>
#include <scsi/sg.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/utsname.h>
#include <sys/vfs.h>
#include <sys/wait.h>
#include <unistd.h>

struct fs_flush_record {
	sg_io_hdr_t completion;
	unsigned char sense[96];
	int rc, saved_errno;
};

static int fs_flush_command(int fd, struct fs_flush_record *r)
{
	unsigned char cdb[10] = {0x35};
	sg_io_hdr_t h = {0};

	memset(r, 0, sizeof(*r));
	h.interface_id = 'S'; h.cmdp = cdb; h.cmd_len = sizeof(cdb);
	h.dxfer_direction = SG_DXFER_NONE;
	h.sbp = r->sense; h.mx_sb_len = sizeof(r->sense); h.timeout = 10000;
	errno = 0;
	/* Pinned sg_io waits for request/EH retirement. No retry, close/reopen,
	 * alarm or output precedes completion of this single command.
	 */
	r->rc = ioctl(fd, SG_IO, &h);
	r->saved_errno = errno;
	r->completion = h;
	return !r->rc && !r->saved_errno && !h.status && !h.masked_status &&
		!h.msg_status && !h.host_status && !h.driver_status && !h.info &&
		!h.resid && !h.sb_len_wr;
}

static int fs_flush_preflight(void)
{
	pid_t child, result;
	int status;

	child = fork();
	if (child < 0) return 0;
	if (!child) {
		execl("/bin/busybox", "busybox", "sh",
		      "/libexec/ufs-filesystem-preflight.sh", (char *)NULL);
		_exit(127);
	}
	do { result = waitpid(child, &status, 0); } while (result < 0 && errno == EINTR);
	return result == child && WIFEXITED(status) && !WEXITSTATUS(status);
}

int main(int argc, char **argv)
{
	struct __user_cap_header_struct header = { .version = _LINUX_CAPABILITY_VERSION_3 };
	struct __user_cap_data_struct caps[2] = {{0}};
	struct fs_flush_record r;
	struct utsname u;
	struct stat s;
	struct statfs fs;
	struct sigaction action = { .sa_handler = SIG_IGN };
	const char *trial = getenv("SHIBA_DEBUG_TRIAL"), *gate = "cohort";
	unsigned long long bytes = 0;
	int directory = -1, lease = -1, fd = -1, ro = 1, lbs = 0, pbs = 0, accepted = 0;
	unsigned int i;

	(void)argv;
	close(3); umask(077);
	if (argc != 1 || !trial || strcmp(trial, "mainline-ufs-filesystem-v1") ||
	    geteuid() || uname(&u) || strcmp(u.release, "7.3.0-rc7-shiba-ufs-fs1")) goto refused;
	gate = "capability";
	if (syscall(SYS_capget, &header, caps) ||
	    !(caps[CAP_SYS_RAWIO / 32].effective & (1U << (CAP_SYS_RAWIO % 32)))) goto refused;
	gate = "signal";
	sigemptyset(&action.sa_mask);
	if (sigaction(SIGPIPE, &action, NULL)) goto refused;
	gate = "ram-directory";
	directory = open("/run/shiba-ufs-filesystem", O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
	if (directory < 0 || fstat(directory, &s) || !S_ISDIR(s.st_mode) ||
	    s.st_uid || (s.st_mode & 0777) != 0700 || fstatfs(directory, &fs) ||
	    (fs.f_type != TMPFS_MAGIC && fs.f_type != RAMFS_MAGIC)) goto refused;
	gate = "one-use";
	lease = openat(directory, "flush-once", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (lease < 0) goto refused;
	if (close(lease)) goto refused;
	lease = -1;
	gate = "lun";
	fd = open("/dev/sda", O_RDONLY | O_EXCL | O_NOFOLLOW | O_CLOEXEC);
	if (fd < 0 || fstat(fd, &s) || !S_ISBLK(s.st_mode) || s.st_rdev != makedev(8, 0) ||
	    ioctl(fd, BLKROGET, &ro) || ro != 0 || ioctl(fd, BLKSSZGET, &lbs) || lbs != 4096 ||
	    ioctl(fd, BLKPBSZGET, &pbs) || pbs != 4096 || ioctl(fd, BLKGETSIZE64, &bytes) ||
	    bytes != 499490816ULL * 512) goto refused;
	gate = "preflight";
	if (!fs_flush_preflight()) goto refused;
	accepted = fs_flush_command(fd, &r);
	printf("{\"kind\":\"flush\",\"cdb\":\"35000000000000000000\",\"ioctl_rc\":%d,\"errno\":%d,"
	       "\"status\":%u,\"masked_status\":%u,\"msg_status\":%u,\"host_status\":%u,"
	       "\"driver_status\":%u,\"info\":%u,\"residual\":%d,\"sense_bytes\":%u,\"sense\":\"",
	       r.rc, r.saved_errno, r.completion.status, r.completion.masked_status,
	       r.completion.msg_status, r.completion.host_status, r.completion.driver_status,
	       r.completion.info, r.completion.resid, r.completion.sb_len_wr);
	for (i = 0; i < r.completion.sb_len_wr && i < sizeof(r.sense); i++) printf("%02x", r.sense[i]);
	printf("\",\"accepted\":%s}\n", accepted ? "true" : "false");
	goto out;
refused:
	printf("{\"kind\":\"flush\",\"phase\":\"preflight\",\"gate\":\"%s\",\"accepted\":false}\n", gate);
out:
	if (fd >= 0) close(fd);
	if (lease >= 0) close(lease);
	if (directory >= 0) close(directory);
	return accepted ? 0 : 1;
}
