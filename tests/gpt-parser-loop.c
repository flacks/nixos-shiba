// SPDX-License-Identifier: MIT
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <linux/fs.h>
#include <linux/loop.h>
#include <linux/magic.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/statvfs.h>
#include <sys/sysmacros.h>
#include <sys/types.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

/* Every effectful boundary is adapted. This translation unit never runs the
 * production entrypoint, opens a real device, or invokes mount/loop ioctls. */
static int fake_open(const char *, int, mode_t);
static int fake_openat(int, const char *, int, mode_t);
static int fake_close(int);
static ssize_t fake_read(int, void *, size_t);
static ssize_t fake_write(int, const void *, size_t);
static ssize_t fake_pwrite(int, const void *, size_t, off_t);
static int fake_fstat(int, struct stat *);
static int fake_fstatat(int, const char *, struct stat *, int);
static int fake_fstatfs(int, struct statfs *);
static int fake_fchmod(int, mode_t);
static int fake_ftruncate(int, off_t);
static int fake_fcntl(int, int);
static int fake_mkdirat(int, const char *, mode_t);
static int fake_unlinkat(int, const char *, int);
static int fake_mount(const char *, const char *, const char *, unsigned long, const void *);
static int fake_umount2(const char *, int);
static int fake_ioctl(int, unsigned long, void *);
static int fake_clock_gettime(clockid_t, struct timespec *);
static DIR *fake_fdopendir(int);
static struct dirent *fake_readdir(DIR *);
static int fake_closedir(DIR *);
static uid_t fake_getuid(void);
static uid_t fake_geteuid(void);
static int fake_uname(struct utsname *);
static char *fake_getenv(const char *);
static int fake_sigaction(int, const struct sigaction *, struct sigaction *);
#define os_open fake_open
#define os_openat fake_openat
#define os_close fake_close
#define os_read fake_read
#define os_write fake_write
#define os_pwrite fake_pwrite
#define os_fstat fake_fstat
#define os_fstatat fake_fstatat
#define os_fstatfs fake_fstatfs
#define os_fchmod fake_fchmod
#define os_ftruncate fake_ftruncate
#define os_fcntl fake_fcntl
#define os_mkdirat fake_mkdirat
#define os_unlinkat fake_unlinkat
#define os_mount fake_mount
#define os_umount2 fake_umount2
#define os_ioctl fake_ioctl
#define os_clock_gettime fake_clock_gettime
#define os_fdopendir fake_fdopendir
#define os_readdir fake_readdir
#define os_closedir fake_closedir
#define os_getuid fake_getuid
#define os_geteuid fake_geteuid
#define os_uname fake_uname
#define os_getenv fake_getenv
#define os_sigaction fake_sigaction
#define GPT_PARSER_LOOP_TEST 1
#include "../tools/shiba-gpt-parser-loop.c"

enum fault {
    NORMAL, WRONG_UID, WRONG_EUID, WRONG_RELEASE, WRONG_TRIAL, NO_GPT, GPT_EQUALS,
    DUPLICATE_GPT, DUPLICATE_TRIAL, WRONG_RAM_FS, WRONG_RUN_OWNER, EXISTING_BASE,
    EXISTING_MARKER, WRONG_BASE_MODE, WRONG_MOUNT_SIZE, WRONG_MOUNT_FLAGS,
    WRONG_FILE_OWNER, WRONG_FILE_LINKS, WRONG_FILE_SIZE, REPLACED_FILE,
    SHORT_WRITE, WRONG_CONTROL_NODE, SYMLINK_LOOP, WRONG_LOOP_NODE, LOOP_OCCUPIED,
    CONFIGURE_BUSY, CONFIGURE_FAIL, WRONG_BACKING, WRONG_READONLY, WRONG_SECTOR,
    WRONG_DEVICE_SIZE, PARSER_MISMATCH, EXTRA_PARTITION, BAD_PARTITION_NUMBER,
    OWNERSHIP_CHANGE, DETACH_FAIL, RETIREMENT_UNKNOWN, PARTITIONS_REMAIN,
    CANCEL_WRITE, CANCEL_CONFIGURE, CANCEL_TEARDOWN, EXPIRED, CLOSE_LOOP_FAIL,
    UNMOUNT_FAIL, WRONG_OUTPUT_DEVICE, STALE_PARTITIONS, WRONG_COMMAND_FS, WRONG_FILE_TYPE,
    WRONG_OUTPUT_SG, WRONG_OUTPUT_REGULAR, WRONG_OBSERVER_NODE,
    WRONG_CONTROL_OWNER, WRONG_LOOP_OWNER, WRONG_OBSERVER_OWNER,
    CHANGED_CONTROL_IDENTITY, CHANGED_LOOP_IDENTITY, CHANGED_OBSERVER_IDENTITY
};
static struct {
    enum fault fault;
    bool active[32], base, mounted, file, configured, clr, observer, metadata_probe;
    int flags[32], attr, part;
    unsigned case_index, directory_step, configures, detaches, unlinks, unmounts;
    unsigned opens, ram_opens, writes, closed3, status_reads, messages, wrong_node_opens;
    uint64_t bytes;
    off_t size;
    mode_t file_mode;
    unsigned char image[SYNTHETIC_IMAGE_BYTES];
    char output[4096];
} model;

