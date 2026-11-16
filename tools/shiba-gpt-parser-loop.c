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
#include "shiba-gpt-parser-cases.h"

#ifndef GPT_PARSER_LOOP_TEST
#define os_open open
#define os_openat openat
#define os_close close
#define os_read read
#define os_write write
#define os_pwrite pwrite
#define os_fstat fstat
#define os_fstatat fstatat
#define os_fstatfs fstatfs
#define os_fchmod fchmod
#define os_ftruncate ftruncate
#define os_fcntl fcntl
#define os_mkdirat mkdirat
#define os_unlinkat unlinkat
#define os_mount mount
#define os_umount2 umount2
#define os_ioctl ioctl
#define os_clock_gettime clock_gettime
#define os_fdopendir fdopendir
#define os_readdir readdir
#define os_closedir closedir
#define os_getuid getuid
#define os_geteuid geteuid
#define os_uname uname
#define os_getenv getenv
#define os_sigaction sigaction
#endif

#define SESSION_NAME "shiba-gpt-parser-loop"
#define MOUNT_PATH "/run/" SESSION_NAME "/ram"
#define TMPFS_BYTES (16U * 1024U * 1024U)
#define TOTAL_WRITE_BYTES (6U * SYNTHETIC_SPARSE_BYTES)
#define LOOP_FLAGS (LO_FLAGS_READ_ONLY | LO_FLAGS_PARTSCAN | LO_FLAGS_AUTOCLEAR)
#define TIME_LIMIT_SECONDS 30

_Static_assert(SYNTHETIC_IMAGE_BYTES == 1048576U, "fixed synthetic geometry");
_Static_assert(SYNTHETIC_CASE_COUNT == 6U, "fixed manual case subset");
_Static_assert(SYNTHETIC_SPARSE_BYTES == 41472U, "fixed sparse write bound");

static volatile sig_atomic_t interrupted;

struct case_result {
    unsigned partitions;
    bool partition35, passed;
    uint64_t start35, size35;
};

struct session {
    int run, base, ram, image, control, loop;
    unsigned index, started, passed, configured, retired;
    uint64_t logical_bytes, write_bytes;
    bool mounted, file_present, configured_here, uncertain;
    struct stat base_id, mount_id, underlying_id, image_id, loop_id;
    struct timespec start;
    char device[64], sysfs[128];
    struct case_result results[SYNTHETIC_CASE_COUNT];
};

static void handle_signal(int number)
{
    interrupted = number;
}

static int close_fd(int *fd)
{
    int old = *fd;
    *fd = -1;
    return old < 0 ? 0 : os_close(old);
}

static bool same_identity(const struct stat *a, const struct stat *b)
{
    return a->st_dev == b->st_dev && a->st_ino == b->st_ino && a->st_rdev == b->st_rdev &&
           a->st_uid == b->st_uid && a->st_gid == b->st_gid &&
           a->st_mode == b->st_mode &&
           (!S_ISREG(a->st_mode) || a->st_nlink == b->st_nlink);
}

static bool private_directory(const struct stat *st)
{
    return S_ISDIR(st->st_mode) && st->st_uid == 0 && st->st_gid == 0 &&
           (st->st_mode & 07777) == 0700;
}

static bool private_file(const struct stat *st, mode_t mode, off_t bytes)
{
    return S_ISREG(st->st_mode) && st->st_uid == 0 && st->st_gid == 0 &&
           st->st_nlink == 1 && (st->st_mode & 07777) == mode &&
           st->st_size == bytes;
}

static bool path_matches(int parent, const char *name, const struct stat *held)
{
    struct stat path;
    return os_fstatat(parent, name, &path, AT_SYMLINK_NOFOLLOW) == 0 &&
           same_identity(&path, held) &&
           (!S_ISREG(held->st_mode) || path.st_size == held->st_size);
}

