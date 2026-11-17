/* One fixed arm/readback/clear transaction. Never requests a reboot. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/magic.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/utsname.h>
#include <unistd.h>

#define DRIVER "/sys/bus/platform/drivers/shiba-bootloader-selector-test"
#define NODE "/sys/firmware/devicetree/base/system-controller@15460000/reboot-mode"
#define RELEASE "7.3.0-rc7-shiba-bootloader-control1"
#define TRIAL "mainline-selector-control-v1"

struct status {
    int error;
    unsigned arm, admitted, clear, sealed, valid, value;
    int last_error;
};
struct value { int error; unsigned value; };
struct phase {
    bool attempted;
    ssize_t returned;
    int error;
    struct status status;
    struct value value;
};

static int io_error(void) { return errno > 0 ? errno : EIO; }

static bool literal(const char **text, const char *expected)
{
    size_t n = strlen(expected);
    if (strncmp(*text, expected, n)) return false;
    *text += n;
    return true;
}

static bool number(const char **text, unsigned maximum, unsigned *value)
{
    const char *start = *text;
    unsigned n = 0;
    while (**text >= '0' && **text <= '9') {
        unsigned digit = (unsigned)(**text - '0');
        if (n > maximum / 10 || (n == maximum / 10 && digit > maximum % 10)) return false;
        n = n * 10 + digit;
        (*text)++;
    }
    if (*text == start || (*text - start > 1 && *start == '0')) return false;
    *value = n;
    return true;
}

static bool hexword(const char **text, unsigned *value)
{
    unsigned n = 0;
    if (!literal(text, "0x")) return false;
    for (unsigned i = 0; i < 8; i++) {
        char c = **text;
        unsigned digit;
        if (c >= '0' && c <= '9') digit = (unsigned)(c - '0');
        else if (c >= 'a' && c <= 'f') digit = (unsigned)(c - 'a') + 10;
        else return false;
        n = n * 16 + digit;
        (*text)++;
    }
    *value = n;
    return true;
}

static int read_text(int fd, char *text, size_t size)
{
    errno = 0;
    ssize_t n = pread(fd, text, size - 1, 0);
    if (n < 0) return io_error();
    if (n == 0 || (size_t)n >= size - 1 || memchr(text, 0, (size_t)n)) return EPROTO;
    text[n] = 0;
    return 0;
}

static struct status read_status(int fd)
{
    char text[256];
    const char *p = text;
    unsigned error;
    struct status s = {0};
    s.error = read_text(fd, text, sizeof(text));
    if (s.error) return s;
    if (!literal(&p, "arm_attempted=") || !number(&p, 1, &s.arm) ||
        !literal(&p, " arm_write_admitted=") || !number(&p, 1, &s.admitted) ||
        !literal(&p, " clear_attempted=") || !number(&p, 1, &s.clear) ||
        !literal(&p, " sealed=") || !number(&p, 1, &s.sealed) ||
        !literal(&p, " last_read_valid=") || !number(&p, 1, &s.valid) ||
        !literal(&p, " last_value=") || !hexword(&p, &s.value) ||
        !literal(&p, " last_error=")) { s.error = EPROTO; return s; }
    bool negative = *p == '-';
    if (negative) p++;
    if (!number(&p, 4095, &error) || (negative ? error == 0 : error != 0) ||
        !literal(&p, "\n") || *p) { s.error = EPROTO; return s; }
    s.last_error = negative ? -(int)error : 0;
    return s;
}

static struct value read_value(int fd)
{
    char text[32];
    const char *p = text;
    struct value v = {0};
    v.error = read_text(fd, text, sizeof(text));
    if (!v.error && (!hexword(&p, &v.value) || !literal(&p, "\n") || *p)) v.error = EPROTO;
    return v;
}

static bool sysfs_fd(int fd, bool directory, mode_t mode)
{
    struct stat s;
    struct statfs fs;
    return fstat(fd, &s) == 0 && fstatfs(fd, &fs) == 0 && fs.f_type == SYSFS_MAGIC &&
        s.st_uid == 0 && (directory ? S_ISDIR(s.st_mode) : S_ISREG(s.st_mode)) &&
        (directory || (s.st_mode & 07777) == mode);
}

static int fixed_device(void)
{
    char link[PATH_MAX], node[PATH_MAX], selected[PATH_MAX] = {0};
    int root = open(DRIVER, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    DIR *directory;
    struct dirent *entry;
    unsigned count = 0, scanned = 0;
    bool ok = false;
    if (root < 0) return -1;
    if (!sysfs_fd(root, true, 0)) { close(root); return -1; }
    directory = fdopendir(root);
    if (!directory) { close(root); return -1; }
    for (;;) {
        struct stat s;
        errno = 0;
        entry = readdir(directory);
        if (!entry) { ok = errno == 0 && count == 1; break; }
        if (++scanned > 32) break;
        if (!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..") ||
            !strcmp(entry->d_name, "uevent") || !strcmp(entry->d_name, "module")) continue;
        if (strlen(entry->d_name) > 255 || strchr(entry->d_name, '/') ||
            fstatat(root, entry->d_name, &s, AT_SYMLINK_NOFOLLOW) || !S_ISLNK(s.st_mode) || s.st_uid) break;
        int n = snprintf(link, sizeof(link), "%s/%s/of_node", DRIVER, entry->d_name);
        if (n < 0 || n >= (int)sizeof(link) || !realpath(link, node) || strcmp(node, NODE)) break;
        n = snprintf(link, sizeof(link), "%s/%s", DRIVER, entry->d_name);
        if (n < 0 || n >= (int)sizeof(link) || !realpath(link, selected) ||
            strncmp(selected, "/sys/devices/", 13) || ++count != 1) break;
    }
    if (closedir(directory)) ok = false;
    if (!ok) return -1;
    int fd = open(selected, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (fd >= 0 && !sysfs_fd(fd, true, 0)) { close(fd); fd = -1; }
    if (fd >= 0) {
        /* Resolve identity relative to the held device, not a second discovery. */
        int n = snprintf(link, sizeof(link), "/proc/self/fd/%d/driver", fd);
        ok = n > 0 && n < (int)sizeof(link) && realpath(link, node) && !strcmp(node, DRIVER);
        n = snprintf(link, sizeof(link), "/proc/self/fd/%d/of_node", fd);
        ok = ok && n > 0 && n < (int)sizeof(link) && realpath(link, node) && !strcmp(node, NODE);
        if (!ok) { close(fd); fd = -1; }
    }
    return fd;
}