enum { COMMAND = 10, RUN = 11, BASE = 12, RAM = 13, MARKER = 14,
       IMAGE = 15, CONTROL = 16, DEVICE = 17, SYSFS = 18, PART = 19, ATTR = 20 };

static void require(int ok, const char *name)
{
    if (!ok) { fprintf(stderr, "FAIL: %s (fault=%d)\n", name, model.fault); exit(1); }
}

static int claim(int fd, int flags)
{
    require(!model.active[fd], "adapted fd must not be leaked or overwritten");
    model.active[fd] = true;
    model.flags[fd] = flags;
    return fd;
}

static int fail(int error)
{
    errno = error;
    return -1;
}

static int fake_open(const char *path, int flags, mode_t mode)
{
    (void)mode;
    model.opens++;
    require(flags & O_NOFOLLOW, "every opened path must refuse final symlink");
    require(flags & O_CLOEXEC, "every opened fd must close on exec");
    if (!strcmp(path, "/proc/cmdline")) return claim(COMMAND, flags);
    if (!strcmp(path, "/run")) { model.ram_opens++; return claim(RUN, flags); }
    if (!strcmp(path, "/dev/loop-control")) {
        if (model.fault == WRONG_CONTROL_NODE || model.fault == WRONG_CONTROL_OWNER)
            model.wrong_node_opens++;
        return claim(CONTROL, flags);
    }
    if (!strcmp(path, "/dev/loop7")) {
        require((flags & (O_ACCMODE | O_EXCL)) == (O_RDONLY | O_EXCL),
                "loop admission and observer must be readonly/exclusive");
        if (model.fault == WRONG_LOOP_NODE || model.fault == WRONG_LOOP_OWNER ||
            model.fault == SYMLINK_LOOP ||
            (model.clr && (model.fault == WRONG_OBSERVER_NODE || model.fault == WRONG_OBSERVER_OWNER)))
            model.wrong_node_opens++;
        if (model.fault == SYMLINK_LOOP) return fail(ELOOP);
        if (model.clr) {
            if (model.fault == RETIREMENT_UNKNOWN) return fail(EBUSY);
            model.observer = true;
        }
        return claim(DEVICE, flags);
    }
    if (!strcmp(path, "/sys/devices/virtual/block/loop7")) {
        model.directory_step = 0;
        return claim(SYSFS, flags);
    }
    require(0, "unexpected path: no UFS/SG/physical partition opens");
    return -1;
}

