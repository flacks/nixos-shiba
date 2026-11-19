/* Fixed Shiba GPT workers. The caller provides archive delivery, same-boot
 * provenance and Android boot quarantine.
 */
#define _GNU_SOURCE
#include "shiba-ufs-gpt-forward-core.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/capability.h>
#include <linux/fs.h>
#include <linux/magic.h>
#include <signal.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/utsname.h>
#include <sys/vfs.h>
#include <time.h>
#include <unistd.h>

#ifndef GPT_ROLLBACK_ORIGINAL_PRIMARY_SHA256
#define GPT_ROLLBACK_ORIGINAL_PRIMARY_SHA256 "0000000000000000000000000000000000000000000000000000000000000000"
#endif
#ifndef GPT_ROLLBACK_ORIGINAL_BACKUP_SHA256
#define GPT_ROLLBACK_ORIGINAL_BACKUP_SHA256 "0000000000000000000000000000000000000000000000000000000000000000"
#endif
#ifndef GPT_ROLLBACK_PROPOSED_PRIMARY_SHA256
#define GPT_ROLLBACK_PROPOSED_PRIMARY_SHA256 "0000000000000000000000000000000000000000000000000000000000000000"
#endif
#ifndef GPT_ROLLBACK_PROPOSED_BACKUP_SHA256
#define GPT_ROLLBACK_PROPOSED_BACKUP_SHA256 "0000000000000000000000000000000000000000000000000000000000000000"
#endif
#if defined(GPT_FORWARD_PRIMARY_HEADER_PILOT) && !defined(GPT_HEADER_FIRST_DEVICE)
#error "The primary header pilot requires the forward device adapter"
#endif
#ifdef GPT_FORWARD_PRIMARY_CRC_PILOT
#define GPT_FORWARD_COMMAND "invalidate-primary-crc"
#define GPT_FORWARD_REPORT_KIND "shiba-ufs-gpt-primary-crc-pilot-v1"
#define GPT_FORWARD_VERIFIED_FIELD "primary_crc_only_verified"
#elif defined(GPT_FORWARD_PRIMARY_HEADER_PILOT)
#define GPT_FORWARD_COMMAND "widen-primary"
#define GPT_FORWARD_REPORT_KIND "shiba-ufs-gpt-primary-header-pilot-v1"
#define GPT_FORWARD_VERIFIED_FIELD "widened_primary_verified"
#else
#define GPT_FORWARD_COMMAND "apply"
#define GPT_FORWARD_REPORT_KIND "shiba-ufs-gpt-forward-v1"
#define GPT_FORWARD_VERIFIED_FIELD "proposed_pair_verified"
#endif
#ifdef GPT_HEADER_FIRST_DEVICE
#ifdef GPT_ROLLBACK_BACKUP_MARKER_PILOT
#error "The GPT forward and marker profiles are exclusive"
#endif
enum { GPT_DEVICE_HEADER_FIRST = 1 };
#ifdef GPT_FORWARD_PRIMARY_HEADER_PILOT
#define GPT_DEVICE_RELEASE "7.3.0-rc7-shiba-gpt-primary-header-pilot1"
#ifdef GPT_FORWARD_PRIMARY_CRC_PILOT
#define GPT_DEVICE_RAM "/run/shiba-gpt-primary-crc-pilot"
#define GPT_DEVICE_TRIAL "mainline-gpt-primary-crc-pilot-v1"
#else
#define GPT_DEVICE_RAM "/run/shiba-gpt-primary-header-pilot"
#define GPT_DEVICE_TRIAL "mainline-gpt-primary-header-pilot-v1"
#endif
#else
#define GPT_DEVICE_RAM "/run/shiba-gpt-forward"
#define GPT_DEVICE_RELEASE "7.3.0-rc7-shiba-gpt-header-first1"
#define GPT_DEVICE_TRIAL "mainline-gpt-forward-v1"
#endif
#define GPT_DEVICE_GRANT_NAME "shiba_gpt_write"
#define GPT_DEVICE_OTHER_GRANT "shiba_gpt_rollback"
#else
enum { GPT_DEVICE_HEADER_FIRST = 0 };
#define GPT_DEVICE_RAM "/run/shiba-gpt-rollback"
#define GPT_DEVICE_GRANT_NAME "shiba_gpt_rollback"
#define GPT_DEVICE_OTHER_GRANT "shiba_gpt_write"
#define GPT_DEVICE_RELEASE "7.3.0-rc7-shiba-gpt-rollback1"
#define GPT_DEVICE_TRIAL "mainline-gpt-rollback-v1"
#endif
#define GPT_DEVICE_GRANT_DIR "/sys/class/block/sda/device/scsi_disk/0:0:0:0/"
#define GPT_DEVICE_GRANT GPT_DEVICE_GRANT_DIR GPT_DEVICE_GRANT_NAME
#define GPT_FORWARD_APPLY ((enum gpt_repair_role)5)
#define GPT_FORWARD_MAX_IO (4U + 4U * GPT_FORWARD_STEPS)
#define ROLLBACK_ASSET_BYTES (2U * GPT_ROLLBACK_PAIR_BYTES)
#define ROLLBACK_MAX_IO 14U
#define ROLLBACK_BYTES (499490816ULL * 512ULL)