static bool within_budget(struct session *s)
{
    struct timespec now;
    return !interrupted && os_clock_gettime(CLOCK_MONOTONIC, &now) == 0 &&
           now.tv_sec >= s->start.tv_sec &&
           now.tv_sec - s->start.tv_sec < TIME_LIMIT_SECONDS &&
           s->logical_bytes <= 6U * SYNTHETIC_IMAGE_BYTES &&
           s->write_bytes <= TOTAL_WRITE_BYTES;
}

static bool mount_matches(struct session *s)
{
    struct statfs fs;
    struct stat st;
    return s->ram >= 0 && os_fstat(s->ram, &st) == 0 &&
           private_directory(&st) && same_identity(&st, &s->mount_id) &&
           path_matches(s->base, "ram", &st) &&
           path_matches(s->run, SESSION_NAME, &s->base_id) &&
           os_fstatfs(s->ram, &fs) == 0 && fs.f_type == TMPFS_MAGIC &&
           fs.f_bsize > 0 && (uint64_t)fs.f_blocks * fs.f_bsize == TMPFS_BYTES &&
           (fs.f_flags & (ST_NODEV | ST_NOSUID | ST_NOEXEC)) ==
               (ST_NODEV | ST_NOSUID | ST_NOEXEC) && !(fs.f_flags & ST_RDONLY);
}

static int prepare_ram(struct session *s)
{
    struct stat st;
    struct statfs fs;
    int marker = -1;

    s->run = os_open("/run", O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW, 0);
    if (s->run < 0 || os_fstat(s->run, &st) || !S_ISDIR(st.st_mode) ||
        st.st_uid || (st.st_mode & 0022) || os_fstatfs(s->run, &fs) ||
        fs.f_type != TMPFS_MAGIC || os_mkdirat(s->run, SESSION_NAME, 0700))
        return -1;
    s->base = os_openat(s->run, SESSION_NAME,
                       O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW, 0);
    if (s->base < 0 || os_fstat(s->base, &s->base_id) ||
        !private_directory(&s->base_id) ||
        !path_matches(s->run, SESSION_NAME, &s->base_id))
        return -1;
    if (!within_budget(s))
        return -1;
    marker = os_openat(s->base, "once",
                       O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0400);
    if (marker < 0)
        return -1;
    if (os_fstat(marker, &st) || !private_file(&st, 0400, 0) ||
        !path_matches(s->base, "once", &st)) {
        close_fd(&marker);
        return -1;
    }
    if (close_fd(&marker) || os_mkdirat(s->base, "ram", 0700))
        return -1;
    s->ram = os_openat(s->base, "ram",
                      O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW, 0);
    if (s->ram < 0 || os_fstat(s->ram, &s->underlying_id) ||
        !private_directory(&s->underlying_id) ||
        !path_matches(s->base, "ram", &s->underlying_id))
        return -1;
    if (close_fd(&s->ram))
        return -1;
    if (!within_budget(s) ||
        os_mount("tmpfs", MOUNT_PATH, "tmpfs", MS_NODEV | MS_NOSUID | MS_NOEXEC,
                 "size=16m,mode=0700"))
        return -1;
    s->mounted = true;
    s->ram = os_openat(s->base, "ram",
                      O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW, 0);
    if (s->ram < 0 || os_fstat(s->ram, &s->mount_id) ||
        s->mount_id.st_dev == s->underlying_id.st_dev || !mount_matches(s)) {
        s->uncertain = true;
        return -1;
    }
    return 0;
}

static bool image_matches(struct session *s, mode_t mode, off_t bytes)
{
    struct stat st;
    struct statfs fs;
    return mount_matches(s) && os_fstat(s->image, &st) == 0 &&
           private_file(&st, mode, bytes) &&
           st.st_dev == s->mount_id.st_dev &&
           st.st_dev == s->image_id.st_dev && st.st_ino == s->image_id.st_ino &&
           os_fstatfs(s->image, &fs) == 0 && fs.f_type == TMPFS_MAGIC &&
           path_matches(s->ram, "image.bin", &st);
}