static int fake_openat(int parent, const char *name, int flags, mode_t mode)
{
    require(parent >= RUN && parent <= PART && model.active[parent], "openat held parent");
    require((flags & (O_NOFOLLOW | O_CLOEXEC)) == (O_NOFOLLOW | O_CLOEXEC), "openat flags");
    if (parent == RUN && !strcmp(name, SESSION_NAME)) return claim(BASE, flags);
    if (parent == BASE && !strcmp(name, "ram")) return claim(RAM, flags);
    if (parent == BASE && !strcmp(name, "once")) {
        require((flags & (O_CREAT | O_EXCL)) == (O_CREAT | O_EXCL) && mode == 0400,
                "once marker exclusive before RAM data writes");
        if (model.fault == EXISTING_MARKER) return fail(EEXIST);
        return claim(MARKER, flags);
    }
    if (parent == RAM && !strcmp(name, "image.bin")) {
        if (flags & O_CREAT) {
            require(!model.file && (flags & O_EXCL) && mode == 0600, "fresh private image");
            model.file = true; model.size = 0; model.file_mode = 0600;
            memset(model.image, 0, sizeof(model.image));
        } else require(model.file && (flags & O_ACCMODE) == O_RDONLY, "reopened sealed image");
        return claim(IMAGE, flags);
    }
    if (parent == SYSFS && !strncmp(name, "loop7p", 6)) {
        model.part = atoi(name + 6);
        return claim(PART, flags);
    }
    if (parent == PART) {
        model.attr = !strcmp(name, "partition") ? 0 : !strcmp(name, "start") ? 1 :
                     !strcmp(name, "size") ? 2 : -1;
        require(model.attr >= 0, "only partition/start/size attributes");
        return claim(ATTR, flags);
    }
    require(0, "unexpected relative path"); return -1;
}

static int fake_close(int fd)
{
    if (fd == 3) { model.closed3++; return 0; }
    require(fd >= 10 && fd <= 20 && model.active[fd], "exact one close of held fd");
    model.active[fd] = false;
    if (fd == DEVICE && model.clr) {
        if (model.fault != PARTITIONS_REMAIN) model.configured = false;
        if (model.fault == CLOSE_LOOP_FAIL) return fail(EIO);
    }
    return 0;
}

static ssize_t fake_read(int fd, void *buffer, size_t length)
{
    char text[256];
    uint64_t value = 0;
    require(model.active[fd], "read only held fd");
    if (fd == COMMAND) {
        const char *cmd = "rdinit=/init gpt shiba_trial=mainline-gpt-original-v1\n";
        if (model.fault == NO_GPT) cmd = "shiba_trial=mainline-gpt-original-v1\n";
        if (model.fault == GPT_EQUALS) cmd = "gpt=0 shiba_trial=mainline-gpt-original-v1\n";
        if (model.fault == DUPLICATE_GPT) cmd = "gpt gpt shiba_trial=mainline-gpt-original-v1\n";
        if (model.fault == DUPLICATE_TRIAL) cmd = "gpt shiba_trial=mainline-gpt-original-v1 shiba_trial=other\n";
        require(strlen(cmd) < length, "bounded command line");
        memcpy(buffer, cmd, strlen(cmd)); return (ssize_t)strlen(cmd);
    }
    require(fd == ATTR, "no device fd reads");
    if (model.attr == 0) {
        value = (uint64_t)model.part;
        if (model.fault == BAD_PARTITION_NUMBER) value++;
    } else {
        require(model.part <= 35, "partition range");
        value = model.attr == 1 ? synthetic_cases[model.case_index].parts[model.part - 1].start :
                                 synthetic_cases[model.case_index].parts[model.part - 1].size;
        if (model.fault == PARSER_MISMATCH && model.part == 35 && model.attr == 1) value += 8;
    }
    snprintf(text, sizeof(text), "%" PRIu64 "\n", value);
    require(strlen(text) < length, "bounded sysfs number");
    memcpy(buffer, text, strlen(text)); return (ssize_t)strlen(text);
}

static ssize_t fake_write(int fd, const void *buffer, size_t length)
{
    unsigned i;
    require(fd == STDOUT_FILENO || fd == STDERR_FILENO, "no device-fd write");
    require(model.fault != WRONG_OUTPUT_DEVICE && model.fault != WRONG_OUTPUT_SG &&
            model.fault != WRONG_OUTPUT_REGULAR, "no block/SG/regular output-fd write");
    for (i = 10; i <= 20; i++) require(!model.active[i], "status only after all owned fd closes");
    require(length < sizeof(model.output), "fixed bounded status");
    memcpy(model.output, buffer, length); model.output[length] = 0;
    model.messages++;
    if (fd == STDOUT_FILENO) require(!model.configured, "JSON requires verified loop retirement");
    return (ssize_t)length;
}