struct rollback_context {
    int fd, grant;
    enum gpt_repair_role role;
    const unsigned char *marker_original_table;
    const unsigned char *forward_proposal;
    unsigned io_calls, write_calls, flush_calls;
    int active, io_failed, last_errno, last_status, close_errors, forward_granted;
};
static volatile sig_atomic_t rollback_abort_requested;

static void rollback_abort(int number)
{
    (void)number;
    rollback_abort_requested = 1;
}

static int rollback_in_time(void)
{
    struct timespec now;
    return !clock_gettime(CLOCK_BOOTTIME, &now) && now.tv_sec >= 0 && now.tv_sec < 300 &&
        now.tv_nsec >= 0 && now.tv_nsec < 1000000000L;
}

static int rollback_stopped(void *unused)
{
    (void)unused;
    return !rollback_in_time() || rollback_abort_requested;
}

static int rollback_sha(const char *text, unsigned char result[32])
{
    static const char hex[] = "0123456789abcdef";
    unsigned nonzero = 0;
    if (!text || strlen(text) != 64) return 0;
    for (unsigned i = 0; i < 32; i++) {
        const char *a = strchr(hex, text[2 * i]);
        const char *b = strchr(hex, text[2 * i + 1]);
        if (!a || !b) return 0;
        result[i] = (unsigned char)(((a - hex) << 4) | (b - hex));
        nonzero |= result[i];
    }
    return nonzero != 0;
}

/* A counted literal token is mandatory. Quoting or aliases never enables it. */
static int rollback_cmdline(const char *text)
{
    unsigned gpt = 0, trial = 0;
    const char *p = text;
    if (!text || strlen(text) >= 16384) return 0;
    while (*p) {
        const char *start;
        char plain[16384];
        size_t length = 0;
        int quoted = 0, saw_quote = 0;
        while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') p++;
        if (!*p) break;
        start = p;
        while (*p && (quoted || (*p != ' ' && *p != '\t' && *p != '\r' && *p != '\n'))) {
            unsigned char c = (unsigned char)*p++;
            if (c == '"') { quoted = !quoted; saw_quote = 1; continue; }
            if (c < 32 || c > 126 || length + 1 >= sizeof(plain)) return 0;
            plain[length++] = c == '-' ? '_' : (char)c;
        }
        if (quoted) return 0;
        plain[length] = 0;
        if (!strcmp(plain, "__")) {
            if (saw_quote || (size_t)(p - start) != 2 || memcmp(start, "--", 2)) return 0;
            break;
        }
        if (!strncmp(plain, "gpt", 3)) {
            if (saw_quote || (size_t)(p - start) != 3 || memcmp(start, "gpt", 3) || ++gpt != 1) return 0;
        }
        if (!strncmp(plain, "shiba_trial", 11)) {
            static const char token[] = "shiba_trial=" GPT_DEVICE_TRIAL;
            if (saw_quote || (size_t)(p - start) != sizeof(token) - 1 ||
                memcmp(start, token, sizeof(token) - 1) || ++trial != 1) return 0;
        }
    }
    return gpt == 1 && trial == 1;
}

static int rollback_same(const struct stat *a, const struct stat *b)
{
    return a->st_dev == b->st_dev && a->st_ino == b->st_ino && a->st_rdev == b->st_rdev &&
        a->st_mode == b->st_mode && a->st_uid == b->st_uid && a->st_gid == b->st_gid &&
        a->st_nlink == b->st_nlink && a->st_size == b->st_size;
}

static int rollback_reopen(int metadata, int flags, const struct stat *before)
{
    char path[64];
    struct stat after;
    int fd;
    if (snprintf(path, sizeof(path), "/proc/self/fd/%d", metadata) >= (int)sizeof(path)) return -1;
    /* Only this alias of the already validated held object follows a symlink. */
    fd = open(path, flags | O_CLOEXEC);
    if (fd < 0) return -1;
    if (fstat(fd, &after) || !rollback_same(before, &after)) { close(fd); return -1; }
    return fd;
}

static int rollback_text(const char *path, char *out, size_t capacity, int optional)
{
    struct stat s;
    struct statfs fs;
    int metadata = open(path, O_PATH | O_NOFOLLOW | O_CLOEXEC);
    int fd = -1, ok = 0;
    size_t used = 0;
    if (metadata < 0) return optional && errno == ENOENT ? -2 : -1;
    if (capacity < 2 || fstat(metadata, &s) || !S_ISREG(s.st_mode) || s.st_uid ||
        fstatfs(metadata, &fs) || (strncmp(path, "/sys/", 5) ?
        fs.f_type != PROC_SUPER_MAGIC : fs.f_type != SYSFS_MAGIC)) goto out;
    fd = rollback_reopen(metadata, O_RDONLY | O_NONBLOCK, &s);
    if (fd < 0) goto out;
    while (used < capacity - 1) {
        ssize_t n;
        if (rollback_abort_requested) goto out;
        n = read(fd, out + used, capacity - 1 - used);
        if (n < 0) goto out;
        if (!n) { ok = 1; break; }
        used += (size_t)n;
    }
    if (!ok || memchr(out, 0, used)) { ok = 0; goto out; }
    out[used] = 0;
 out:
    if (fd >= 0 && close(fd)) ok = 0;
    if (close(metadata)) ok = 0;
    return ok ? (int)used : -1;
}