static int render_case(struct session *s, const struct synthetic_case *test)
{
    size_t i;
    struct stat st;

    if (!within_budget(s) || !mount_matches(s))
        return -1;
    s->image = os_openat(s->ram, "image.bin",
                         O_RDWR | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (s->image < 0)
        return -1;
    s->file_present = true;
    if (os_fstat(s->image, &s->image_id) || !image_matches(s, 0600, 0)) {
        s->uncertain = true;
        return -1;
    }
    if (os_ftruncate(s->image, SYNTHETIC_IMAGE_BYTES))
        return -1;
    s->image_id.st_size = SYNTHETIC_IMAGE_BYTES;
    s->logical_bytes += SYNTHETIC_IMAGE_BYTES;
    for (i = 0; i < 5; i++) {
        const struct synthetic_span *span = &test->spans[i];
        ssize_t written;
        if (!within_budget(s) || !image_matches(s, 0600, SYNTHETIC_IMAGE_BYTES) ||
            span->offset > SYNTHETIC_IMAGE_BYTES ||
            span->length > SYNTHETIC_IMAGE_BYTES - span->offset ||
            s->write_bytes + span->length > TOTAL_WRITE_BYTES)
            return -1;
        written = os_pwrite(s->image, span->bytes, span->length, span->offset);
        if (written > 0 && (size_t)written <= span->length)
            s->write_bytes += (uint64_t)written;
        if (written != (ssize_t)span->length)
            return -1;
    }
    if (os_fchmod(s->image, 0400))
        return -1;
    s->image_id.st_mode = S_IFREG | 0400;
    if (!image_matches(s, 0400, SYNTHETIC_IMAGE_BYTES) ||
        os_fstat(s->image, &st))
        return -1;
    s->image_id = st;
    if (close_fd(&s->image)) {
        s->uncertain = true;
        return -1;
    }
    s->image = os_openat(s->ram, "image.bin", O_RDONLY | O_CLOEXEC | O_NOFOLLOW, 0);
    if (s->image < 0 || !image_matches(s, 0400, SYNTHETIC_IMAGE_BYTES) ||
        (os_fcntl(s->image, F_GETFL) & O_ACCMODE) != O_RDONLY)
        return -1;
    return 0;
}

static bool loop_metadata(const struct stat *st, unsigned index)
{
    return S_ISBLK(st->st_mode) && !st->st_uid &&
           major(st->st_rdev) == 7 && minor(st->st_rdev) == index;
}

static bool control_metadata(const struct stat *st)
{
    return S_ISCHR(st->st_mode) && !st->st_uid &&
           major(st->st_rdev) == 10 && minor(st->st_rdev) == 237;
}

static bool loop_node(int fd, unsigned index, struct stat *st)
{
    return os_fstat(fd, st) == 0 && loop_metadata(st, index);
}

static bool backing_matches(struct session *s)
{
    struct loop_info64 info = {0};
    struct stat st;
    return loop_node(s->loop, s->index, &st) && same_identity(&st, &s->loop_id) &&
           os_ioctl(s->loop, LOOP_GET_STATUS64, &info) == 0 &&
           info.lo_number == s->index && info.lo_device == (uint64_t)s->image_id.st_dev &&
           info.lo_inode == (uint64_t)s->image_id.st_ino && !info.lo_offset &&
           info.lo_sizelimit == SYNTHETIC_IMAGE_BYTES && !info.lo_encrypt_type &&
           info.lo_flags == LOOP_FLAGS;
}

static int configure_loop(struct session *s)
{
    struct stat st, before;
    struct loop_info64 unused = {0};
    struct loop_config config = {0};
    int index, readonly = 0, sector_size = 0;
    uint64_t bytes = 0;

    if (!within_budget(s) || !image_matches(s, 0400, SYNTHETIC_IMAGE_BYTES))
        return -1;
    if (s->control < 0) {
        if (os_fstatat(AT_FDCWD, "/dev/loop-control", &before, AT_SYMLINK_NOFOLLOW) ||
            !control_metadata(&before))
            return -1;
        s->control = os_open("/dev/loop-control", O_RDONLY | O_CLOEXEC | O_NOFOLLOW, 0);
        if (s->control < 0 || os_fstat(s->control, &st) || !control_metadata(&st) ||
            !same_identity(&before, &st))
            return -1;
    }
    index = os_ioctl(s->control, LOOP_CTL_GET_FREE, NULL);
    if (index < 0 || index > 4095)
        return -1;
    s->index = (unsigned)index;
    snprintf(s->device, sizeof(s->device), "/dev/loop%u", s->index);
    snprintf(s->sysfs, sizeof(s->sysfs), "/sys/devices/virtual/block/loop%u", s->index);
    if (os_fstatat(AT_FDCWD, s->device, &before, AT_SYMLINK_NOFOLLOW) ||
        !loop_metadata(&before, s->index))
        return -1;
    s->loop = os_open(s->device, O_RDONLY | O_EXCL | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW, 0);
    if (s->loop < 0 || !loop_node(s->loop, s->index, &s->loop_id) ||
        !same_identity(&before, &s->loop_id))
        return -1;
    errno = 0;
    if (os_ioctl(s->loop, LOOP_GET_STATUS64, &unused) != -1 || errno != ENXIO)
        return -1;
    config.fd = (uint32_t)s->image;
    config.block_size = 4096;
    config.info.lo_flags = LOOP_FLAGS;
    config.info.lo_sizelimit = SYNTHETIC_IMAGE_BYTES;
    memcpy(config.info.lo_file_name, SESSION_NAME, sizeof(SESSION_NAME));
    if (!within_budget(s) || os_ioctl(s->loop, LOOP_CONFIGURE, &config))
        return -1;
    s->configured_here = true;
    s->configured++;
    if (!within_budget(s) || !backing_matches(s) ||
        os_ioctl(s->loop, BLKROGET, &readonly) || readonly != 1 ||
        os_ioctl(s->loop, BLKSSZGET, &sector_size) || sector_size != 4096 ||
        os_ioctl(s->loop, BLKGETSIZE64, &bytes) || bytes != SYNTHETIC_IMAGE_BYTES)
        return -1;
    return 0;
}

static int read_number(int directory, const char *name, uint64_t *value)
{
    char text[32];
    int fd = os_openat(directory, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW, 0);
    struct stat st;
    struct statfs fs;
    ssize_t length;
    size_t i;
    uint64_t number = 0;
    if (fd < 0)
        return -1;
    if (os_fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_uid ||
        os_fstatfs(fd, &fs) || fs.f_type != SYSFS_MAGIC) {
        close_fd(&fd);
        return -1;
    }
    length = os_read(fd, text, sizeof(text));
    if (close_fd(&fd) || length < 2 || length >= (ssize_t)sizeof(text) ||
        text[length - 1] != '\n')
        return -1;
    for (i = 0; i < (size_t)length - 1; i++) {
        unsigned digit = (unsigned char)text[i] - '0';
        if (digit > 9 || number > (UINT64_MAX - digit) / 10)
            return -1;
        number = number * 10 + digit;
    }
    *value = number;
    return 0;
}

static int scan_partitions(struct session *s, const struct synthetic_case *test,
                           struct case_result *result)
{
    int fd = -1, part = -1, failed = -1;
    DIR *directory = NULL;
    struct dirent *entry;
    struct stat st;
    struct statfs fs;
    uint64_t seen = 0;
    unsigned scanned = 0, count = 0;
    char prefix[64];
    size_t expected = test ? test->part_count : 0;

    fd = os_open(s->sysfs, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW, 0);
    if (fd < 0 || os_fstat(fd, &st) || !S_ISDIR(st.st_mode) || st.st_uid ||
        os_fstatfs(fd, &fs) || fs.f_type != SYSFS_MAGIC)
        goto out;
    directory = os_fdopendir(fd);
    if (!directory)
        goto out;
    snprintf(prefix, sizeof(prefix), "loop%up", s->index);
    for (;;) {
        uint64_t number, start, size;
        char canonical[64], *end;
        unsigned long named;
        if (test && !within_budget(s))
            goto out;
        errno = 0;
        entry = os_readdir(directory);
        if (!entry) {
            if (errno)
                goto out;
            break;
        }
        if (++scanned > 512)
            goto out;
        if (strncmp(entry->d_name, prefix, strlen(prefix)))
            continue;
        named = strtoul(entry->d_name + strlen(prefix), &end, 10);
        if (*end || !named || named > 35)
            goto out;
        snprintf(canonical, sizeof(canonical), "loop%up%lu", s->index, named);
        if (strcmp(canonical, entry->d_name))
            goto out;
        part = os_openat(fd, entry->d_name,
                         O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW, 0);
        if (part < 0 || os_fstat(part, &st) || !S_ISDIR(st.st_mode) || st.st_uid ||
            read_number(part, "partition", &number) || read_number(part, "start", &start) ||
            read_number(part, "size", &size) || close_fd(&part))
            goto out;
        if (!test || number != named || number > expected ||
            test->parts[number - 1].number != number ||
            test->parts[number - 1].start != start ||
            test->parts[number - 1].size != size || (seen & (UINT64_C(1) << number)))
            goto out;
        seen |= UINT64_C(1) << number;
        count++;
        if (result && number == 35) {
            result->partition35 = true;
            result->start35 = start;
            result->size35 = size;
        }
    }
    if (count != expected)
        goto out;
    if (result)
        result->partitions = count;
    failed = 0;
out:
    if (close_fd(&part))
        failed = -1;
    if (directory) {
        fd = -1;
        if (os_closedir(directory))
            failed = -1;
    }
    if (close_fd(&fd))
        failed = -1;
    return failed;
}

static int retire_loop(struct session *s)
{
    struct loop_info64 info = {0};
    struct stat st, before;
    int observer = -1;

    if (s->loop < 0)
        return s->configured_here ? -1 : 0;
    if (!s->configured_here)
        return close_fd(&s->loop);
    if (!backing_matches(s) || os_ioctl(s->loop, LOOP_CLR_FD, NULL) ||
        close_fd(&s->loop))
        goto uncertain;
    if (os_fstatat(AT_FDCWD, s->device, &before, AT_SYMLINK_NOFOLLOW) ||
        !loop_metadata(&before, s->index) || !same_identity(&before, &s->loop_id))
        goto uncertain;
    observer = os_open(s->device, O_RDONLY | O_EXCL | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW, 0);
    if (observer < 0 || !loop_node(observer, s->index, &st) ||
        !same_identity(&st, &before) || !same_identity(&st, &s->loop_id))
        goto uncertain;
    errno = 0;
    if (os_ioctl(observer, LOOP_GET_STATUS64, &info) != -1 || errno != ENXIO ||
        scan_partitions(s, NULL, NULL) || close_fd(&observer))
        goto uncertain;
    s->configured_here = false;
    s->retired++;
    return 0;
uncertain:
    s->uncertain = true;
    close_fd(&s->loop);
    close_fd(&observer);
    return -1;
}

static int cleanup_case(struct session *s)
{
    int failed = retire_loop(s);
    if (close_fd(&s->image)) {
        s->uncertain = true;
        failed = -1;
    }
    if (s->uncertain)
        return -1;
    if (s->file_present) {
        if (!mount_matches(s) ||
            !path_matches(s->ram, "image.bin", &s->image_id) ||
            os_unlinkat(s->ram, "image.bin", 0)) {
            s->uncertain = true;
            return -1;
        }
        s->file_present = false;
    }
    return failed;
}

static int cleanup_session(struct session *s)
{
    int failed = cleanup_case(s);
    if (close_fd(&s->control)) {
        s->uncertain = true;
        failed = -1;
    }
    if (s->mounted && !s->uncertain) {
        if (!mount_matches(s) || close_fd(&s->ram) || os_umount2(MOUNT_PATH, 0)) {
            s->uncertain = true;
            failed = -1;
        } else {
            s->mounted = false;
            if (!path_matches(s->base, "ram", &s->underlying_id) ||
                os_unlinkat(s->base, "ram", AT_REMOVEDIR)) {
                s->uncertain = true;
                failed = -1;
            }
        }
    }
    if (close_fd(&s->ram) | close_fd(&s->base) | close_fd(&s->run)) {
        s->uncertain = true;
        failed = -1;
    }
    return failed;
}

static bool output_stream(int fd)
{
    struct stat st;
    unsigned device_major, device_minor;
    if (os_fstat(fd, &st))
        return false;
    if (S_ISFIFO(st.st_mode) || S_ISSOCK(st.st_mode))
        return true;
    if (!S_ISCHR(st.st_mode))
        return false;
    device_major = major(st.st_rdev);
    device_minor = minor(st.st_rdev);
    return (device_major == 5 && device_minor <= 1) ||
           (device_major >= 136 && device_major <= 143) ||
           (device_major == 1 && device_minor == 3);
}

static int emit_status(struct session *s, const char *status)
{
    char buffer[4096];
    size_t used;
    unsigned i;
    int n = snprintf(buffer, sizeof(buffer),
        "{\"kind\":\"shiba-gpt-parser-loop\",\"status\":\"%s\","
        "\"force_gpt\":true,\"cases_started\":%u,\"cases_passed\":%u,"
        "\"loops_configured\":%u,\"loops_retired\":%u,\"retirement\":\"verified\","
        "\"logical_bytes\":%" PRIu64 ",\"pwrite_bytes\":%" PRIu64 ",\"media_writes\":0,\"cases\":[",
        status, s->started, s->passed, s->configured, s->retired,
        s->logical_bytes, s->write_bytes);
    if (n < 0 || (size_t)n >= sizeof(buffer))
        return -1;
    used = (size_t)n;
    for (i = 0; i < s->started; i++) {
        struct case_result *r = &s->results[i];
        n = snprintf(buffer + used, sizeof(buffer) - used,
            "%s{\"name\":\"%s\",\"passed\":%s,\"partitions\":%u,"
            "\"partition35_number\":%u,\"partition35_start\":%" PRIu64 ","
            "\"partition35_size\":%" PRIu64 "}", i ? "," : "", synthetic_cases[i].name,
            r->passed ? "true" : "false", r->partitions, r->partition35 ? 35 : 0,
            r->start35, r->size35);
        if (n < 0 || (size_t)n >= sizeof(buffer) - used)
            return -1;
        used += (size_t)n;
    }
    if (used + 4 > sizeof(buffer))
        return -1;
    memcpy(buffer + used, "]}\n", 3);
    used += 3;
    return output_stream(STDOUT_FILENO) &&
           os_write(STDOUT_FILENO, buffer, used) == (ssize_t)used ? 0 : -1;
}

static bool token_is(const char *token, size_t length, const char *wanted)
{
    return length == strlen(wanted) && !memcmp(token, wanted, length);
}

static bool cohort_allowed(int argc, uid_t uid, uid_t euid, const char *release,
                           const char *trial, const char *cmdline)
{
    unsigned gpt = 0, trials = 0;
    const char *p;

    if (argc != 1 || uid || euid || !release || !trial || !cmdline ||
        strcmp(release, "7.3.0-rc7-shiba-gpt-original1") ||
        strcmp(trial, "mainline-gpt-original-v1") || strlen(cmdline) >= 8192)
        return false;
    for (p = cmdline; *p;) {
        const char *start;
        size_t length;
        while (*p == ' ' || *p == '\t' || *p == '\n')
            p++;
        if (!*p)
            break;
        start = p;
        while (*p && *p != ' ' && *p != '\t' && *p != '\n')
            p++;
        length = (size_t)(p - start);
        if (length >= 3 && !memcmp(start, "gpt", 3)) {
            if (!token_is(start, length, "gpt"))
                return false;
            gpt++;
        }
        if (length >= 12 && !memcmp(start, "shiba_trial=", 12)) {
            if (!token_is(start, length,
                          "shiba_trial=mainline-gpt-original-v1"))
                return false;
            trials++;
        }
    }
    return gpt == 1 && trials == 1;
}

static int helper_main(int argc)
{
    struct session s = {.run = -1, .base = -1, .ram = -1, .image = -1,
                        .control = -1, .loop = -1};
    struct utsname identity;
    struct sigaction action = {0};
    struct stat command_stat;
    struct statfs command_fs;
    char command_line[8192];
    const char *status = "refused";
    int cmd = -1, result = 1;
    ssize_t length;
    unsigned i;

    interrupted = 0;
    if (os_close(3) && errno != EBADF)
        goto unknown;
    if (!output_stream(STDOUT_FILENO) || !output_stream(STDERR_FILENO))
        return 1;
    if (argc != 1 || os_getuid() || os_geteuid() || os_uname(&identity) ||
        strcmp(identity.release, "7.3.0-rc7-shiba-gpt-original1"))
        goto out;
    cmd = os_open("/proc/cmdline", O_RDONLY | O_CLOEXEC | O_NOFOLLOW, 0);
    if (cmd < 0)
        goto out;
    if (os_fstat(cmd, &command_stat) || !S_ISREG(command_stat.st_mode) ||
        command_stat.st_uid || os_fstatfs(cmd, &command_fs) ||
        command_fs.f_type != PROC_SUPER_MAGIC)
        goto out;
    length = os_read(cmd, command_line, sizeof(command_line) - 1);
    if (close_fd(&cmd) || length <= 0 || length >= (ssize_t)sizeof(command_line) - 1 ||
        memchr(command_line, 0, (size_t)length))
        goto out;
    command_line[length] = 0;
    if (!cohort_allowed(argc, os_getuid(), os_geteuid(), identity.release,
                        os_getenv("SHIBA_DEBUG_TRIAL"), command_line))
        goto out;
    action.sa_handler = handle_signal;
    sigemptyset(&action.sa_mask);
    if (os_sigaction(SIGINT, &action, NULL) || os_sigaction(SIGTERM, &action, NULL) ||
        os_sigaction(SIGHUP, &action, NULL) ||
        os_clock_gettime(CLOCK_MONOTONIC, &s.start))
        goto out;
    status = "failed";
    if (!within_budget(&s) || prepare_ram(&s))
        goto out;
    for (i = 0; i < SYNTHETIC_CASE_COUNT; i++) {
        if (!within_budget(&s))
            goto out;
        s.started++;
        if (render_case(&s, &synthetic_cases[i]) || configure_loop(&s) ||
            !within_budget(&s) ||
            scan_partitions(&s, &synthetic_cases[i], &s.results[i]) ||
            !within_budget(&s) || cleanup_case(&s))
            goto out;
        s.results[i].passed = true;
        s.passed++;
    }
    status = "passed";
    result = 0;
out:
    if (close_fd(&cmd) || cleanup_session(&s))
        result = 1;
    if (s.uncertain)
        goto unknown;
    if (interrupted) {
        status = "cancelled";
        result = 1;
    }
    if (result && !strcmp(status, "passed"))
        status = "failed";
    if (emit_status(&s, status))
        return 1;
    return result;
unknown:
    {
        static const char refusal[] =
            "shiba-gpt-parser-loop: retirement uncertain; preserve RAM state\n";
        if (output_stream(STDERR_FILENO) &&
            os_write(STDERR_FILENO, refusal, sizeof(refusal) - 1) !=
                (ssize_t)(sizeof(refusal) - 1))
            return 1;
    }
    return 1;
}

#ifndef GPT_PARSER_LOOP_TEST
int main(int argc, char **argv)
{
    (void)argv;
    return helper_main(argc);
}
#endif