static ssize_t fake_pwrite(int fd, const void *data, size_t length, off_t offset)
{
    require(fd == IMAGE && model.active[fd] && model.file_mode == 0600 &&
            (model.flags[fd] & O_ACCMODE) == O_RDWR && !model.configured,
            "synthetic data writes only fresh private RAM regular fd");
    require(offset >= 0 && (uint64_t)offset + length <= sizeof(model.image), "write range");
    require(model.bytes + length <= TOTAL_WRITE_BYTES, "total sparse write budget");
    model.writes++; model.bytes += length;
    if (model.fault == CANCEL_WRITE) handle_signal(SIGTERM);
    if (model.fault == SHORT_WRITE) return (ssize_t)length - 1;
    memcpy(model.image + offset, data, length);
    return (ssize_t)length;
}

static int fake_fstat(int fd, struct stat *st)
{
    memset(st, 0, sizeof(*st)); st->st_nlink = 1;
    if (fd == STDOUT_FILENO || fd == STDERR_FILENO) {
        st->st_mode = model.fault == WRONG_OUTPUT_DEVICE ? S_IFBLK | 0600 : S_IFIFO | 0600;
        if (model.fault == WRONG_OUTPUT_SG) st->st_mode = S_IFCHR | 0600;
        if (model.fault == WRONG_OUTPUT_REGULAR) st->st_mode = S_IFREG | 0600;
        st->st_rdev = model.fault == WRONG_OUTPUT_SG ? makedev(21, 0) : makedev(8, 0);
        return 0;
    }
    require(fd >= COMMAND && fd <= ATTR && model.active[fd], "stat held fd");
    st->st_dev = makedev(0, 55); st->st_ino = (ino_t)(fd * 10);
    st->st_mode = S_IFDIR | 0700;
    if (fd == RUN || fd == BASE || (fd == RAM && !model.mounted)) st->st_dev = makedev(0, 44);
    if (fd == RUN) {
        st->st_mode = S_IFDIR | 0755;
        if (model.fault == WRONG_RUN_OWNER) st->st_uid = 1000;
    }
    if (fd == BASE && model.fault == WRONG_BASE_MODE) st->st_mode = S_IFDIR | 0777;
    if (fd == MARKER) st->st_mode = S_IFREG | 0400;
    if (fd == COMMAND) st->st_mode = S_IFREG | 0444;
    if (fd == IMAGE) {
        st->st_mode = S_IFREG | model.file_mode; st->st_size = model.size;
        if (model.fault == WRONG_FILE_OWNER) st->st_uid = 1000;
        if (model.fault == WRONG_FILE_LINKS) st->st_nlink = 2;
        if (model.fault == WRONG_FILE_SIZE && model.size) st->st_size -= 512;
        if (model.fault == WRONG_FILE_TYPE) st->st_mode = S_IFBLK | 0600;
    }
    if (fd == CONTROL) {
        st->st_mode = S_IFCHR | 0600; st->st_rdev = makedev(10, 237);
        if (model.fault == WRONG_CONTROL_NODE) st->st_rdev = makedev(10, 130);
        if (model.fault == WRONG_CONTROL_OWNER) st->st_uid = 1000;
        if (!model.metadata_probe && model.fault == CHANGED_CONTROL_IDENTITY) st->st_ino++;
    }
    if (fd == DEVICE) {
        st->st_mode = S_IFBLK | 0600; st->st_rdev = makedev(7, 7);
        if (model.fault == WRONG_LOOP_NODE) st->st_rdev = makedev(8, 7);
        if (model.fault == WRONG_LOOP_OWNER) st->st_uid = 1000;
        if (model.fault == SYMLINK_LOOP) st->st_mode = S_IFLNK | 0777;
        if (model.clr && model.fault == WRONG_OBSERVER_NODE) st->st_rdev = makedev(8, 7);
        if (model.clr && model.fault == WRONG_OBSERVER_OWNER) st->st_uid = 1000;
        if (!model.metadata_probe && (model.fault == CHANGED_LOOP_IDENTITY ||
            (model.clr && model.fault == CHANGED_OBSERVER_IDENTITY))) st->st_ino++;
    }
    if (fd == SYSFS || fd == PART || fd == ATTR) {
        st->st_dev = makedev(0, 66);
        if (fd == ATTR) st->st_mode = S_IFREG | 0444;
    }
    return 0;
}