static bool pristine(struct status s)
{
    return !s.error && !s.arm && !s.admitted && !s.clear && !s.sealed && !s.last_error;
}

static void command(int control, int status, int value, bool clear, struct phase *p)
{
    const char *text = clear ? "clear\n" : "arm\n";
    p->attempted = true;
    errno = 0;
    p->returned = pwrite(control, text, strlen(text), 0);
    p->error = p->returned < 0 ? io_error() : 0;
    /* A fresh value read changes the cached last_error: preserve status first. */
    p->status = read_status(status);
    p->value = read_value(value);
}

static bool phase_ok(struct phase p, bool clear)
{
    unsigned expected = clear ? 0 : 0xfc;
    return p.attempted && p.returned == (clear ? 6 : 4) && !p.error &&
        !p.status.error && p.status.arm == 1 && p.status.admitted == 1 &&
        p.status.clear == (unsigned)clear && !p.status.sealed && p.status.valid == 1 &&
        p.status.value == expected && !p.status.last_error &&
        !p.value.error && p.value.value == expected;
}

static int status_json(char *out, size_t size, struct status s)
{
    return snprintf(out, size, "{\"error\":%d,\"arm_attempted\":%u,\"arm_write_admitted\":%u,"
        "\"clear_attempted\":%u,\"sealed\":%u,\"last_read_valid\":%u,\"last_value\":%u,\"last_error\":%d}",
        s.error, s.arm, s.admitted, s.clear, s.sealed, s.valid, s.value, s.last_error);
}

static int phase_json(char *out, size_t size, struct phase p)
{
    char status[256];
    int n = status_json(status, sizeof(status), p.status);
    if (n < 0 || n >= (int)sizeof(status)) return -1;
    return snprintf(out, size, "{\"attempted\":%s,\"write_return\":%lld,\"write_errno\":%d,"
        "\"status\":%s,\"fresh_value\":{\"error\":%d,\"value\":%u}}",
        p.attempted ? "true" : "false", (long long)p.returned, p.error, status, p.value.error, p.value.value);
}