static int rollback_equals(const char *path, const char *expected)
{
    char text[128];
    return rollback_text(path, text, sizeof(text), 0) >= 0 && !strcmp(text, expected);
}

static int rollback_empty_directory(const char *path)
{
    DIR *directory = opendir(path);
    struct dirent *entry;
    int ok = 0;
    unsigned count = 0;
    if (!directory) return 0;
    errno = 0;
    while ((entry = readdir(directory))) {
        if (++count > 2 || (strcmp(entry->d_name, ".") && strcmp(entry->d_name, ".."))) goto out;
        errno = 0;
    }
    ok = errno == 0;
 out:
    if (closedir(directory)) ok = 0;
    return ok;
}

static int rollback_block_inventory(void)
{
    DIR *directory = opendir("/sys/class/block");
    struct dirent *entry;
    unsigned scanned = 0, disks = 0;
    int ok = 0;
    if (!directory) return 0;
    errno = 0;
    while ((entry = readdir(directory))) {
        char base[PATH_MAX], path[PATH_MAX];
        const char *name = entry->d_name;
        struct stat s;
        if (!strcmp(name, ".") || !strcmp(name, "..")) continue;
        if (++scanned > 128 || strlen(name) > 24 || strncmp(name, "sd", 2) || name[2] < 'a' || name[2] > 'd') goto out;
        for (const char *p = name + 3; *p; p++) if (*p < '0' || *p > '9') goto out;
        if (snprintf(base, sizeof(base), "/sys/class/block/%s", name) >= (int)sizeof(base)) goto out;
        if (snprintf(path, sizeof(path), "%s/ro", base) >= (int)sizeof(path) || !rollback_equals(path, "1\n")) goto out;
        if (snprintf(path, sizeof(path), "%s/holders", base) >= (int)sizeof(path) || !rollback_empty_directory(path)) goto out;
        if (snprintf(path, sizeof(path), "%s/partition", base) >= (int)sizeof(path)) goto out;
        errno = 0;
        if (lstat(path, &s)) {
            if (errno != ENOENT || name[3] || ++disks > 4) goto out;
            if (snprintf(path, sizeof(path), "%s/queue/logical_block_size", base) >= (int)sizeof(path) ||
                !rollback_equals(path, "4096\n")) goto out;
            if (snprintf(path, sizeof(path), "%s/queue/physical_block_size", base) >= (int)sizeof(path) ||
                !rollback_equals(path, "4096\n")) goto out;
        } else if (!name[3] || !S_ISREG(s.st_mode) || s.st_uid) goto out;
        errno = 0;
    }
    ok = !errno && disks == 4;
 out:
    if (closedir(directory)) ok = 0;
    return ok;
}