static int fake_fstatat(int parent, const char *name, struct stat *st, int flags)
{
    int fd = -1;
    if (parent == AT_FDCWD) {
        require(flags == AT_SYMLINK_NOFOLLOW, "device metadata check must not follow symlinks");
        fd = !strcmp(name, "/dev/loop-control") ? CONTROL : !strcmp(name, "/dev/loop7") ? DEVICE : -1;
        require(fd >= 0, "device metadata checks use only fixed control/returned-loop paths");
        {
            bool was = model.active[fd]; model.active[fd] = true;
            model.metadata_probe = true;
            fake_fstat(fd, st); model.active[fd] = was;
            model.metadata_probe = false;
        }
        return 0;
    }
    require(flags == AT_SYMLINK_NOFOLLOW && model.active[parent], "path nofollow identity check");
    if (parent == RUN && !strcmp(name, SESSION_NAME)) fd = BASE;
    if (parent == BASE && !strcmp(name, "ram")) fd = RAM;
    if (parent == BASE && !strcmp(name, "once")) fd = MARKER;
    if (parent == RAM && !strcmp(name, "image.bin")) fd = IMAGE;
    require(fd >= 0, "only owned identity paths");
    {
        bool was = model.active[fd]; model.active[fd] = true;
        fake_fstat(fd, st); model.active[fd] = was;
    }
    if (fd == IMAGE && model.fault == REPLACED_FILE) st->st_ino++;
    return 0;
}

