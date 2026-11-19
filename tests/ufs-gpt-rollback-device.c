/* Actual production main/core, with physical syscall boundaries replaced. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/capability.h>
#include <linux/fs.h>
#include <linux/magic.h>
#include <scsi/sg.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/utsname.h>
#include <sys/vfs.h>
#include <time.h>
#include <unistd.h>

static unsigned checks;
#ifndef GPT_ROLLBACK_LEGACY_RED
static unsigned cases;
#endif
static void failed(const char *expression, unsigned line)
{
    fprintf(stderr, "FAIL line %u: %s\n", line, expression);
    exit(1);
}
#define T(x) do { checks++; if (!(x)) failed(#x, __LINE__); } while (0)
static char output[16384];
static size_t output_used;
static int capture_printf(const char *format, ...);
#ifndef GPT_ROLLBACK_LEGACY_RED
static int m_open(const char *, int, ...);
static int m_openat(int, const char *, int, ...);
static int m_close(int);
static int m_fsync(int);
static int m_fstat(int, struct stat *);
static int m_lstat(const char *, struct stat *);
static int m_fstatfs(int, struct statfs *);
static ssize_t m_read(int, void *, size_t);
static ssize_t m_pread(int, void *, size_t, off_t);
static ssize_t m_pwrite(int, const void *, size_t, off_t);
static int m_memcmp(const void *, const void *, size_t);
static int m_ioctl(int, unsigned long, ...);
static long m_syscall(long, ...);
static uid_t m_getuid(void);
static uid_t m_geteuid(void);
static int m_uname(struct utsname *);
static int m_clock_gettime(clockid_t, struct timespec *);
static int m_sigaction(int, const struct sigaction *, struct sigaction *);
static DIR *m_opendir(const char *);
static struct dirent *m_readdir(DIR *);
static int m_closedir(DIR *);
static char *m_realpath(const char *, char *);
static int m_fflush(FILE *);
#endif
#define main rollback_entry_under_test
#define printf capture_printf
#ifndef GPT_ROLLBACK_LEGACY_RED
#define open m_open
#define openat m_openat
#define close m_close
#define fsync m_fsync
#define fstat m_fstat
#define lstat m_lstat
#define fstatfs m_fstatfs
#define read m_read
#define pread m_pread
#define pwrite m_pwrite
#define memcmp m_memcmp
#define ioctl m_ioctl
#define syscall m_syscall
#define getuid m_getuid
#define geteuid m_geteuid
#define uname m_uname
#define clock_gettime m_clock_gettime
#define sigaction(...) m_sigaction(__VA_ARGS__)
#define opendir m_opendir
#define readdir m_readdir
#define closedir m_closedir
#define realpath m_realpath
#define fflush m_fflush
#include "../tools/shiba-ufs-gpt-rollback.c"
#else
#include "../tools/shiba-ufs-gpt.c"
#endif
#undef main
#undef printf
#undef open
#undef openat
#undef close
#undef fsync
#undef fstat
#undef lstat
#undef fstatfs
#undef read
#undef pread
#undef pwrite
#undef memcmp
#undef ioctl
#undef syscall
#undef getuid
#undef geteuid
#undef uname
#undef clock_gettime
#undef sigaction
#undef opendir
#undef readdir
#undef closedir
#undef realpath
#undef fflush

#ifdef GPT_ROLLBACK_LEGACY_RED
static int capture_printf(const char *format, ...)
{
    va_list args;
    va_start(args, format);
    int n = vsnprintf(output + output_used, sizeof(output) - output_used, format, args);
    va_end(args);
    T(n >= 0 && (size_t)n < sizeof(output) - output_used);
    output_used += (size_t)n;
    return n;
}
int main(void)
{
    char *args[] = {"shiba-ufs-gpt-rollback", "primary", NULL};
    T(rollback_entry_under_test(2, args) == 1);
    T(strstr(output, "\"gate\":\"bindings\"") != NULL);
    return 0;
}
#else

enum fault {
    NONE, WRONG_UID, WRONG_EUID, WRONG_TRIAL, WRONG_RELEASE, UNAME_FAILED, CAP_ADMIN, CAP_RAWIO, CAP_FAILED,
    CLOCK_FAILED, SIGNAL_FAILED, CMDLINE_BAD, META_FAILED, TEXT_CHAR, TEXT_NUL, FD3_PRESENT, FD3_CLOSE_ERROR, EXTRA_BLOCK,
    DEADLINE, LATE_DEADLINE, RAM_OWNER, RAM_MODE, RAM_FS, RAM_FLAGS, RAM_MOUNT, ONCE_EXISTS,
    FILE_OWNER, FILE_MODE, FILE_LINKED, FILE_SMALL, FILE_LARGE, FILE_CHAR, FILE_FIFO, FILE_SYMLINK,
    FILE_OTHER_FS, FILE_CHANGED, FILE_SHORT, FILE_EXTRA, HASH_PRIMARY, HASH_BACKUP,
    HASH_PROPOSED_PRIMARY, HASH_PROPOSED_BACKUP, WRONG_HCTL, WRONG_CONTROLLER, BLOCK_HOLDER,
    BLOCK_WRITABLE, PHYSICAL_MOUNT, ACTIVE_SWAP, DEVICE_CHAR, DEVICE_WRONG_RDEV, DEVICE_CHANGED,
    GRANT_CHAR, GRANT_OWNER, GRANT_FS, GRANT_MODE, GRANT_CHANGED, GRANT_UNCERTAIN_ARM,
    GRANT_LEGACY_READBACK, GRANT_CLOSE_FAILED, GRANT_SHORT_ARM, GRANT_SHORT_OFF, GRANT_SHORT_READ,
    GRANT_TRAILING_READ, GRANT_FAILED_READ, GRANT_MALFORMED_READ, GRANT_BAD_OFF_READ, CANCEL_GRANT, LATE_GRANT, WRONG_RO, WRONG_LOGICAL,
    WRONG_PHYSICAL, WRONG_BYTES, IO_ERROR, IO_TIMEOUT, IO_COMPLETION, PARTIAL_WRITE,
    CANCEL_IO, READBACK_CORRUPT, CLOSE_LUN, CLOSE_GRANT, OUTPUT_FLUSH, VERIFY_GRANT_CHANGED,
    VERIFY_GRANT_CANCEL, VERIFY_CLOSE_CANCEL, OTHER_GRANT, DEVICE_BUSY,
    CANCEL_WRITE_VALIDATION, CANCEL_ADMISSION_CLOCK
};
enum { VERIFY_ONLY = 3, BACKUP_MARKER = 4, FORWARD_APPLY = 5 };

#ifdef GPT_FORWARD_PRIMARY_CRC_PILOT
#define EXPECTED_FORWARD_COMMAND "invalidate-primary-crc"
#define EXPECTED_FORWARD_RELEASE "7.3.0-rc7-shiba-gpt-primary-header-pilot1"
#define EXPECTED_FORWARD_TRIAL "mainline-gpt-primary-crc-pilot-v1"
#define EXPECTED_FORWARD_RAM "/run/shiba-gpt-primary-crc-pilot"
#define EXPECTED_FORWARD_KIND "shiba-ufs-gpt-primary-crc-pilot-v1"
#define EXPECTED_FORWARD_FIELD "primary_crc_only_verified"
static const uint64_t forward_lbas[] = {1};
#elif defined(GPT_FORWARD_PRIMARY_HEADER_PILOT)
#define EXPECTED_FORWARD_COMMAND "widen-primary"
#define EXPECTED_FORWARD_RELEASE "7.3.0-rc7-shiba-gpt-primary-header-pilot1"
#define EXPECTED_FORWARD_TRIAL "mainline-gpt-primary-header-pilot-v1"
#define EXPECTED_FORWARD_RAM "/run/shiba-gpt-primary-header-pilot"
#define EXPECTED_FORWARD_KIND "shiba-ufs-gpt-primary-header-pilot-v1"
#define EXPECTED_FORWARD_FIELD "widened_primary_verified"
static const uint64_t forward_lbas[] = {1};
#else
#define EXPECTED_FORWARD_COMMAND "apply"
#define EXPECTED_FORWARD_RELEASE "7.3.0-rc7-shiba-gpt-header-first1"
#define EXPECTED_FORWARD_TRIAL "mainline-gpt-forward-v1"
#define EXPECTED_FORWARD_RAM "/run/shiba-gpt-forward"
#define EXPECTED_FORWARD_KIND "shiba-ufs-gpt-forward-v1"
#define EXPECTED_FORWARD_FIELD "proposed_pair_verified"
static const uint64_t forward_lbas[] = {62436351, 1, 62436348, 3};
#endif
enum {
    FORWARD_STEPS = sizeof(forward_lbas) / sizeof(forward_lbas[0]),
    FORWARD_COMMANDS = 4 + 4 * FORWARD_STEPS,
};
enum fd_kind { UNUSED, RAM_DIRECTORY, ASSET_META, ASSET, DEVICE_META, DEVICE, GRANT_META, GRANT, LEASE, TEXT_META, TEXT };
struct model_fd { enum fd_kind kind; size_t offset; char path[PATH_MAX]; };
struct model_dir { int used; unsigned index; char path[PATH_MAX]; struct dirent entry; };
static struct {
    enum fault fault;
    unsigned fault_index, completion_field;
    unsigned ordinary_device_opens, ordinary_asset_opens, ordinary_grant_opens, ordinary_text_opens;
    unsigned arm_calls, off_calls, io_calls, writes, flushes, signal_calls;
    unsigned close_failures, output_flushes, fd3_closes;
    int active, grant_role, role, no_op, payload_compared;
    struct model_fd fds[128];
    struct model_dir dirs[16];
    unsigned char archives[ROLLBACK_ASSET_BYTES], live[GPT_ROLLBACK_PAIR_BYTES];
} model;
static unsigned char fixture[ROLLBACK_ASSET_BYTES];

static int m_memcmp(const void *a, const void *b, size_t bytes)
{
    int result = memcmp(a, b, bytes);
    if (!result && bytes == 4096 && model.arm_calls == 1 && !model.off_calls && model.io_calls == 4) {
        model.payload_compared = 1;
        if (model.fault == CANCEL_WRITE_VALIDATION)
            rollback_abort(SIGTERM);
    }
    return result;
}

static unsigned owned_fds(void)
{
    unsigned n = 0;
    for (unsigned i = 10; i < 128; i++) n += model.fds[i].kind != UNUSED;
    return n;
}
static int capture_printf(const char *format, ...)
{
    T(!model.active && !owned_fds());
    va_list args;
    va_start(args, format);
    int n = vsnprintf(output + output_used, sizeof(output) - output_used, format, args);
    va_end(args);
    T(n >= 0 && (size_t)n < sizeof(output) - output_used);
    output_used += (size_t)n;
    return n;
}
static int m_fflush(FILE *stream)
{
    T(stream == stdout && !model.active && !owned_fds());
    model.output_flushes++;
    if (model.fault == OUTPUT_FLUSH) { errno = EIO; return EOF; }
    return 0;
}
static int new_fd(enum fd_kind kind, const char *path)
{
    for (unsigned i = 10; i < 128; i++) {
        if (model.fds[i].kind) continue;
        model.fds[i].kind = kind;
        model.fds[i].offset = 0;
        T(strlen(path) < sizeof(model.fds[i].path));
        strcpy(model.fds[i].path, path);
        return (int)i;
    }
    T(0);
    return -1;
}
static struct model_fd *fd_info(int fd)
{
    T(fd >= 10 && fd < 128 && model.fds[fd].kind != UNUSED);
    return &model.fds[fd];
}
static int m_open(const char *path, int flags, ...)
{
    T(flags & O_CLOEXEC);
    if (!strcmp(path, GPT_DEVICE_RAM)) {
        T((flags & (O_DIRECTORY | O_NOFOLLOW)) == (O_DIRECTORY | O_NOFOLLOW));
        return new_fd(RAM_DIRECTORY, path);
    }
    if (!strcmp(path, "/dev/sda")) {
        T((flags & (O_PATH | O_NOFOLLOW)) == (O_PATH | O_NOFOLLOW));
        return new_fd(DEVICE_META, path);
    }
    if (!strcmp(path, GPT_DEVICE_GRANT)) {
        T((flags & (O_PATH | O_NOFOLLOW)) == (O_PATH | O_NOFOLLOW));
        return new_fd(GRANT_META, path);
    }
    int meta, consumed = 0;
    if (sscanf(path, "/proc/self/fd/%d%n", &meta, &consumed) == 1 && !path[consumed]) {
        enum fd_kind kind = fd_info(meta)->kind;
        if (kind == DEVICE_META) {
            T((flags & O_ACCMODE) == O_RDONLY && (flags & O_EXCL));
            model.ordinary_device_opens++;
            if (model.fault == DEVICE_BUSY) { errno = EBUSY; return -1; }
            return new_fd(DEVICE, path);
        }
        if (kind == ASSET_META) {
            T((flags & O_ACCMODE) == O_RDONLY);
            model.ordinary_asset_opens++;
            return new_fd(ASSET, path);
        }
        if (kind == TEXT_META) {
            T((flags & O_ACCMODE) == O_RDONLY);
            model.ordinary_text_opens++;
            return new_fd(TEXT, fd_info(meta)->path);
        }
        int mode = model.role == VERIFY_ONLY ? O_RDONLY : O_RDWR;
        T(kind == GRANT_META && (flags & O_ACCMODE) == mode);
        model.ordinary_grant_opens++;
        return new_fd(GRANT, path);
    }
    T(!strncmp(path, "/proc/", 6) || !strncmp(path, "/sys/", 5));
    T((flags & O_NOFOLLOW) && (flags & O_PATH));
    return new_fd(TEXT_META, path);
}
static int m_openat(int directory, const char *name, int flags, ...)
{
    T(fd_info(directory)->kind == RAM_DIRECTORY && (flags & O_NOFOLLOW) && (flags & O_CLOEXEC));
    if (!strcmp(name, "worker-once")) {
        T((flags & (O_WRONLY | O_CREAT | O_EXCL)) == (O_WRONLY | O_CREAT | O_EXCL));
        va_list args;
        va_start(args, flags);
        T(va_arg(args, int) == 0400);
        va_end(args);
        if (model.fault == ONCE_EXISTS) { errno = EEXIST; return -1; }
        return new_fd(LEASE, name);
    }
    T(!strcmp(name, "archives.bin") && (flags & O_PATH));
    return new_fd(ASSET_META, name);
}
static int m_close(int fd)
{
    if (fd == 3) {
        model.fd3_closes++;
        if (model.fault == FD3_PRESENT) return 0;
        errno = model.fault == FD3_CLOSE_ERROR ? EIO : EBADF;
        return -1;
    }
    struct model_fd *f = fd_info(fd);
    enum fd_kind kind = f->kind;
    T(!model.active);
    if ((kind == DEVICE || kind == GRANT) && model.arm_calls) T(model.off_calls == 1);
    if (model.fault == VERIFY_CLOSE_CANCEL && kind == DEVICE) rollback_abort(SIGTERM);
    f->kind = UNUSED;
    if ((model.fault == CLOSE_LUN && kind == DEVICE) || (model.fault == CLOSE_GRANT && kind == GRANT)) {
        model.close_failures++;
        errno = EIO;
        return -1;
    }
    return 0;
}
static int m_fsync(int fd)
{
    T(fd_info(fd)->kind == LEASE || fd_info(fd)->kind == RAM_DIRECTORY);
    return 0;
}
static int m_fstat(int fd, struct stat *s)
{
    struct model_fd *f = fd_info(fd);
    memset(s, 0, sizeof(*s));
    s->st_uid = s->st_gid = 0;
    s->st_nlink = 1;
    s->st_mtim.tv_sec = s->st_ctim.tv_sec = 1;
    if (f->kind == RAM_DIRECTORY) {
        s->st_dev = 17; s->st_ino = 100; s->st_mode = S_IFDIR | 0700;
        if (model.fault == RAM_OWNER) s->st_uid = 1000;
        if (model.fault == RAM_MODE) s->st_mode = S_IFDIR | 0755;
    } else if (f->kind == ASSET_META || f->kind == ASSET) {
        s->st_dev = 17; s->st_ino = 101; s->st_mode = S_IFREG | 0400;
        s->st_size = ROLLBACK_ASSET_BYTES;
        if (model.fault == FILE_OWNER) s->st_uid = 1000;
        if (model.fault == FILE_MODE) s->st_mode = S_IFREG | 0600;
        if (model.fault == FILE_LINKED) s->st_nlink = 2;
        if (model.fault == FILE_SMALL) s->st_size--;
        if (model.fault == FILE_LARGE) s->st_size++;
        if (model.fault == FILE_CHAR) s->st_mode = S_IFCHR | 0400;
        if (model.fault == FILE_FIFO) s->st_mode = S_IFIFO | 0400;
        if (model.fault == FILE_SYMLINK) s->st_mode = S_IFLNK | 0400;
        if (model.fault == FILE_CHANGED && f->kind == ASSET && f->offset >= ROLLBACK_ASSET_BYTES) s->st_mtim.tv_sec++;
    } else if (f->kind == DEVICE_META || f->kind == DEVICE) {
        s->st_dev = 19; s->st_ino = 102; s->st_mode = S_IFBLK | 0600; s->st_rdev = makedev(8, 0);
        if (model.fault == DEVICE_CHAR) { s->st_mode = S_IFCHR | 0600; s->st_rdev = makedev(10, 130); }
        if (model.fault == DEVICE_WRONG_RDEV) s->st_rdev = makedev(8, 16);
        if (model.fault == DEVICE_CHANGED && f->kind == DEVICE) s->st_ino++;
    } else if (f->kind == GRANT_META || f->kind == GRANT) {
        s->st_dev = 18; s->st_ino = 103; s->st_mode = S_IFREG | 0644; s->st_size = 4096;
        if (model.fault == GRANT_CHAR) s->st_mode = S_IFCHR | 0644;
        if (model.fault == GRANT_OWNER) s->st_uid = 1000;
        if (model.fault == GRANT_MODE) s->st_mode = S_IFREG | 0666;
        if (model.fault == GRANT_CHANGED && f->kind == GRANT) s->st_ino++;
    } else {
        s->st_mode = S_IFREG | 0444;
        if (model.fault == TEXT_CHAR) s->st_mode = S_IFCHR | 0444;
    }
    return model.fault == META_FAILED ? -1 : 0;
}
static int m_fstatfs(int fd, struct statfs *fs)
{
    struct model_fd *f = fd_info(fd);
    memset(fs, 0, sizeof(*fs));
    if (f->kind == RAM_DIRECTORY || f->kind == ASSET_META || f->kind == ASSET || f->kind == LEASE) {
        fs->f_type = TMPFS_MAGIC; fs->f_flags = ST_NODEV | ST_NOSUID | ST_NOEXEC;
        memset(&fs->f_fsid, 17, sizeof(fs->f_fsid));
        if (model.fault == RAM_FS) fs->f_type = RAMFS_MAGIC;
        if (model.fault == RAM_FLAGS) fs->f_flags &= ~ST_NODEV;
        if (model.fault == FILE_OTHER_FS && f->kind == ASSET) memset(&fs->f_fsid, 18, sizeof(fs->f_fsid));
    } else {
        fs->f_type = (f->kind == TEXT || f->kind == TEXT_META) && !strncmp(f->path, "/proc/", 6) ? PROC_SUPER_MAGIC : SYSFS_MAGIC;
        if (model.fault == GRANT_FS && f->kind == GRANT_META) fs->f_type = TMPFS_MAGIC;
    }
    return 0;
}
static const char *text_for(const char *path)
{
    if (!strcmp(path, "/proc/cmdline")) return model.fault == CMDLINE_BAD ?
        "gpt=1 shiba_trial=" GPT_DEVICE_TRIAL "\n" : "reboot=warm gpt shiba_trial=" GPT_DEVICE_TRIAL "\n";
    if (!strcmp(path, "/proc/self/mountinfo")) return model.fault == RAM_MOUNT ?
        "17 1 0:17 / " GPT_DEVICE_RAM " rw,nosuid,noexec - tmpfs tmpfs rw\n" :
        "17 1 0:17 / " GPT_DEVICE_RAM " rw,nodev,nosuid,noexec - tmpfs tmpfs rw\n";
    if (!strcmp(path, "/proc/self/mounts")) return model.fault == PHYSICAL_MOUNT ?
        "/dev/sda34 /root ext4 ro 0 0\n" :
        "rootfs / rootfs rw 0 0\ntmpfs /run tmpfs rw,nodev,nosuid,noexec 0 0\n"
        "devtmpfs /dev devtmpfs rw 0 0\nproc /proc proc rw 0 0\nsysfs /sys sysfs rw 0 0\n"
        "devpts /dev/pts devpts rw 0 0\nconfigfs /sys/kernel/config configfs rw 0 0\n";
    if (!strcmp(path, "/proc/swaps")) return model.fault == ACTIVE_SWAP ?
        "Filename Type Size Used Priority\n/dev/sda34 partition 1 0 -1\n" : "Filename Type Size Used Priority\n";
    if (!strcmp(path, "/sys/class/block/sda/dev")) return "8:0\n";
    if (!strcmp(path, "/sys/class/block/sda/size")) return "499490816\n";
    if (strstr(path, "/queue/")) return "4096\n";
    if (strstr(path, "/ro")) return model.fault == BLOCK_WRITABLE ? "0\n" : "1\n";
    T(0);
    return "";
}
static ssize_t m_read(int fd, void *buffer, size_t count)
{
    struct model_fd *f = fd_info(fd);
    if (f->kind == ASSET) {
        size_t size = ROLLBACK_ASSET_BYTES - (model.fault == FILE_SHORT ? 1 : 0);
        if (f->offset >= size) {
            if (model.fault == FILE_EXTRA && f->offset == size && count) { *(char *)buffer = 'x'; f->offset++; return 1; }
            return 0;
        }
        if (count > size - f->offset) count = size - f->offset;
        memcpy(buffer, model.archives + f->offset, count); f->offset += count;
        return (ssize_t)count;
    }
    T(f->kind == TEXT);
    static const char nul_text[] = "gpt shiba_trial=" GPT_DEVICE_TRIAL "\0 gpt\n";
    const char *text = model.fault == TEXT_NUL && !strcmp(f->path, "/proc/cmdline") ? nul_text : text_for(f->path);
    size_t length = text == nul_text ? sizeof(nul_text) - 1 : strlen(text);
    if (f->offset >= length) return 0;
    if (count > length - f->offset) count = length - f->offset;
    memcpy(buffer, text + f->offset, count); f->offset += count;
    return (ssize_t)count;
}
static ssize_t m_pread(int fd, void *buffer, size_t count, off_t offset)
{
    T(fd_info(fd)->kind == GRANT && offset >= 0);
    const char *text = model.grant_role == FORWARD_APPLY ? "1\n" :
        model.grant_role == GPT_REPAIR_PRIMARY ? "primary\n" : model.grant_role == GPT_REPAIR_BACKUP ? "backup\n" : "0\n";
    if (model.arm_calls && !model.off_calls) {
        if (model.fault == GRANT_LEGACY_READBACK) text = model.role == FORWARD_APPLY ? "primary\n" : "1\n";
        if (model.fault == GRANT_MALFORMED_READ) text = "PRIMARY\n";
        if (model.fault == GRANT_TRAILING_READ) text = model.role == FORWARD_APPLY ? "1\nx" : "primary\nx";
        if (model.fault == GRANT_SHORT_READ) text = model.role == FORWARD_APPLY ? "1" : "primar";
    }
    if (model.fault == GRANT_BAD_OFF_READ && model.off_calls) text = "primary\n";
    if (model.fault == VERIFY_GRANT_CHANGED && model.io_calls == 4) text = "primary\n";
    if (model.fault == VERIFY_GRANT_CANCEL && model.io_calls == 4) rollback_abort(SIGTERM);
    size_t size = strlen(text);
    if ((uint64_t)offset >= size) return 0;
    if (count > size - (size_t)offset) count = size - (size_t)offset;
    memcpy(buffer, text + offset, count);
    if (model.fault == GRANT_FAILED_READ && model.arm_calls && !model.off_calls) { errno = EIO; return -1; }
    return (ssize_t)count;
}
static ssize_t m_pwrite(int fd, const void *buffer, size_t count, off_t offset)
{
    T(fd_info(fd)->kind == GRANT && !model.active && offset == 0);
    int write_role = model.role == BACKUP_MARKER ? GPT_REPAIR_BACKUP : model.role;
    if (count == 2 && !memcmp(buffer, "0\n", 2)) {
        model.off_calls++;
        T(model.off_calls == 1);
        model.grant_role = 0;
        if (model.fault == GRANT_CLOSE_FAILED) { model.grant_role = write_role; errno = EIO; return -1; }
        if (model.fault == GRANT_SHORT_OFF) return 1;
    } else {
        T((write_role == GPT_REPAIR_PRIMARY && count == 8 && !memcmp(buffer, "primary\n", 8)) ||
          (write_role == GPT_REPAIR_BACKUP && count == 7 && !memcmp(buffer, "backup\n", 7)) ||
          (write_role == FORWARD_APPLY && count == 2 && !memcmp(buffer, "1\n", 2)));
        model.arm_calls++;
        T(model.arm_calls == 1);
        model.grant_role = write_role;
        if (model.fault == CANCEL_GRANT) rollback_abort(SIGTERM);
        if (model.fault == GRANT_UNCERTAIN_ARM) { errno = EIO; return -1; }
        if (model.fault == GRANT_SHORT_ARM) return (ssize_t)count - 1;
    }
    return (ssize_t)count;
}
static int m_ioctl(int fd, unsigned long request, ...)
{
    T(fd_info(fd)->kind == DEVICE);
    va_list args;
    va_start(args, request);
    void *pointer = va_arg(args, void *);
    va_end(args);
    if (request == BLKROGET) { *(int *)pointer = model.fault == WRONG_RO ? 0 : 1; return 0; }
    if (request == BLKSSZGET) { *(int *)pointer = model.fault == WRONG_LOGICAL ? 512 : 4096; return 0; }
    if (request == BLKPBSZGET) { *(int *)pointer = model.fault == WRONG_PHYSICAL ? 512 : 4096; return 0; }
    if (request == BLKGETSIZE64) { *(uint64_t *)pointer = ROLLBACK_BYTES - (model.fault == WRONG_BYTES ? 4096 : 0); return 0; }
    T(request == SG_IO && !model.active);
    sg_io_hdr_t *h = pointer;
    T(h->interface_id == 'S' && h->timeout == 10000 && h->sbp && h->mx_sb_len == 96);
    model.active = 1;
    model.io_calls++;
    const int forward = model.role == FORWARD_APPLY;
    T(model.io_calls <= (forward ? FORWARD_COMMANDS : 14));
    if (forward) {
        unsigned call = model.io_calls - 1;
        static const unsigned char step[] = {0x8a, 0x35, 0x88, 0x88};
        T(h->cmdp[0] == (call < 4 ? 0x88 : step[call % 4]));
        T(model.grant_role == (call < 4 ? 0 : FORWARD_APPLY));
    }
    uint64_t lba = 0;
    if (h->cmdp[0] == 0x35) {
        T(h->cmd_len == 10 && h->dxfer_direction == SG_DXFER_NONE && !h->dxferp && !h->dxfer_len);
        model.flushes++;
        if (model.role == BACKUP_MARKER) T(model.flushes == 1);
    } else {
        T(h->cmd_len == 16 && h->dxferp && h->dxfer_len && h->dxfer_len <= GPT_PRIMARY_BYTES);
        for (unsigned i = 0; i < 8; i++) lba = (lba << 8) | h->cmdp[2 + i];
        uint64_t offset;
        if (lba < 6) offset = lba * 4096;
        else { T(lba >= GPT_REPAIR_BACKUP_LBA); offset = GPT_PRIMARY_BYTES + (lba - GPT_REPAIR_BACKUP_LBA) * 4096; }
        T(offset + h->dxfer_len <= GPT_ROLLBACK_PAIR_BYTES);
        if (h->cmdp[0] == 0x88) {
            T(h->dxfer_direction == SG_DXFER_FROM_DEV);
            if (forward) {
                int backup = !(model.io_calls % 2);
                T(lba == (backup ? 62436347 : 0));
                T(h->dxfer_len == (backup ? GPT_BACKUP_BYTES : GPT_PRIMARY_BYTES));
            }
            memcpy(h->dxferp, model.live + offset, h->dxfer_len);
            if (model.fault == READBACK_CORRUPT &&
                model.io_calls == (forward ? model.fault_index : 7)) ((unsigned char *)h->dxferp)[0] ^= 1;
        } else {
            T(h->cmdp[0] == 0x8a && h->dxfer_direction == SG_DXFER_TO_DEV && h->dxfer_len == 4096);
            int write_role = model.role == BACKUP_MARKER ? GPT_REPAIR_BACKUP : model.role;
            T(model.grant_role == write_role);
            model.writes++;
            if (forward) {
                T(model.writes <= FORWARD_STEPS && lba == forward_lbas[model.writes - 1]);
                T(!memcmp(h->dxferp, fixture + GPT_ROLLBACK_PAIR_BYTES + offset, 4096));
            } else {
                T(model.writes <= 2 && lba == (write_role == GPT_REPAIR_PRIMARY ? (model.writes == 1 ? 3 : 1) :
                  (model.writes == 1 ? GPT_REPAIR_BACKUP_LBA + 1 : GPT_REPAIR_TOTAL_BLOCKS - 1)));
            }
            if (model.role == BACKUP_MARKER) {
                unsigned char expected[4096];
                T(model.writes == 1 && lba == 62436348);
                memcpy(expected, fixture + GPT_PRIMARY_BYTES + 4096, sizeof(expected));
                T(expected[312] == 0);
                expected[312] = 'n';
                T(!memcmp(h->dxferp, expected, sizeof(expected)));
            }
            size_t amount = model.fault == PARTIAL_WRITE && model.writes == 1 ? (forward ? 83 : 2048) : 4096;
            memcpy(model.live + offset, h->dxferp, amount);
            if (amount != 4096) { model.active = 0; errno = EIO; return -1; }
        }
    }
    if (model.fault == CANCEL_IO && model.io_calls == model.fault_index) rollback_abort(SIGTERM);
    if ((model.fault == IO_ERROR || model.fault == IO_TIMEOUT) && model.io_calls == model.fault_index) {
        model.active = 0; errno = model.fault == IO_TIMEOUT ? ETIMEDOUT : EIO; return -1;
    }
    if (model.fault == IO_COMPLETION && model.io_calls == model.fault_index) {
        switch (model.completion_field) {
        case 0: h->status = 1; break;
        case 1: h->masked_status = 1; break;
        case 2: h->msg_status = 1; break;
        case 3: h->host_status = 1; break;
        case 4: h->driver_status = 1; break;
        case 5: h->info = 1; break;
        case 6: h->resid = 1; break;
        case 7: h->resid = -1; break;
        case 8: h->sb_len_wr = 1; break;
        case 9: errno = EIO; break;
        default: T(0);
        }
    }
    model.active = 0;
    return 0;
}
static long m_syscall(long number, ...)
{
    T(number == SYS_capget);
    va_list args;
    va_start(args, number);
    struct __user_cap_header_struct *header = va_arg(args, void *);
    struct __user_cap_data_struct *caps = va_arg(args, void *);
    va_end(args);
    T(header->version == _LINUX_CAPABILITY_VERSION_3);
    caps[0].effective = (1U << CAP_SYS_ADMIN) | (1U << CAP_SYS_RAWIO);
    if (model.fault == CAP_ADMIN) caps[0].effective &= ~(1U << CAP_SYS_ADMIN);
    if (model.fault == CAP_RAWIO) caps[0].effective &= ~(1U << CAP_SYS_RAWIO);
    if (model.fault == CAP_FAILED) { errno = EIO; return -1; }
    return 0;
}
static uid_t m_getuid(void) { return model.fault == WRONG_UID ? 1000 : 0; }
static uid_t m_geteuid(void) { return model.fault == WRONG_EUID ? 1000 : 0; }
static int m_uname(struct utsname *u)
{
    memset(u, 0, sizeof(*u));
    strcpy(u->release, model.fault == WRONG_RELEASE ?
           (GPT_DEVICE_HEADER_FIRST ? "7.3.0-rc7-shiba-gpt-rollback1" : "wrong") : GPT_DEVICE_RELEASE);
    return model.fault == UNAME_FAILED ? -1 : 0;
}
static int m_clock_gettime(clockid_t id, struct timespec *t)
{
    T(id == CLOCK_BOOTTIME);
    if (model.fault == CANCEL_ADMISSION_CLOCK && model.payload_compared)
        rollback_abort(SIGTERM);
    t->tv_sec = model.fault == DEADLINE || (model.fault == LATE_DEADLINE && model.io_calls >= 4) ||
        (model.fault == LATE_GRANT && model.arm_calls) ? 300 : 30;
    t->tv_nsec = 0;
    return model.fault == CLOCK_FAILED ? -1 : 0;
}
static int m_sigaction(int number, const struct sigaction *action, struct sigaction *old)
{
    T(!old && (number == SIGTERM || number == SIGINT || number == SIGHUP || number == SIGPIPE));
    T(action->sa_handler == (number == SIGPIPE ? SIG_IGN : rollback_abort));
    model.signal_calls++;
    return model.fault == SIGNAL_FAILED ? -1 : 0;
}
static int m_lstat(const char *path, struct stat *s)
{
    memset(s, 0, sizeof(*s));
    if (model.fault == OTHER_GRANT && !strcmp(path, GPT_DEVICE_GRANT_DIR GPT_DEVICE_OTHER_GRANT)) {
        s->st_mode = S_IFREG | 0644;
        return 0;
    }
    if (!strcmp(path, "/sys/devices/ufs/of_node")) { s->st_mode = S_IFLNK | 0777; return 0; }
    if (strstr(path, "/partition") && (strstr(path, "sda34/") || strstr(path, "sda35/"))) {
        s->st_mode = S_IFREG | 0444;
        return 0;
    }
    errno = ENOENT;
    return -1;
}
static char *m_realpath(const char *path, char *out)
{
    const char *result = NULL;
    if (!strcmp(path, "/sys/class/block/sda")) result = "/sys/devices/ufs/host0/target0:0:0/0:0:0:0/block/sda";
    else if (!strcmp(path, "/sys/class/block/sda/device")) result = model.fault == WRONG_HCTL ?
        "/sys/devices/ufs/host0/target0:0:0/0:0:0:1" : "/sys/devices/ufs/host0/target0:0:0/0:0:0:0";
    else if (!strcmp(path, "/sys/devices/ufs/of_node")) result = "/sys/firmware/devicetree/base/shiba-ufs-handoff/ufs@13200000";
    else if (!strcmp(path, "/sys/devices/ufs/driver")) result = model.fault == WRONG_CONTROLLER ?
        "/sys/bus/platform/drivers/other" : "/sys/bus/platform/drivers/exynos-ufshc";
    if (!result) { errno = ENOENT; return NULL; }
    strcpy(out, result);
    return out;
}
static DIR *m_opendir(const char *path)
{
    T(!strcmp(path, "/sys/class/block") || strstr(path, "/holders"));
    for (unsigned i = 0; i < 16; i++) {
        if (model.dirs[i].used) continue;
        memset(&model.dirs[i], 0, sizeof(model.dirs[i]));
        model.dirs[i].used = 1;
        strcpy(model.dirs[i].path, path);
        return (DIR *)&model.dirs[i];
    }
    T(0);
    return NULL;
}
static struct dirent *m_readdir(DIR *directory)
{
    struct model_dir *d = (struct model_dir *)directory;
    const char *blocks[] = {"sda", "sda34", "sda35", "sdb", "sdc", "sdd"};
    const char *name;
    T(d->used);
    if (!strcmp(d->path, "/sys/class/block")) {
        if (d->index >= 6) {
            if (model.fault == EXTRA_BLOCK && d->index++ == 6) name = "loop0";
            else { errno = 0; return NULL; }
        } else name = blocks[d->index++];
    } else {
        if (model.fault == BLOCK_HOLDER && d->index++ == 0) name = "foreign";
        else { errno = 0; return NULL; }
    }
    memset(&d->entry, 0, sizeof(d->entry));
    strcpy(d->entry.d_name, name);
    return &d->entry;
}
static int m_closedir(DIR *directory)
{
    struct model_dir *d = (struct model_dir *)directory;
    T(d->used);
    d->used = 0;
    return 0;
}
static void reset_model(enum fault fault, int role, int mode)
{
    memset(&model, 0, sizeof(model));
    memset(output, 0, sizeof(output)); output_used = 0;
    rollback_abort_requested = 0;
    model.fault = fault; model.role = role; model.no_op = mode == 0;
    memcpy(model.archives, fixture, sizeof(fixture));
    memcpy(model.live, fixture, GPT_ROLLBACK_PAIR_BYTES);
    if (mode == 1) memcpy(model.live, fixture + GPT_ROLLBACK_PAIR_BYTES, GPT_ROLLBACK_PAIR_BYTES);
    if (mode == 2) {
#ifdef GPT_FORWARD_PRIMARY_CRC_PILOT
        model.live[GPT_PRIMARY_BYTES] ^= 1;
#else
        memcpy(model.live + GPT_PRIMARY_BYTES, fixture + GPT_ROLLBACK_PAIR_BYTES + GPT_PRIMARY_BYTES, GPT_BACKUP_BYTES);
#endif
    }
    if (mode == 3) memcpy(model.live, fixture + GPT_ROLLBACK_PAIR_BYTES, GPT_PRIMARY_BYTES);
    if (fault >= HASH_PRIMARY && fault <= HASH_PROPOSED_BACKUP) {
        const unsigned offsets[] = {0, GPT_PRIMARY_BYTES, GPT_ROLLBACK_PAIR_BYTES, GPT_ROLLBACK_PAIR_BYTES + GPT_PRIMARY_BYTES};
        model.archives[offsets[fault - HASH_PRIMARY]] ^= 1;
    }
    T(!setenv("SHIBA_DEBUG_TRIAL", fault == WRONG_TRIAL ?
              (GPT_DEVICE_HEADER_FIRST ? "mainline-gpt-rollback-v1" : "wrong") : GPT_DEVICE_TRIAL, 1));
}
static void entry_test(enum fault fault, int role, int mode, int accepted, int pair, unsigned index, unsigned completion)
{
    reset_model(fault, role, mode);
    model.fault_index = index;
    model.completion_field = completion;
    unsigned char before[GPT_ROLLBACK_PAIR_BYTES];
    memcpy(before, model.live, sizeof(before));
    const int forward = role == FORWARD_APPLY;
    char *args[] = {"shiba-ufs-gpt-rollback", forward ? EXPECTED_FORWARD_COMMAND :
                    role == GPT_REPAIR_PRIMARY ? "primary" : "backup", NULL};
    int rc = rollback_entry_under_test(2, args);
    cases++;
    T((rc == 0) == accepted);
    T(strstr(output, accepted || fault == OUTPUT_FLUSH ? "\"accepted\":true" : "\"accepted\":false"));
    if (forward) {
        T(strstr(output, "\"kind\":\"" EXPECTED_FORWARD_KIND "\""));
        T(strstr(output, "\"role\":\"" EXPECTED_FORWARD_COMMAND "\""));
        T(strstr(output, pair ? "\"" EXPECTED_FORWARD_FIELD "\":true" :
                                "\"" EXPECTED_FORWARD_FIELD "\":false"));
    } else {
        T(strstr(output, pair ? "\"pair_restored\":1" : "\"pair_restored\":0"));
    }
    T(strstr(output, "\"quarantine_required\":true"));
    T(strstr(output, forward && model.close_failures ? "\"io_retired\":false" : "\"io_retired\":true"));
    T(!owned_fds() && !model.active && model.output_flushes == 1 && model.fd3_closes == 1);
    if (!forward) {
        unsigned peer_start = role == GPT_REPAIR_PRIMARY ? GPT_PRIMARY_BYTES : 0;
        unsigned peer_size = role == GPT_REPAIR_PRIMARY ? GPT_BACKUP_BYTES : GPT_PRIMARY_BYTES;
        T(!memcmp(model.live + peer_start, before + peer_start, peer_size));
    }
    if (forward && !accepted && fault != OUTPUT_FLUSH && model.writes)
        T(strstr(output, "\"needs_recovery\":true"));
    if (fault == PARTIAL_WRITE) T(memcmp(model.live, before, sizeof(before)) != 0);
    if (fault == IO_ERROR || fault == IO_TIMEOUT || fault == CANCEL_IO) T(model.io_calls == index);
    if (fault == IO_COMPLETION || (forward && fault == READBACK_CORRUPT)) T(model.io_calls == index);
    if (fault == DEVICE_CHAR || fault == DEVICE_WRONG_RDEV) T(!model.ordinary_device_opens);
    if (fault == TEXT_CHAR) T(!model.ordinary_text_opens && !model.ordinary_device_opens);
    if (model.io_calls) T(model.ordinary_device_opens == 1);
    if (fault == GRANT_CHAR || fault == GRANT_OWNER || fault == GRANT_FS || fault == GRANT_MODE)
        T(!model.ordinary_grant_opens && !model.ordinary_device_opens);
    if (fault == FILE_CHAR || fault == FILE_FIFO || fault == FILE_SYMLINK) T(!model.ordinary_asset_opens);
    if (model.arm_calls) T(model.off_calls == 1);
    if (fault == CLOSE_LUN || fault == CLOSE_GRANT) T(model.close_failures == 1 && strstr(output, "\"close_errors\":1"));
    if (forward && (accepted || fault == OUTPUT_FLUSH)) {
        T(model.io_calls == FORWARD_COMMANDS && model.writes == FORWARD_STEPS &&
          model.flushes == FORWARD_STEPS && model.arm_calls == 1 && model.off_calls == 1);
#ifdef GPT_FORWARD_PRIMARY_HEADER_PILOT
        memcpy(before + 4096, fixture + GPT_ROLLBACK_PAIR_BYTES + 4096, 4096);
        T(!memcmp(model.live, before, sizeof(before)));
#else
        T(!memcmp(model.live, fixture + GPT_ROLLBACK_PAIR_BYTES, GPT_ROLLBACK_PAIR_BYTES));
#endif
    } else if ((accepted || fault == OUTPUT_FLUSH) && mode) {
        T(model.io_calls == 14 && model.writes == 2 && model.flushes == 2 && model.arm_calls == 1 && model.off_calls == 1);
    }
    if (!forward && accepted && !mode)
        T(model.io_calls == 4 && !model.writes && !model.flushes && !model.arm_calls && !model.off_calls);
}
static void entry_case(enum fault fault, int role, int mode, int accepted, int pair)
{
    entry_test(fault, role, mode, accepted, pair, 1, 0);
}

static void verify_case(enum fault fault, int live_mode, unsigned reads, int accepted)
{
    unsigned char before[GPT_ROLLBACK_PAIR_BYTES];
    char *args[] = {"shiba-ufs-gpt-rollback", "verify", NULL};

    reset_model(fault, VERIFY_ONLY, live_mode);
    model.fault_index = 2;
    memcpy(before, model.live, sizeof(before));
    T((rollback_entry_under_test(2, args) == 0) == accepted);
    T(strstr(output, "\"role\":\"verify\""));
    T(strstr(output, accepted ? "\"accepted\":true" : "\"accepted\":false"));
    T(strstr(output, accepted ? "\"pair_restored\":1" : "\"pair_restored\":0"));
    if (fault == VERIFY_GRANT_CANCEL || fault == VERIFY_CLOSE_CANCEL)
        T(strstr(output, "\"interrupted\":1"));
    T(model.ordinary_grant_opens == (reads != 0));
    T(model.io_calls == reads && !model.arm_calls && !model.off_calls && !model.writes && !model.flushes);
    T(!memcmp(model.live, before, sizeof(before)) && !owned_fds() && !model.active);
    cases++;
}

static void verify_controls(void)
{
    verify_case(NONE, 0, 4, 1);
    verify_case(NONE, 1, 4, 0);
    verify_case(NONE, 2, 4, 0);
    verify_case(NONE, 3, 4, 0);
    verify_case(HASH_PROPOSED_BACKUP, 0, 0, 0);
    verify_case(IO_ERROR, 0, 2, 0);
    verify_case(VERIFY_GRANT_CHANGED, 0, 4, 0);
    verify_case(VERIFY_GRANT_CANCEL, 0, 4, 0);
    verify_case(VERIFY_CLOSE_CANCEL, 0, 4, 0);
}

#ifdef GPT_ROLLBACK_BACKUP_MARKER_PILOT
static void marker_case(enum fault fault, int live_mode, unsigned error_at, unsigned calls,
                        unsigned arms, unsigned writes, unsigned flushes, int accepted)
{
    unsigned char expected[GPT_ROLLBACK_PAIR_BYTES];
    char *args[] = {"shiba-ufs-gpt-rollback", "mark-backup", NULL};

    reset_model(fault, BACKUP_MARKER, live_mode);
    model.fault_index = error_at;
    memcpy(expected, model.live, sizeof(expected));
    if (writes) expected[GPT_PRIMARY_BYTES + 4408] = 'n';
    T((rollback_entry_under_test(2, args) == 0) == accepted);
    T(strstr(output, "\"role\":\"mark-backup\""));
    T(strstr(output, accepted ? "\"accepted\":true" : "\"accepted\":false"));
    if (accepted) T(strstr(output, "\"gate\":\"backup marker verified\""));
    T(strstr(output, "\"pair_restored\":0") && strstr(output, "\"quarantine_required\":true"));
    T(model.io_calls == calls && model.arm_calls == arms && model.off_calls == arms);
    T(model.writes == writes && model.flushes == flushes && !model.active && !owned_fds());
    T(!memcmp(model.live, expected, sizeof(expected)));
    cases++;
}

static void marker_controls(void)
{
    marker_case(NONE, 0, 0, 10, 1, 1, 1, 1);
    marker_case(NONE, 2, 0, 4, 0, 0, 0, 0);
    marker_case(HASH_PROPOSED_BACKUP, 0, 0, 0, 0, 0, 0, 0);
    marker_case(WRONG_RO, 0, 0, 0, 0, 0, 0, 0);
    marker_case(GRANT_UNCERTAIN_ARM, 0, 0, 4, 1, 0, 0, 0);
    marker_case(IO_ERROR, 0, 5, 5, 1, 1, 0, 0);
    marker_case(CANCEL_IO, 0, 5, 5, 1, 1, 0, 0);
    marker_case(IO_ERROR, 0, 6, 6, 1, 1, 1, 0);
    marker_case(READBACK_CORRUPT, 0, 0, 7, 1, 1, 1, 0);
    marker_case(GRANT_CLOSE_FAILED, 0, 0, 10, 1, 1, 1, 0);
    marker_case(CLOSE_LUN, 0, 0, 10, 1, 1, 1, 0);
    marker_case(VERIFY_CLOSE_CANCEL, 0, 0, 10, 1, 1, 1, 0);
}

static void marker_transport_controls(void)
{
    reset_model(NONE, BACKUP_MARKER, 0);
    const unsigned char *original = fixture + GPT_PRIMARY_BYTES + 4096;
    struct rollback_context c = {.fd = new_fd(DEVICE, "held-model-device"), .grant = -1,
        .role = (enum gpt_repair_role)BACKUP_MARKER, .marker_original_table = original};
    unsigned char cdb[16] = {0x8a}, data[4096], flush[10] = {0x35};
    uint64_t table = 62436348, header = 62436351;
    memcpy(data, original, sizeof(data));
    data[312] = 'n';
    cdb[13] = 1;
    for (unsigned i = 0; i < 8; i++) cdb[9 - i] = (unsigned char)(table >> (8 * i));
    data[0] ^= 1;
    T(rollback_submit(&c, "other payload byte", cdb, 16, SG_DXFER_TO_DEV, data, sizeof(data)) < 0);
    data[0] ^= 1;
    for (unsigned i = 0; i < 8; i++) cdb[9 - i] = (unsigned char)(header >> (8 * i));
    T(rollback_submit(&c, "backup header", cdb, 16, SG_DXFER_TO_DEV, data, sizeof(data)) < 0);
    c.write_calls = c.flush_calls = 1;
    T(rollback_submit(&c, "second write", cdb, 16, SG_DXFER_TO_DEV, data, sizeof(data)) < 0);
    T(rollback_submit(&c, "second flush", flush, 10, SG_DXFER_NONE, NULL, 0) < 0);
    T(!model.io_calls && !model.writes && !model.flushes);
    T(!m_close(c.fd));
    cases += 4;
}
#endif

static void argument_controls(void)
{
    const char *bad[] = {"Primary", "primary\n", "--primary", "/dev/sda", "0", "primary backup"};
    for (unsigned i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
        reset_model(NONE, GPT_REPAIR_PRIMARY, 1);
        char *args[] = {"rollback", (char *)bad[i], NULL};
        T(rollback_entry_under_test(2, args) == 1 && strstr(output, "\"gate\":\"arguments\""));
        T(!model.ordinary_device_opens && !model.arm_calls && !model.io_calls);
        cases++;
    }
    const char *invalid[] = {
        "shiba_trial=mainline-gpt-rollback-v1", "gpt", "gpt=1 shiba_trial=mainline-gpt-rollback-v1",
        "gpt gpt shiba_trial=mainline-gpt-rollback-v1", "\"gpt\" shiba_trial=mainline-gpt-rollback-v1",
        "gpt shiba-trial=mainline-gpt-rollback-v1", "gpt shiba_trial=wrong",
        "gpt shiba_trial=mainline-gpt-rollback-v1 shiba_trial=mainline-gpt-rollback-v1",
        "gpt -- shiba_trial=mainline-gpt-rollback-v1", "-- gpt shiba_trial=mainline-gpt-rollback-v1",
        "foo=gpt shiba_trial=mainline-gpt-rollback-v1", "gptx gpt shiba_trial=mainline-gpt-rollback-v1"
    };
    for (unsigned i = 0; i < sizeof(invalid) / sizeof(invalid[0]); i++) { T(!rollback_cmdline(invalid[i])); cases++; }
    T(rollback_cmdline("console=\"unrelated value\" gpt shiba_trial=mainline-gpt-rollback-v1"));
    T(rollback_cmdline("gpt shiba_trial=mainline-gpt-rollback-v1 -- init-argument"));
#ifndef GPT_ROLLBACK_BACKUP_MARKER_PILOT
    reset_model(NONE, BACKUP_MARKER, 0);
    char *args[] = {"rollback", "mark-backup", NULL};
    T(rollback_entry_under_test(2, args) == 1 && strstr(output, "\"gate\":\"arguments\""));
    T(!model.ordinary_device_opens && !model.io_calls);
    cases++;
#endif
}
static void direct_transport_controls(void)
{
    reset_model(NONE, GPT_REPAIR_PRIMARY, 1);
    struct rollback_context c = {.fd = new_fd(DEVICE, "held-model-device"), .grant = -1,
        .role = GPT_REPAIR_PRIMARY, .io_calls = 14};
    unsigned char cdb[16] = {0x88}, data[4096] = {0}, flush[10] = {0x35};
    cdb[9] = 3; cdb[13] = 1;
    T(rollback_submit(&c, "cap", cdb, 16, SG_DXFER_FROM_DEV, data, sizeof(data)) < 0);
    c.io_calls = 0;
    cdb[1] = 1;
    T(rollback_submit(&c, "flags", cdb, 16, SG_DXFER_FROM_DEV, data, sizeof(data)) < 0);
    cdb[1] = 0;
    T(rollback_submit(&c, "direction", cdb, 16, SG_DXFER_TO_DEV, data, sizeof(data)) < 0);
    cdb[0] = 0x8a; cdb[9] = 0;
    T(rollback_submit(&c, "LBA zero write", cdb, 16, SG_DXFER_TO_DEV, data, sizeof(data)) < 0);
    T(rollback_submit(&c, "early flush", flush, 10, SG_DXFER_NONE, NULL, 0) < 0);
    cdb[0] = 0x88; cdb[9] = 3;
    c.io_failed = 1;
    T(rollback_submit(&c, "latched failure", cdb, 16, SG_DXFER_FROM_DEV, data, sizeof(data)) < 0);
    c.io_failed = 0; c.active = 1;
    T(rollback_submit(&c, "active request", cdb, 16, SG_DXFER_FROM_DEV, data, sizeof(data)) < 0);
    c.active = 0; c.role = 0;
    T(rollback_submit(&c, "invalid role", cdb, 16, SG_DXFER_FROM_DEV, data, sizeof(data)) < 0);
    T(!model.io_calls && !c.write_calls && !c.flush_calls);
    T(!m_close(c.fd));
    cases += 8;
}

static void direct_verify_transport_controls(void)
{
    reset_model(NONE, VERIFY_ONLY, 0);
    struct rollback_context c = {.fd = new_fd(DEVICE, "held-model-device"), .grant = -1,
        .role = (enum gpt_repair_role)VERIFY_ONLY};
    unsigned char cdb[16] = {0x8a}, data[GPT_PRIMARY_BYTES] = {0}, flush[10] = {0x35};
    cdb[9] = 3; cdb[13] = 1;
    T(rollback_submit(&c, "role-valid write", cdb, 16, SG_DXFER_TO_DEV, data, 4096) < 0);
    c.write_calls = 1;
    T(rollback_submit(&c, "ordered flush", flush, 10, SG_DXFER_NONE, NULL, 0) < 0);
    cdb[0] = 0x88;
    T(rollback_submit(&c, "one-block read", cdb, 16, SG_DXFER_FROM_DEV, data, 4096) < 0);
    c.io_calls = 4; cdb[9] = 0; cdb[13] = 6;
    T(rollback_submit(&c, "fifth full read", cdb, 16, SG_DXFER_FROM_DEV, data, sizeof(data)) < 0);
    T(!model.io_calls && !model.writes && !model.flushes);
    T(!m_close(c.fd));
    cases += 4;
}

static void forward_submission_controls(void)
{
    reset_model(NONE, FORWARD_APPLY, 0);
    struct rollback_context c = {
        .fd = new_fd(DEVICE, "held-model-device"), .grant = -1,
        .role = GPT_FORWARD_APPLY, .forward_proposal = fixture + GPT_ROLLBACK_PAIR_BYTES,
    };
    unsigned char block[4096], frame[16] = {0x8a}, flush[10] = {0x35};
    const unsigned int first_offset = FORWARD_STEPS == 1 ? 4096 : GPT_ROLLBACK_PAIR_BYTES - 4096;
    for (unsigned i = 0; i < 8; i++)
        frame[9 - i] = (unsigned char)(forward_lbas[0] >> (8 * i));
    frame[13] = 1;
    memcpy(block, fixture + GPT_ROLLBACK_PAIR_BYTES + first_offset, sizeof(block));
    c.io_calls = 4;
    T(rollback_submit(&c, "write before grant", frame, sizeof(frame), SG_DXFER_TO_DEV, block, sizeof(block)) < 0);
    c.forward_granted = 1;
    block[0] ^= 1;
    T(rollback_submit(&c, "changed proposal", frame, sizeof(frame), SG_DXFER_TO_DEV, block, sizeof(block)) < 0);
    block[0] ^= 1;
    frame[1] = 8;
    T(rollback_submit(&c, "write flag", frame, sizeof(frame), SG_DXFER_TO_DEV, block, sizeof(block)) < 0);
    frame[1] = 0;
    frame[9] ^= 1;
    T(rollback_submit(&c, "unexpected LBA", frame, sizeof(frame), SG_DXFER_TO_DEV, block, sizeof(block)) < 0);
    frame[9] ^= 1;
    c.io_calls = 5;
    c.write_calls = 1;
    flush[1] = 2;
    T(rollback_submit(&c, "flush flag", flush, sizeof(flush), SG_DXFER_NONE, NULL, 0) < 0);
    flush[1] = 0;
    c.io_calls = 6;
    c.flush_calls = 1;
    T(rollback_submit(&c, "flush at readback", flush, sizeof(flush), SG_DXFER_NONE, NULL, 0) < 0);
    memset(frame + 2, 0, 8);
    frame[9] = 1;
    memcpy(block, fixture + GPT_ROLLBACK_PAIR_BYTES + 4096, sizeof(block));
    T(rollback_submit(&c, "write before readback", frame, sizeof(frame), SG_DXFER_TO_DEV, block, sizeof(block)) < 0);
    c.io_calls = FORWARD_COMMANDS;
    T(rollback_submit(&c, "command after budget", flush, sizeof(flush), SG_DXFER_NONE, NULL, 0) < 0);
    T(!model.io_calls && !model.writes && !model.flushes);
    T(!m_close(c.fd));
    cases += 8;
}

static void forward_controls(void)
{
    T(!strcmp(GPT_DEVICE_RELEASE, EXPECTED_FORWARD_RELEASE));
    T(!strcmp(GPT_DEVICE_TRIAL, EXPECTED_FORWARD_TRIAL));
    T(!strcmp(GPT_DEVICE_GRANT_NAME, "shiba_gpt_write"));
    T(!strcmp(GPT_DEVICE_RAM, EXPECTED_FORWARD_RAM));
    char *old_commands[] = {"primary", "backup", "verify", "mark-backup",
                            FORWARD_STEPS == 1 ? "apply" : "widen-primary",
#ifdef GPT_FORWARD_PRIMARY_CRC_PILOT
                            "widen-primary",
#endif
    };
    for (unsigned i = 0; i < sizeof(old_commands) / sizeof(old_commands[0]); i++) {
        char *args[] = {"shiba-ufs-gpt-forward", old_commands[i], NULL};
        reset_model(NONE, FORWARD_APPLY, 0);
        T(rollback_entry_under_test(2, args) == 1 && strstr(output, "\"gate\":\"arguments\""));
        T(!model.ordinary_device_opens && !model.ordinary_grant_opens && !model.ordinary_asset_opens);
        cases++;
    }
    forward_submission_controls();
    entry_case(NONE, FORWARD_APPLY, 0, 1, 1);
    entry_case(OUTPUT_FLUSH, FORWARD_APPLY, 0, 0, 1);
    for (int expanded = 1; expanded <= 2; expanded++) {
        entry_case(NONE, FORWARD_APPLY, expanded, 0, 0);
        T(model.io_calls == (unsigned)expanded && !model.arm_calls && !model.writes);
    }
    const enum fault early[] = {
        WRONG_UID, WRONG_EUID, WRONG_TRIAL, WRONG_RELEASE, CAP_ADMIN, CAP_RAWIO,
        CMDLINE_BAD, ONCE_EXISTS, RAM_FLAGS, RAM_MOUNT, FILE_CHANGED, FILE_OTHER_FS,
        FILE_CHAR, FILE_FIFO, FILE_SYMLINK, HASH_PRIMARY, HASH_BACKUP,
        HASH_PROPOSED_PRIMARY, HASH_PROPOSED_BACKUP, WRONG_HCTL, WRONG_CONTROLLER,
        OTHER_GRANT, BLOCK_HOLDER, BLOCK_WRITABLE, PHYSICAL_MOUNT, ACTIVE_SWAP, EXTRA_BLOCK,
        DEVICE_BUSY, DEVICE_CHAR, DEVICE_WRONG_RDEV, DEVICE_CHANGED, GRANT_CHAR,
        GRANT_OWNER, GRANT_FS, GRANT_MODE, GRANT_CHANGED, WRONG_RO, WRONG_LOGICAL,
        WRONG_PHYSICAL, WRONG_BYTES,
    };
    for (unsigned i = 0; i < sizeof(early) / sizeof(early[0]); i++) {
        entry_case(early[i], FORWARD_APPLY, 0, 0, 0);
        T(!model.io_calls && !model.arm_calls && !model.writes);
    }
    const enum fault grant_faults[] = {
        GRANT_UNCERTAIN_ARM, GRANT_LEGACY_READBACK, GRANT_SHORT_ARM, GRANT_SHORT_READ,
        GRANT_TRAILING_READ, GRANT_FAILED_READ, GRANT_MALFORMED_READ, CANCEL_GRANT, LATE_GRANT,
    };
    for (unsigned i = 0; i < sizeof(grant_faults) / sizeof(grant_faults[0]); i++) {
        entry_case(grant_faults[i], FORWARD_APPLY, 0, 0, 0);
        T(model.io_calls == 4 && model.arm_calls == 1 && model.off_calls == 1 && !model.writes);
    }
    entry_case(CANCEL_WRITE_VALIDATION, FORWARD_APPLY, 0, 0, 0);
    T(model.io_calls == 4 && model.arm_calls == 1 && model.off_calls == 1 && !model.writes);
    entry_case(CANCEL_ADMISSION_CLOCK, FORWARD_APPLY, 0, 0, 0);
    T(model.io_calls == 4 && model.arm_calls == 1 && model.off_calls == 1 && !model.writes);
    for (unsigned i = 1; i <= FORWARD_COMMANDS; i++) {
        entry_test(IO_ERROR, FORWARD_APPLY, 0, 0, 0, i, 0);
        entry_test(IO_TIMEOUT, FORWARD_APPLY, 0, 0, 0, i, 0);
        entry_test(CANCEL_IO, FORWARD_APPLY, 0, 0, 0, i, 0);
    }
    const unsigned completion_calls[] = {1, 5, 6};
    for (unsigned i = 0; i < sizeof(completion_calls) / sizeof(completion_calls[0]); i++)
        for (unsigned field = 0; field < 10; field++)
            entry_test(IO_COMPLETION, FORWARD_APPLY, 0, 0, 0, completion_calls[i], field);
    entry_test(READBACK_CORRUPT, FORWARD_APPLY, 0, 0, 0, 7, 0);
    entry_test(READBACK_CORRUPT, FORWARD_APPLY, 0, 0, 0, 8, 0);
    if (FORWARD_COMMANDS != 8)
        entry_test(READBACK_CORRUPT, FORWARD_APPLY, 0, 0, 0, FORWARD_COMMANDS, 0);
    entry_case(PARTIAL_WRITE, FORWARD_APPLY, 0, 0, 0);
    T(model.io_calls == 5 && !model.flushes);
    const enum fault retirement[] = {
        GRANT_CLOSE_FAILED, GRANT_SHORT_OFF, GRANT_BAD_OFF_READ, CLOSE_LUN,
        CLOSE_GRANT, VERIFY_CLOSE_CANCEL,
    };
    for (unsigned i = 0; i < sizeof(retirement) / sizeof(retirement[0]); i++) {
        entry_case(retirement[i], FORWARD_APPLY, 0, 0, 0);
        T(model.io_calls == FORWARD_COMMANDS && model.off_calls == 1);
    }
}

int main(void)
{
    T(fread(fixture, 1, sizeof(fixture), stdin) == sizeof(fixture));
    T(fgetc(stdin) == EOF);
    if (GPT_DEVICE_HEADER_FIRST) {
        forward_controls();
        printf("{\"accepted\":true,\"cases\":%u,\"checks\":%u,\"device_actions\":0}\n", cases, checks);
        return 0;
    }
    direct_transport_controls();
    direct_verify_transport_controls();
    argument_controls();
    verify_controls();
#ifdef GPT_ROLLBACK_BACKUP_MARKER_PILOT
    marker_controls();
    marker_transport_controls();
#endif
    entry_case(NONE, GPT_REPAIR_PRIMARY, 1, 1, 0);
    entry_case(NONE, GPT_REPAIR_BACKUP, 2, 1, 1);
    entry_case(NONE, GPT_REPAIR_PRIMARY, 3, 1, 1);
    entry_case(NONE, GPT_REPAIR_PRIMARY, 0, 1, 1);
    entry_case(NONE, GPT_REPAIR_BACKUP, 0, 1, 1);
    entry_case(FD3_PRESENT, GPT_REPAIR_PRIMARY, 3, 1, 1);
    entry_case(NONE, GPT_REPAIR_BACKUP, 1, 0, 0);
    const enum fault early[] = {WRONG_UID, WRONG_EUID, WRONG_TRIAL, WRONG_RELEASE, UNAME_FAILED, CAP_ADMIN,
        CAP_RAWIO, CAP_FAILED, CLOCK_FAILED, SIGNAL_FAILED, CMDLINE_BAD, META_FAILED, TEXT_CHAR, TEXT_NUL, FD3_CLOSE_ERROR, DEADLINE,
        RAM_OWNER, RAM_MODE, RAM_FS, RAM_FLAGS, RAM_MOUNT, ONCE_EXISTS, FILE_OWNER, FILE_MODE, FILE_LINKED,
        FILE_SMALL, FILE_LARGE, FILE_CHAR, FILE_FIFO, FILE_SYMLINK, FILE_OTHER_FS, FILE_CHANGED, FILE_SHORT,
        FILE_EXTRA, HASH_PRIMARY, HASH_BACKUP, HASH_PROPOSED_PRIMARY, HASH_PROPOSED_BACKUP, WRONG_HCTL,
        WRONG_CONTROLLER, BLOCK_HOLDER, BLOCK_WRITABLE, PHYSICAL_MOUNT, ACTIVE_SWAP, EXTRA_BLOCK, DEVICE_CHAR,
        DEVICE_WRONG_RDEV, DEVICE_CHANGED, GRANT_CHAR, GRANT_OWNER, GRANT_FS, GRANT_MODE, GRANT_CHANGED,
        WRONG_RO, WRONG_LOGICAL, WRONG_PHYSICAL, WRONG_BYTES, LATE_DEADLINE};
    for (unsigned i = 0; i < sizeof(early) / sizeof(early[0]); i++) entry_case(early[i], GPT_REPAIR_PRIMARY, 1, 0, 0);
    const enum fault armed[] = {GRANT_UNCERTAIN_ARM, GRANT_LEGACY_READBACK, GRANT_SHORT_ARM,
        GRANT_SHORT_OFF, GRANT_SHORT_READ, GRANT_TRAILING_READ, GRANT_FAILED_READ, GRANT_MALFORMED_READ,
        GRANT_BAD_OFF_READ, GRANT_CLOSE_FAILED, CANCEL_GRANT, LATE_GRANT, READBACK_CORRUPT,
        PARTIAL_WRITE, CLOSE_LUN, CLOSE_GRANT};
    for (unsigned role = GPT_REPAIR_PRIMARY; role <= GPT_REPAIR_BACKUP; role++) {
        int mode = role == GPT_REPAIR_PRIMARY ? 1 : 2;
        for (unsigned i = 0; i < sizeof(armed) / sizeof(armed[0]); i++) entry_case(armed[i], role, mode, 0, 0);
        for (unsigned index = 1; index <= 14; index++) {
            entry_test(IO_ERROR, role, mode, 0, 0, index, 0);
            entry_test(CANCEL_IO, role, mode, 0, 0, index, 0);
        }
        entry_test(IO_TIMEOUT, role, mode, 0, 0, 5, 0);
    }
    for (unsigned field = 0; field < 10; field++) entry_test(IO_COMPLETION, GPT_REPAIR_PRIMARY, 1, 0, 0, 1, field);
    /* fflush failure may follow semantic success already buffered in stdout;
     * the nonzero terminal process status is mandatory and refuses the result. */
    entry_case(OUTPUT_FLUSH, GPT_REPAIR_BACKUP, 2, 0, 1);
    printf("{\"accepted\":true,\"cases\":%u,\"checks\":%u,\"device_actions\":0}\n", cases, checks);
    return 0;
}
#endif