static int rollback_mounts_idle(void)
{
    char text[65536], *save = NULL, *line;
    if (rollback_text("/proc/self/mounts", text, sizeof(text), 0) <= 0) return 0;
    for (line = strtok_r(text, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
        char source[4096], target[4096], type[32], options[4096], extra;
        unsigned dump, pass;
        if (sscanf(line, "%4095s %4095s %31s %4095s %u %u %c", source, target, type, options, &dump, &pass, &extra) != 6 ||
            !strncmp(source, "/dev/", 5) || (strcmp(type, "rootfs") && strcmp(type, "tmpfs") &&
            strcmp(type, "devtmpfs") && strcmp(type, "proc") && strcmp(type, "sysfs") &&
            strcmp(type, "devpts") && strcmp(type, "configfs"))) return 0;
    }
    int n = rollback_text("/proc/swaps", text, sizeof(text), 1);
    if (n == -2) return 1;
    if (n <= 0) return 0;
    const char *headers[] = {"Filename", "Type", "Size", "Used", "Priority"};
    save = NULL;
    for (unsigned i = 0; i < 5; i++) {
        char *token = strtok_r(i ? NULL : text, " \t\r\n", &save);
        if (!token || strcmp(token, headers[i])) return 0;
    }
    return strtok_r(NULL, " \t\r\n", &save) == NULL;
}

static int rollback_topology(void)
{
    char block[PATH_MAX], hctl[PATH_MAX], path[PATH_MAX], actual[PATH_MAX];
    struct stat s;
    static const char *competing[] = {GPT_DEVICE_OTHER_GRANT, "shiba_gpt_repair", "shiba_root_write",
        "shiba_prefix_write", "shiba_block_write", "shiba_filesystem_write", "shiba_image_restore"};
    if (!rollback_equals("/sys/class/block/sda/dev", "8:0\n") ||
        !rollback_equals("/sys/class/block/sda/size", "499490816\n") ||
        !realpath("/sys/class/block/sda", block) || strncmp(block, "/sys/devices/", 13) ||
        !realpath("/sys/class/block/sda/device", hctl) || !strrchr(hctl, '/') ||
        strcmp(strrchr(hctl, '/') + 1, "0:0:0:0")) return 0;
    for (unsigned i = 0; i < sizeof(competing) / sizeof(competing[0]); i++) {
        if (snprintf(path, sizeof(path), GPT_DEVICE_GRANT_DIR "%s", competing[i]) >= (int)sizeof(path)) return 0;
        errno = 0;
        if (!lstat(path, &s) || errno != ENOENT) return 0;
    }
    for (unsigned depth = 0; depth < 32; depth++) {
        if (snprintf(path, sizeof(path), "%s/of_node", block) >= (int)sizeof(path)) return 0;
        errno = 0;
        if (!lstat(path, &s)) {
            if (!S_ISLNK(s.st_mode) || !realpath(path, actual) ||
                strcmp(actual, "/sys/firmware/devicetree/base/shiba-ufs-handoff/ufs@13200000")) return 0;
            if (snprintf(path, sizeof(path), "%s/driver", block) >= (int)sizeof(path) ||
                !realpath(path, actual) || strcmp(actual, "/sys/bus/platform/drivers/exynos-ufshc")) return 0;
            return 1;
        }
        if (errno != ENOENT) return 0;
        char *slash = strrchr(block, '/');
        if (!slash || slash == block) return 0;
        *slash = 0;
    }
    return 0;
}

static int rollback_ram_directory(int fd)
{
    struct stat s;
    struct statfs fs;
    const unsigned long required = ST_NODEV | ST_NOSUID | ST_NOEXEC;
    return !fstat(fd, &s) && S_ISDIR(s.st_mode) && !s.st_uid && (s.st_mode & 07777) == 0700 &&
        !fstatfs(fd, &fs) && fs.f_type == TMPFS_MAGIC &&
        ((unsigned long)fs.f_flags & (required | ST_RDONLY)) == required;
}

static int rollback_ram_mount(void)
{
    char text[65536], *save = NULL, *line;
    unsigned matches = 0;
    if (rollback_text("/proc/self/mountinfo", text, sizeof(text), 0) <= 0) return 0;
    for (line = strtok_r(text, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
        char root[PATH_MAX], target[PATH_MAX], options[1024];
        if (sscanf(line, "%*u %*u %*s %4095s %4095s %1023s", root, target, options) != 3) return 0;
        if (strcmp(target, GPT_DEVICE_RAM)) continue;
        if (++matches != 1 || strcmp(root, "/") || !strstr(line, " - tmpfs ")) return 0;
        unsigned bits = 0;
        char *part, *option_save = NULL;
        for (part = strtok_r(options, ",", &option_save); part; part = strtok_r(NULL, ",", &option_save)) {
            if (!strcmp(part, "rw")) bits |= 1;
            else if (!strcmp(part, "nodev")) bits |= 2;
            else if (!strcmp(part, "nosuid")) bits |= 4;
            else if (!strcmp(part, "noexec")) bits |= 8;
        }
        if (bits != 15) return 0;
    }
    return matches == 1;
}

static int rollback_archives(int directory, unsigned char *raw)
{
    struct stat before, after, parent;
    struct statfs fs, parent_fs;
    int metadata = -1, fd = -1, ok = 0;
    size_t used = 0;
    unsigned char extra;
    if (!rollback_ram_directory(directory) || fstat(directory, &parent) || fstatfs(directory, &parent_fs)) goto out;
    metadata = openat(directory, "archives.bin", O_PATH | O_NOFOLLOW | O_CLOEXEC);
    if (metadata < 0 || fstat(metadata, &before) || !S_ISREG(before.st_mode) || before.st_uid ||
        (before.st_mode & 07777) != 0400 || before.st_nlink != 1 ||
        before.st_size != ROLLBACK_ASSET_BYTES || before.st_dev != parent.st_dev) goto out;
    fd = rollback_reopen(metadata, O_RDONLY, &before);
    if (fd < 0 || fstatfs(fd, &fs) || fs.f_type != TMPFS_MAGIC ||
        memcmp(&fs.f_fsid, &parent_fs.f_fsid, sizeof(fs.f_fsid))) goto out;
    while (used < ROLLBACK_ASSET_BYTES) {
        ssize_t n;
        if (rollback_abort_requested) goto out;
        n = read(fd, raw + used, ROLLBACK_ASSET_BYTES - used);
        if (n <= 0) goto out;
        used += (size_t)n;
    }
    if (read(fd, &extra, 1) || fstat(fd, &after) || !rollback_same(&before, &after) ||
        before.st_mtim.tv_sec != after.st_mtim.tv_sec || before.st_mtim.tv_nsec != after.st_mtim.tv_nsec ||
        before.st_ctim.tv_sec != after.st_ctim.tv_sec || before.st_ctim.tv_nsec != after.st_ctim.tv_nsec) goto out;
    ok = 1;
 out:
    if (fd >= 0 && close(fd)) ok = 0;
    if (metadata >= 0 && close(metadata)) ok = 0;
    return ok;
}

static int rollback_open_grant(int *metadata, int flags)
{
    struct stat s;
    struct statfs fs;
    *metadata = open(GPT_DEVICE_GRANT, O_PATH | O_NOFOLLOW | O_CLOEXEC);
    if (*metadata < 0 || fstat(*metadata, &s) || !S_ISREG(s.st_mode) || s.st_uid ||
        (s.st_mode & 07111) || (s.st_mode & 0600) != 0600 || (s.st_mode & 0022) ||
        fstatfs(*metadata, &fs) || fs.f_type != SYSFS_MAGIC) return -1;
    return rollback_reopen(*metadata, flags, &s);
}

static int rollback_grant_state(int fd, const char *expected)
{
    char text[16], extra;
    size_t length = strlen(expected);
    ssize_t n = pread(fd, text, sizeof(text), 0);
    return n == (ssize_t)length && !memcmp(text, expected, length) && pread(fd, &extra, 1, (off_t)length) == 0;
}

static int gpt_write_grant(int fd, const char *token)
{
    size_t length = strlen(token);
    errno = 0;
    ssize_t n = pwrite(fd, token, length, 0);
    return n == (ssize_t)length && !errno && rollback_grant_state(fd, token) ? 0 : -1;
}

static int rollback_grant(void *context, enum gpt_repair_role role, int enabled)
{
    struct rollback_context *c = context;
    enum gpt_repair_role write_role = gpt_rollback_marker_pilot(c->role) ? GPT_REPAIR_BACKUP : c->role;
    if (c->grant < 0 || c->active || role != write_role ||
        (role != GPT_REPAIR_PRIMARY && role != GPT_REPAIR_BACKUP) || (enabled != 0 && enabled != 1)) return -1;
    if (enabled && (rollback_stopped(c) || !rollback_grant_state(c->grant, "0\n"))) return -1;
    return gpt_write_grant(c->grant, !enabled ? "0\n" : role == GPT_REPAIR_PRIMARY ? "primary\n" : "backup\n");
}

static int forward_grant(void *context, int enabled)
{
    struct rollback_context *c = context;
    if (!GPT_DEVICE_HEADER_FIRST || c->grant < 0 || c->role != GPT_FORWARD_APPLY || c->active ||
        (enabled != 0 && enabled != 1)) return -1;
    if (!enabled) {
        c->forward_granted = 0;
        return gpt_write_grant(c->grant, "0\n");
    }
    if (c->forward_granted || !c->forward_proposal || c->io_calls != 4 ||
        c->write_calls || c->flush_calls || c->io_failed || rollback_stopped(c) ||
        !rollback_grant_state(c->grant, "0\n") || rollback_stopped(c) ||
        gpt_write_grant(c->grant, "1\n")) return -1;
    c->forward_granted = 1;
    return 0;
}

static int rollback_target_ready(void *context)
{
    struct rollback_context *c = context;
    struct stat s;
    uint64_t bytes = 0;
    int ro = 0, logical = 0, physical = 0;
    return !rollback_stopped(c) && c->fd >= 0 && !c->active &&
        !fstat(c->fd, &s) && S_ISBLK(s.st_mode) && !s.st_uid && s.st_rdev == makedev(8, 0) &&
        !ioctl(c->fd, BLKROGET, &ro) && ro == 1 &&
        !ioctl(c->fd, BLKSSZGET, &logical) && logical == 4096 &&
        !ioctl(c->fd, BLKPBSZGET, &physical) && physical == 4096 &&
        !ioctl(c->fd, BLKGETSIZE64, &bytes) && bytes == ROLLBACK_BYTES &&
        rollback_topology() && rollback_block_inventory() && rollback_mounts_idle() && !rollback_stopped(c);
}

static int rollback_completion(int rc, int error, const sg_io_hdr_t *h)
{
    return !rc && !error && !h->status && !h->masked_status && !h->msg_status &&
        !h->host_status && !h->driver_status && !h->info && !h->resid && !h->sb_len_wr;
}

static int rollback_marker_payload(const unsigned char *data, const unsigned char *original)
{
    const unsigned int offset = GPT_ROLLBACK_MARKER_OFFSET - GPT_BLOCK_BYTES;
    return original && original[offset] == 0 && data[offset] == 'n' &&
        !memcmp(data, original, offset) &&
        !memcmp(data + offset + 1, original + offset + 1, GPT_BLOCK_BYTES - offset - 1);
}

static int forward_data_allowed(const struct rollback_context *c, unsigned char opcode,
                                uint64_t lba, int direction, const void *buffer, unsigned bytes)
{
    unsigned call = c->io_calls;
    if (call >= 4 && call % 4 == 0) {
        unsigned step = (call - 4) / 4;
        return step < GPT_FORWARD_STEPS &&
            opcode == 0x8a && direction == SG_DXFER_TO_DEV && bytes == GPT_BLOCK_BYTES &&
            c->write_calls == step && c->flush_calls == step && lba == gpt_forward_blocks[step].lba &&
            c->forward_proposal && !memcmp(buffer, c->forward_proposal + gpt_forward_blocks[step].offset, bytes);
    }
    if ((call >= 4 && call % 4 == 1) || opcode != 0x88 || direction != SG_DXFER_FROM_DEV)
        return 0;
    return call % 2 ? lba == GPT_REPAIR_BACKUP_LBA && bytes == GPT_BACKUP_BYTES :
                      lba == 0 && bytes == GPT_PRIMARY_BYTES;
}

static int rollback_submit(void *context, const char *phase, const unsigned char *cdb,
                           unsigned n, int direction, void *buffer, unsigned bytes)
{
    struct rollback_context *c = context;
    const int verify = c->role == GPT_ROLLBACK_VERIFY;
    const int marker = gpt_rollback_marker_pilot(c->role);
    const int forward = c->role == GPT_FORWARD_APPLY;
    const enum gpt_repair_role write_role = marker ? GPT_REPAIR_BACKUP : c->role;
    const unsigned int max_io = forward ? GPT_FORWARD_MAX_IO : verify ? 4 : marker ? 10 : ROLLBACK_MAX_IO;
    const unsigned int max_writes = forward ? GPT_FORWARD_STEPS : marker ? 1 : 2;
    unsigned char expected[16] = {0}, sense[96] = {0};
    sg_io_hdr_t h = {0};
    uint64_t lba = 0;
    int rc, error;
    (void)phase;
    if (c->fd < 0 || forward != GPT_DEVICE_HEADER_FIRST ||
        (!forward && !verify && write_role != GPT_REPAIR_PRIMARY && write_role != GPT_REPAIR_BACKUP) ||
        c->active || c->io_failed || c->io_calls >= max_io ||
        !cdb || rollback_stopped(c)) return -1;
    if (forward && c->io_calls >= 4 && !c->forward_granted) return -1;
    if (verify && (n != 16 || cdb[0] != 0x88)) return -1;
    if (n == 10 && cdb[0] == 0x35) {
        expected[0] = 0x35;
        if (memcmp(cdb, expected, 10) || direction != SG_DXFER_NONE || bytes || buffer ||
            (forward && (c->io_calls < 4 || c->io_calls % 4 != 1)) ||
            c->flush_calls >= max_writes || c->write_calls != c->flush_calls + 1) return -1;
    } else {
        if (n != 16 || (cdb[0] != 0x88 && cdb[0] != 0x8a) || !buffer || !bytes ||
            bytes > GPT_PRIMARY_BYTES || bytes % GPT_BLOCK_BYTES) return -1;
        for (unsigned i = 0; i < 8; i++) lba = (lba << 8) | cdb[2 + i];
        expected[0] = cdb[0];
        for (unsigned i = 0; i < 8; i++) expected[9 - i] = (unsigned char)(lba >> (8 * i));
        for (unsigned i = 0; i < 4; i++) expected[13 - i] = (unsigned char)((bytes / GPT_BLOCK_BYTES) >> (8 * i));
        if (memcmp(cdb, expected, 16)) return -1;
        if (forward) {
            if (!forward_data_allowed(c, cdb[0], lba, direction, buffer, bytes)) return -1;
        } else {
            uint64_t table = write_role == GPT_REPAIR_PRIMARY ? 3 : GPT_REPAIR_BACKUP_LBA + 1;
            uint64_t header = write_role == GPT_REPAIR_PRIMARY ? 1 : GPT_REPAIR_TOTAL_BLOCKS - 1;
            if (cdb[0] == 0x8a) {
                if (direction != SG_DXFER_TO_DEV || bytes != GPT_BLOCK_BYTES || c->write_calls >= max_writes ||
                    c->flush_calls != c->write_calls || lba != (c->write_calls ? header : table)) return -1;
                if (marker && !rollback_marker_payload(buffer, c->marker_original_table)) return -1;
            } else if (direction != SG_DXFER_FROM_DEV ||
                !((lba == 0 && bytes == GPT_PRIMARY_BYTES) ||
                  (lba == GPT_REPAIR_BACKUP_LBA && bytes == GPT_BACKUP_BYTES) ||
                  (!verify && (lba == table || (!marker && lba == header)) && bytes == GPT_BLOCK_BYTES))) return -1;
        }
    }
    h.interface_id = 'S'; h.cmdp = (unsigned char *)cdb; h.cmd_len = (unsigned char)n;
    h.dxfer_direction = direction; h.dxferp = buffer; h.dxfer_len = bytes;
    h.sbp = sense; h.mx_sb_len = sizeof(sense); h.timeout = 10000;
    /* Payload and frame validation may have crossed the stop deadline. */
    if (rollback_stopped(c)) return -1;
    if (cdb[0] == 0x8a) c->write_calls++;
    else if (cdb[0] == 0x35) c->flush_calls++;
    c->io_calls++;
    c->active = 1;
    errno = 0;
    /* Synchronous block-device SG_IO only. No alarm, retry, child, queue or
     * descriptor replacement treats a timeout/signal as request retirement. */
    rc = ioctl(c->fd, SG_IO, &h);
    error = errno;
    c->active = 0;
    c->last_errno = error;
    c->last_status = h.status;
    if (!rollback_completion(rc, error, &h)) { c->io_failed = 1; return -1; }
    return 0;
}

static int forward_report(const struct rollback_context *c, const struct gpt_result *r)
{
    int printed = printf("{\"kind\":\"" GPT_FORWARD_REPORT_KIND "\",\"gate\":\"%s\",\"role\":\"%s\","
        "\"" GPT_FORWARD_VERIFIED_FIELD "\":%s,\"completed_steps\":%u,\"read_calls\":%u,\"write_calls\":%u,"
        "\"flush_calls\":%u,\"sg_io_calls\":%u,\"last_errno\":%d,\"last_status\":%d,"
        "\"grant_attempted\":%d,\"grant_closed\":%d,\"interrupted\":%d,\"close_errors\":%d,"
        "\"io_retired\":%s,\"needs_recovery\":%s,\"quarantine_required\":true,\"accepted\":%s}\n",
        r->gate, c->role == GPT_FORWARD_APPLY ? GPT_FORWARD_COMMAND : "none",
        r->accepted && r->final_matches ? "true" : "false", r->completed_steps,
        r->read_calls, r->write_calls, r->flush_calls, c->io_calls, c->last_errno, c->last_status,
        r->grant_attempted, r->grant_closed, r->interrupted, c->close_errors,
        c->active || c->close_errors ? "false" : "true", r->needs_recovery ? "true" : "false",
        r->accepted ? "true" : "false");
    int flushed = fflush(stdout);
    return r->accepted && printed >= 0 && !flushed ? 0 : 1;
}

int main(int argc, char **argv)
{
    struct rollback_context c = {.fd = -1, .grant = -1};
    struct gpt_rollback_result result = {.io = {.gate = "arguments", .needs_recovery = 1}, .quarantine_required = 1};
    struct gpt_repair_archive original = {0}, proposed = {0};
    struct gpt_repair_transport transport = {.io = {.submit = rollback_submit, .can_begin = rollback_target_ready,
        .stop_requested = rollback_stopped, .context = &c}, .set_repair_grant = rollback_grant};
    struct __user_cap_header_struct cap_header = {.version = _LINUX_CAPABILITY_VERSION_3};
    struct __user_cap_data_struct caps[2] = {{0}};
    struct sigaction action = {.sa_handler = rollback_abort};
    struct utsname identity;
    struct stat metadata;
    unsigned char *archives = NULL;
    char cmdline[16384];
    int directory = -1, lease = -1, device_metadata = -1, grant_metadata = -1;
    const char *trial = getenv("SHIBA_DEBUG_TRIAL");
    umask(077);
    if (close(3) && errno != EBADF) c.close_errors++;
    if (argc != 2 || !argv || !argv[1]) goto out;
    if (GPT_DEVICE_HEADER_FIRST) {
        if (strcmp(argv[1], GPT_FORWARD_COMMAND)) goto out;
        c.role = GPT_FORWARD_APPLY;
        transport.io.set_grant = forward_grant;
    } else if (!strcmp(argv[1], "primary")) c.role = GPT_REPAIR_PRIMARY;
    else if (!strcmp(argv[1], "backup")) c.role = GPT_REPAIR_BACKUP;
    else if (!strcmp(argv[1], "verify")) c.role = GPT_ROLLBACK_VERIFY;
    else if (gpt_rollback_marker_pilot(GPT_ROLLBACK_MARK_BACKUP) && !strcmp(argv[1], "mark-backup"))
        c.role = GPT_ROLLBACK_MARK_BACKUP;
    else goto out;
    const int verify = c.role == GPT_ROLLBACK_VERIFY;
    if (verify) transport.set_repair_grant = NULL;
    result.role = c.role;
    result.io.gate = "bindings";
    if (!rollback_sha(GPT_ROLLBACK_ORIGINAL_PRIMARY_SHA256, original.primary_sha256) ||
        !rollback_sha(GPT_ROLLBACK_ORIGINAL_BACKUP_SHA256, original.backup_sha256) ||
        !rollback_sha(GPT_ROLLBACK_PROPOSED_PRIMARY_SHA256, proposed.primary_sha256) ||
        !rollback_sha(GPT_ROLLBACK_PROPOSED_BACKUP_SHA256, proposed.backup_sha256)) goto out;
    result.io.gate = "cohort";
    if (c.close_errors || getuid() || geteuid() || !trial || strcmp(trial, GPT_DEVICE_TRIAL) ||
        uname(&identity) || strcmp(identity.release, GPT_DEVICE_RELEASE) || !rollback_in_time() ||
        rollback_text("/proc/cmdline", cmdline, sizeof(cmdline), 0) <= 0 || !rollback_cmdline(cmdline)) goto out;
    result.io.gate = "capability";
    if (syscall(SYS_capget, &cap_header, caps) ||
        !(caps[CAP_SYS_ADMIN / 32].effective & (1U << (CAP_SYS_ADMIN % 32))) ||
        !(caps[CAP_SYS_RAWIO / 32].effective & (1U << (CAP_SYS_RAWIO % 32)))) goto out;
    result.io.gate = "signals";
    if (sigemptyset(&action.sa_mask) || sigaction(SIGTERM, &action, NULL) ||
        sigaction(SIGINT, &action, NULL) || sigaction(SIGHUP, &action, NULL)) goto out;
    action.sa_handler = SIG_IGN;
    if (sigaction(SIGPIPE, &action, NULL)) goto out;
    result.io.gate = "private RAM directory";
    directory = open(GPT_DEVICE_RAM, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (directory < 0 || !rollback_ram_directory(directory) || !rollback_ram_mount()) goto out;
    result.io.gate = "once";
    lease = openat(directory, "worker-once", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0400);
    if (lease < 0 || fsync(lease) || fsync(directory)) goto out;
    if (close(lease)) { lease = -1; c.close_errors++; goto out; }
    lease = -1;
    result.io.gate = "archives";
    archives = malloc(ROLLBACK_ASSET_BYTES);
    if (!archives || !rollback_archives(directory, archives)) goto out;
    original.primary = archives; original.primary_bytes = GPT_PRIMARY_BYTES;
    original.backup = archives + GPT_PRIMARY_BYTES; original.backup_bytes = GPT_BACKUP_BYTES;
    proposed.primary = archives + GPT_ROLLBACK_PAIR_BYTES; proposed.primary_bytes = GPT_PRIMARY_BYTES;
    proposed.backup = archives + GPT_ROLLBACK_PAIR_BYTES + GPT_PRIMARY_BYTES; proposed.backup_bytes = GPT_BACKUP_BYTES;
    if (!gpt_digest_matches(original.primary, GPT_PRIMARY_BYTES, original.primary_sha256) ||
        !gpt_digest_matches(original.backup, GPT_BACKUP_BYTES, original.backup_sha256) ||
        !gpt_digest_matches(proposed.primary, GPT_PRIMARY_BYTES, proposed.primary_sha256) ||
        !gpt_digest_matches(proposed.backup, GPT_BACKUP_BYTES, proposed.backup_sha256)) goto out;
    if (gpt_rollback_marker_pilot(c.role)) c.marker_original_table = original.backup + GPT_BLOCK_BYTES;
    if (GPT_DEVICE_HEADER_FIRST) c.forward_proposal = proposed.primary;
    result.io.gate = "idle target topology";
    if (rollback_stopped(&c) || !rollback_topology() || !rollback_block_inventory() || !rollback_mounts_idle()) goto out;
    result.io.gate = GPT_DEVICE_HEADER_FIRST ? "forward grant object" : "rollback grant object";
    c.grant = rollback_open_grant(&grant_metadata, verify ? O_RDONLY : O_RDWR);
    if (c.grant < 0 || !rollback_grant_state(c.grant, "0\n")) goto out;
    result.io.gate = "exclusive LUN";
    device_metadata = open("/dev/sda", O_PATH | O_NOFOLLOW | O_CLOEXEC);
    if (device_metadata < 0 || fstat(device_metadata, &metadata) || !S_ISBLK(metadata.st_mode) ||
        metadata.st_uid || metadata.st_rdev != makedev(8, 0)) goto out;
    c.fd = rollback_reopen(device_metadata, O_RDONLY | O_EXCL, &metadata);
    if (c.fd < 0 || !rollback_target_ready(&c)) goto out;
    if (GPT_DEVICE_HEADER_FIRST)
        gpt_forward_transaction(&transport.io, &original, &proposed, &result.io);
    else
        gpt_rollback_transaction(&transport, c.role, &original, &proposed, &result);
    if (verify && result.io.accepted && !rollback_grant_state(c.grant, "0\n")) {
        result.io.accepted = result.pair_restored = 0;
        result.io.needs_recovery = 1;
        result.io.gate = "rollback grant changed";
    }
 out:
    /* The core closes even an uncertain arm before these held descriptors retire.
     * A close error is not retried and can never produce accepted output. */
    result.quarantine_required = 1;
    const int fds[] = {c.grant, c.fd, device_metadata, grant_metadata, lease, directory};
    for (unsigned i = 0; i < sizeof(fds) / sizeof(fds[0]); i++)
        if (fds[i] >= 0 && close(fds[i])) c.close_errors++;
    if ((c.role == GPT_ROLLBACK_VERIFY || gpt_rollback_marker_pilot(c.role)) &&
        result.archives_valid && rollback_stopped(&c)) {
        result.io.accepted = result.pair_restored = 0;
        result.io.interrupted = result.io.needs_recovery = 1;
        result.io.gate = c.role == GPT_ROLLBACK_VERIFY ? "verification interrupted" : "backup marker interrupted";
    }
    if (GPT_DEVICE_HEADER_FIRST && result.io.accepted && rollback_stopped(&c)) {
        result.io.accepted = 0;
        result.io.interrupted = result.io.needs_recovery = 1;
        result.io.gate = "forward transaction interrupted";
    }
    if (c.close_errors || c.active) {
        result.io.accepted = result.pair_restored = 0;
        result.io.needs_recovery = 1;
        result.io.gate = "descriptor retirement";
    }
    if (archives) { explicit_bzero(archives, ROLLBACK_ASSET_BYTES); free(archives); }
    if (GPT_DEVICE_HEADER_FIRST) return forward_report(&c, &result.io);
    const char *role = "none";
    switch (c.role) {
    case GPT_REPAIR_PRIMARY: role = "primary"; break;
    case GPT_REPAIR_BACKUP: role = "backup"; break;
    default:
        if (c.role == GPT_ROLLBACK_VERIFY) role = "verify";
        else if (gpt_rollback_marker_pilot(c.role)) role = "mark-backup";
        break;
    }
    int printed = printf("{\"kind\":\"shiba-ufs-gpt-rollback-v1\",\"gate\":\"%s\",\"role\":\"%s\","
        "\"archives_valid\":%d,\"stable_pair\":%d,\"pair_restored\":%d,\"read_calls\":%u,\"write_calls\":%u,"
        "\"flush_calls\":%u,\"sg_io_calls\":%u,\"last_errno\":%d,\"last_status\":%d,\"grant_attempted\":%d,\"grant_closed\":%d,"
        "\"interrupted\":%d,\"close_errors\":%d,\"io_retired\":%s,\"quarantine_required\":true,\"accepted\":%s}\n",
        result.io.gate, role, result.archives_valid, result.stable_pair, result.pair_restored,
        result.io.read_calls, result.io.write_calls, result.io.flush_calls, c.io_calls, c.last_errno, c.last_status,
        result.io.grant_attempted, result.io.grant_closed, result.io.interrupted, c.close_errors,
        c.active ? "false" : "true", result.io.accepted ? "true" : "false");
    int flushed = fflush(stdout);
    return result.io.accepted && printed >= 0 && !flushed ? 0 : 1;
}