static int fake_fstatfs(int fd, struct statfs *fs)
{
    memset(fs, 0, sizeof(*fs));
    fs->f_type = fd >= SYSFS ? SYSFS_MAGIC : TMPFS_MAGIC;
    if (fd == COMMAND)
        fs->f_type = model.fault == WRONG_COMMAND_FS ? TMPFS_MAGIC : PROC_SUPER_MAGIC;
    if (model.fault == WRONG_RAM_FS && fd == RUN) fs->f_type = 0xef53;
    fs->f_bsize = 4096; fs->f_blocks = 4096;
    fs->f_flags = ST_NODEV | ST_NOSUID | ST_NOEXEC;
    if (model.fault == WRONG_MOUNT_SIZE && fd == RAM && model.mounted) fs->f_blocks--;
    if (model.fault == WRONG_MOUNT_FLAGS && fd == RAM && model.mounted) fs->f_flags &= ~ST_NOEXEC;
    return 0;
}
static int fake_fchmod(int fd, mode_t mode)
{ require(fd == IMAGE && mode == 0400, "seal only owned RAM file"); model.file_mode = mode; return 0; }
static int fake_ftruncate(int fd, off_t length)
{ require(fd == IMAGE && length == SYNTHETIC_IMAGE_BYTES, "fixed RAM image length"); model.size = length; return 0; }
static int fake_fcntl(int fd, int op)
{ require(fd == IMAGE && op == F_GETFL, "only image fd access mode"); return model.flags[fd]; }
static int fake_mkdirat(int fd, const char *name, mode_t mode)
{
    require(mode == 0700, "private dirs only");
    if (fd == RUN) {
        require(!strcmp(name, SESSION_NAME), "fixed once directory");
        if (model.fault == EXISTING_BASE) return fail(EEXIST);
        model.base = true;
    } else require(fd == BASE && !strcmp(name, "ram"), "fixed mount directory");
    return 0;
}
static int fake_unlinkat(int fd, const char *name, int flags)
{
    require(!model.configured && !model.active[IMAGE] && !model.active[DEVICE],
            "no unlink until loop and RAM fds retired");
    if (fd == RAM) {
        require(!strcmp(name, "image.bin") && !flags, "only image unlink");
        model.unlinks++; model.file = false; model.case_index++;
    } else require(fd == BASE && !strcmp(name, "ram") && flags == AT_REMOVEDIR && !model.mounted,
                   "only own unmounted directory removal, keep once marker");
    return 0;
}
static int fake_mount(const char *source, const char *target, const char *type,
                      unsigned long flags, const void *data)
{
    require(!strcmp(source, "tmpfs") && !strcmp(target, MOUNT_PATH) && !strcmp(type, "tmpfs") &&
            flags == (MS_NODEV | MS_NOSUID | MS_NOEXEC) && !strcmp(data, "size=16m,mode=0700"),
            "exact 16 MiB private tmpfs only");
    model.mounted = true; return 0;
}
static int fake_umount2(const char *path, int flags)
{
    require(!strcmp(path, MOUNT_PATH) && !flags && !model.configured && !model.active[IMAGE] &&
            !model.active[DEVICE] && !model.file, "normal owned unmount after retirement only");
    model.unmounts++;
    if (model.fault == UNMOUNT_FAIL) return fail(EBUSY);
    model.mounted = false; return 0;
}
static int fake_ioctl(int fd, unsigned long request, void *arg)
{
    require((fd == DEVICE || fd == CONTROL) && model.active[fd], "ioctl only held loop/control fd");
    require(!(fd == CONTROL && model.fault == CHANGED_CONTROL_IDENTITY) &&
            !(fd == DEVICE && model.fault == CHANGED_LOOP_IDENTITY) &&
            !(fd == DEVICE && model.observer && model.fault == CHANGED_OBSERVER_IDENTITY),
            "post-open changed device identity refuses before any ioctl");
    if (request == LOOP_CTL_GET_FREE) { require(fd == CONTROL, "loop control identity"); return 7; }
    require(fd == DEVICE, "no arbitrary control ioctl");
    if (request == LOOP_GET_STATUS64) {
        struct loop_info64 *info = arg;
        if (!model.configured) {
            if (!model.observer && model.fault == LOOP_OCCUPIED) return 0;
            return fail(ENXIO);
        }
        memset(info, 0, sizeof(*info));
        info->lo_number = 7; info->lo_device = makedev(0, 55); info->lo_inode = IMAGE * 10;
        info->lo_sizelimit = SYNTHETIC_IMAGE_BYTES; info->lo_flags = LOOP_FLAGS;
        model.status_reads++;
        if (model.fault == WRONG_BACKING ||
            (model.fault == OWNERSHIP_CHANGE && model.status_reads > 1)) info->lo_inode++;
        return 0;
    }
    if (request == LOOP_CONFIGURE) {
        struct loop_config *config = arg;
        static unsigned char expected[SYNTHETIC_IMAGE_BYTES];
        unsigned span;
        require(!model.configured && config->fd == IMAGE &&
                (model.flags[IMAGE] & O_ACCMODE) == O_RDONLY && model.file_mode == 0400,
                "configure held readonly RAM image only");
        require(config->block_size == 4096 &&
                config->info.lo_flags == (LO_FLAGS_READ_ONLY | LO_FLAGS_PARTSCAN | LO_FLAGS_AUTOCLEAR) &&
                config->info.lo_sizelimit == SYNTHETIC_IMAGE_BYTES && !config->info.lo_offset,
                "atomic readonly/partscan/autoclear 4 KiB configure");
        memset(expected, 0, sizeof(expected));
        for (span = 0; span < 5; span++) {
            const struct synthetic_span *data = &synthetic_cases[model.case_index].spans[span];
            memcpy(expected + data->offset, data->bytes, data->length);
        }
        require(!memcmp(expected, model.image, sizeof(expected)),
                "actual C sparse writes reconstruct the full compile-bound synthetic image");
        model.configures++;
        if (model.fault == CONFIGURE_BUSY) return fail(EBUSY);
        if (model.fault == CONFIGURE_FAIL) return fail(EIO);
        model.configured = true; model.clr = false; model.observer = false;
        if (model.fault == CANCEL_CONFIGURE) handle_signal(SIGTERM);
        return 0;
    }
    if (request == LOOP_CLR_FD) {
        require(model.configured && model.fault != OWNERSHIP_CHANGE && model.fault != WRONG_BACKING,
                "never detach foreign backing");
        model.detaches++;
        if (model.fault == DETACH_FAIL) return fail(EIO);
        model.clr = true;
        if (model.fault == CANCEL_TEARDOWN) handle_signal(SIGINT);
        return 0;
    }
    if (request == BLKROGET) { *(int *)arg = model.fault == WRONG_READONLY ? 0 : 1; return 0; }
    if (request == BLKSSZGET) { *(int *)arg = model.fault == WRONG_SECTOR ? 512 : 4096; return 0; }
    if (request == BLKGETSIZE64) {
        *(uint64_t *)arg = model.fault == WRONG_DEVICE_SIZE ? 4096 : SYNTHETIC_IMAGE_BYTES; return 0;
    }
    require(0, "no unrelated ioctl"); return -1;
}
static int fake_clock_gettime(clockid_t clock, struct timespec *value)
{
    require(clock == CLOCK_MONOTONIC, "monotonic bound only");
    value->tv_sec = 100 + (model.fault == EXPIRED && model.configured ? TIME_LIMIT_SECONDS : 0);
    value->tv_nsec = 0; return 0;
}
static DIR *fake_fdopendir(int fd) { require(fd == SYSFS, "only own loop sysfs"); return (DIR *)(uintptr_t)1; }
static struct dirent *fake_readdir(DIR *directory)
{
    static struct dirent entry;
    unsigned count = model.configured ? (unsigned)synthetic_cases[model.case_index].part_count : 0;
    require(directory == (DIR *)(uintptr_t)1, "adapted directory identity");
    if (model.fault == EXTRA_PARTITION && model.configured) count++;
    if (model.fault == STALE_PARTITIONS && model.observer) count = 1;
    if (model.directory_step++ == 0) {
        strcpy(entry.d_name, "uevent"); return &entry;
    }
    if (model.directory_step - 1 > count) return NULL;
    snprintf(entry.d_name, sizeof(entry.d_name), "loop7p%u", model.directory_step - 1);
    return &entry;
}
static int fake_closedir(DIR *directory)
{ require(directory == (DIR *)(uintptr_t)1, "adapted closedir"); return fake_close(SYSFS); }
static uid_t fake_getuid(void) { return model.fault == WRONG_UID ? 1000 : 0; }
static uid_t fake_geteuid(void) { return model.fault == WRONG_EUID ? 1000 : 0; }
static int fake_uname(struct utsname *identity)
{ memset(identity, 0, sizeof(*identity)); strcpy(identity->release, model.fault == WRONG_RELEASE ? "wrong" : "7.3.0-rc7-shiba-gpt-original1"); return 0; }
static char *fake_getenv(const char *name)
{ require(!strcmp(name, "SHIBA_DEBUG_TRIAL"), "only fixed cohort environment"); return model.fault == WRONG_TRIAL ? "wrong" : "mainline-gpt-original-v1"; }
static int fake_sigaction(int number, const struct sigaction *action, struct sigaction *old)
{ require((number == SIGINT || number == SIGTERM || number == SIGHUP) && action->sa_handler == handle_signal && !old && !(action->sa_flags & SA_RESTART), "cooperative non-restarting signal handler"); return 0; }