int main(int argc, char **argv)
{
    const char *gate = "arguments", *trial;
    struct utsname identity;
    int device = -1, group = -1, control = -1, status = -1, value = -1;
    int close_errors = 0, mask_error = 0;
    struct status initial = { .error = ENODATA }, confirmed = { .error = ENODATA };
    struct value initial_value = { .error = ENODATA };
    struct phase arm = { .returned = -1, .status.error = ENODATA, .value.error = ENODATA };
    struct phase clear = { .returned = -1, .status.error = ENODATA, .value.error = ENODATA };
    sigset_t blocked, original;
    bool masked = false, accepted = false;
    (void)argv;
    if (argc != 1) goto done;
    gate = "cohort";
    trial = getenv("SHIBA_DEBUG_TRIAL");
    if (getuid() || geteuid() || !trial || strcmp(trial, TRIAL) ||
        uname(&identity) || strcmp(identity.release, RELEASE)) goto done;
    gate = "sysfs";
    device = fixed_device();
    if (device < 0) goto done;
    group = openat(device, "selector_test", O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (group < 0 || !sysfs_fd(group, true, 0)) goto done;
    control = openat(group, "control", O_WRONLY | O_NOFOLLOW | O_CLOEXEC);
    status = openat(group, "status", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    value = openat(group, "value", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (control < 0 || status < 0 || value < 0 || !sysfs_fd(control, false, 0200) ||
        !sysfs_fd(status, false, 0400) || !sysfs_fd(value, false, 0400)) goto done;
    gate = "initial";
    initial = read_status(status);
    if (!pristine(initial)) goto done;
    initial_value = read_value(value);
    confirmed = read_status(status);
    if (initial_value.error || initial_value.value || !pristine(confirmed) ||
        confirmed.valid != 1 || confirmed.value) goto done;
    gate = "signal-mask";
    if (sigemptyset(&blocked) || sigaddset(&blocked, SIGHUP) || sigaddset(&blocked, SIGINT) ||
        sigaddset(&blocked, SIGTERM) || sigaddset(&blocked, SIGPIPE)) goto done;
    errno = 0;
    if (sigprocmask(SIG_BLOCK, &blocked, &original)) { mask_error = io_error(); goto done; }
    masked = true;
    gate = "arm-clear";
    command(control, status, value, false, &arm);
    /* Explicit bounded cleanup after every arm syscall, including uncertain returns. */
    command(control, status, value, true, &clear);
    accepted = phase_ok(arm, false) && phase_ok(clear, true);
done:
    for (unsigned i = 0; i < 5; i++) {
        const int fds[] = { value, status, control, group, device };
        if (fds[i] >= 0 && close(fds[i])) close_errors++;
    }
    if (masked) {
        errno = 0;
        if (sigprocmask(SIG_SETMASK, &original, NULL)) mask_error = io_error();
    }
    accepted = accepted && !close_errors && !mask_error;
    char a[512], c[512], s[256], f[256], output[2048];
    int an = phase_json(a, sizeof(a), arm), cn = phase_json(c, sizeof(c), clear);
    int sn = status_json(s, sizeof(s), initial), fn = status_json(f, sizeof(f), confirmed);
    if (an < 0 || an >= (int)sizeof(a) || cn < 0 || cn >= (int)sizeof(c) ||
        sn < 0 || sn >= (int)sizeof(s) || fn < 0 || fn >= (int)sizeof(f)) return 1;
    int n = snprintf(output, sizeof(output), "{\"kind\":\"shiba-selector-control-v1\",\"accepted\":%s,"
        "\"gate\":\"%s\",\"initial_status\":%s,\"initial_value\":{\"error\":%d,\"value\":%u},"
        "\"confirmed_status\":%s,\"arm\":%s,\"clear\":%s,\"cleanup_verified\":%s,"
        "\"close_errors\":%d,\"signal_error\":%d}\n", accepted ? "true" : "false", gate, s,
        initial_value.error, initial_value.value, f, a, c, phase_ok(clear, true) ? "true" : "false",
        close_errors, mask_error);
    if (n < 0 || n >= (int)sizeof(output) || write(STDOUT_FILENO, output, (size_t)n) != n) return 1;
    return accepted ? 0 : 1;
}