int main(void)
{
    enum fault fault;
    const char *release = "7.3.0-rc7-shiba-gpt-original1";
    const char *trial = "mainline-gpt-original-v1";
    require(cohort_allowed(1, 0, 0, release, trial,
            "rdinit=/init gpt shiba_trial=mainline-gpt-original-v1"), "exact cohort");
    require(!cohort_allowed(2, 0, 0, release, trial, "gpt shiba_trial=mainline-gpt-original-v1"), "no CLI");
    for (fault = NORMAL; fault <= CHANGED_OBSERVER_IDENTITY; fault++) {
        unsigned fd;
        int result;
        memset(&model, 0, sizeof(model)); model.fault = fault;
        result = helper_main(1);
        require(model.wrong_node_opens == 0,
                "wrong node must refuse before an ordinary device open");
        require(model.closed3 == 1, "fd3 closes exactly once first");
        for (fd = 10; fd <= 20; fd++) require(!model.active[fd], "all adapted fds closed");
        if (fault == NORMAL) {
            require(result == 0, "fixed synthetic session must complete and retire");
            require(model.configures == 6 && model.detaches == 6 && model.unlinks == 6 &&
                    model.unmounts == 1 && model.bytes == TOTAL_WRITE_BYTES,
                    "six cases with exact bounded sparse writes and retirement");
            require(strstr(model.output, "\"cases_passed\":6") &&
                    strstr(model.output, "\"partition35_number\":35") &&
                    strstr(model.output, "\"partition35_start\":832") &&
                    strstr(model.output, "\"partition35_size\":1112"), "observed p35 independent of minor");
        } else {
            require(result != 0, "fault refuses or fails closed");
            if (fault == UNMOUNT_FAIL)
                require(model.configures == 6 && model.unlinks == 6 && model.unmounts == 1,
                        "terminal unmount failure is not retried after six retired cases");
            else
                require(model.configures <= 1 && model.unlinks <= 1,
                        "failure stops later cases without retry");
        }
        if (fault == WRONG_UID || fault == WRONG_EUID || fault == WRONG_RELEASE)
            require(!model.opens && !model.configures && !model.writes, "wrong cohort before filesystem/device I/O");
        if (fault >= WRONG_TRIAL && fault <= DUPLICATE_TRIAL)
            require(!model.ram_opens && !model.configures && !model.writes, "invalid boot option before RAM/device work");
        if (fault == WRONG_COMMAND_FS)
            require(!model.ram_opens && !model.configures && !model.writes,
                    "boot option must come from actual procfs before RAM/device work");
        if (fault == CONFIGURE_BUSY || fault == CONFIGURE_FAIL || fault == LOOP_OCCUPIED)
            require(!model.detaches, "failed configure or occupied loop never detached");
        if (fault == OWNERSHIP_CHANGE || fault == WRONG_BACKING)
            require(!model.detaches && !model.unlinks && !model.unmounts && model.file && model.mounted,
                    "foreign backing never detached; RAM evidence preserved");
        if (fault == RETIREMENT_UNKNOWN || fault == DETACH_FAIL || fault == PARTITIONS_REMAIN ||
            fault == CLOSE_LOOP_FAIL || fault == STALE_PARTITIONS ||
            fault == WRONG_OBSERVER_NODE || fault == WRONG_OBSERVER_OWNER ||
            fault == CHANGED_OBSERVER_IDENTITY)
            require(!model.unlinks && !model.unmounts && model.file && model.mounted &&
                    !strstr(model.output, "\"retirement\":\"verified\""), "unknown retirement preserves RAM without JSON");
        if (fault == CANCEL_CONFIGURE || fault == CANCEL_TEARDOWN || fault == EXPIRED ||
            fault == WRONG_READONLY || fault == WRONG_SECTOR || fault == WRONG_DEVICE_SIZE || fault == PARSER_MISMATCH)
            require(model.detaches == 1 && model.unlinks == 1 && model.unmounts == 1,
                    "owned loop retires on mismatch/cancel/deadline before RAM cleanup");
    }
    memset(&model, 0, sizeof(model));
    require(helper_main(2) != 0 && !model.opens && !model.writes && !model.configures,
            "actual entry refuses every CLI argument before filesystem/device I/O");
    printf("%u adapted production-C cohort/RAM/loop/sysfs/signal/retirement controls passed; no real loop or mount action\n",
           (unsigned)CHANGED_OBSERVER_IDENTITY + 2);
    return 0;
}
