/* Actual helper entry with modeled sysfs/syscall boundaries; no devices opened. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/magic.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/utsname.h>
#include <unistd.h>

static unsigned checks, cases;
#define CHECK(c) do { checks++; if (!(c)) { fprintf(stderr, "line %d: %s\n", __LINE__, #c); exit(1); } } while (0)
static const char *driver = "/sys/bus/platform/drivers/shiba-bootloader-selector-test";
static const char *device = "/sys/devices/platform/15460000.system-controller/15460000.system-controller:reboot-mode";
static unsigned arm_calls, clear_calls, read_calls, open_calls, close_calls, scan, mask_calls;
static unsigned arm_state, admitted, clear_state, sealed, valid, cached, reg_value;
static int last_error;
static bool live[8], masked;
static char output[4096], events[128];
static unsigned event_count;
static uid_t real_uid, effective_uid;
static const char *trial, *release;
static int uname_result, mask_fail, open_fail, read_fail, write_fail, write_short, close_fail;
static bool failed_write_effect;
static int write_extra, write_errno, output_failure, stat_result, fs_result, rename_node;
static unsigned fault_status_call, fault_value_call;
static unsigned status_calls, value_calls;
static const char *bad_status, *bad_value;
static int filesystem_bad, node_bad, driver_bad, duplicates, root_owner, attr_mode, scan_error;

static void event(char c) { CHECK(event_count + 1 < sizeof(events)); events[event_count++] = c; }
static uid_t m_getuid(void) { return real_uid; }
static uid_t m_geteuid(void) { return effective_uid; }
static char *m_getenv(const char *key) { CHECK(!strcmp(key, "SHIBA_DEBUG_TRIAL")); return (char *)trial; }
static int m_uname(struct utsname *u) { memset(u, 0, sizeof(*u)); snprintf(u->release, sizeof(u->release), "%s", release); return uname_result; }
static int opened(int fd) { open_calls++; if (open_fail == (int)open_calls) { errno = EACCES; return -1; } CHECK(!live[fd - 100]); live[fd - 100] = true; return fd; }
static int m_open(const char *path, int flags, ...)
{
    CHECK((flags & (O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)) == (O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC));
    if (!strcmp(path, driver)) return opened(100);
    CHECK(!strcmp(path, device));
    return opened(101);
}
static int m_openat(int fd, const char *path, int flags, ...)
{
    CHECK(flags & O_NOFOLLOW); CHECK(flags & O_CLOEXEC);
    if (fd == 101) { CHECK(!strcmp(path, "selector_test") && (flags & O_DIRECTORY)); return opened(102); }
    CHECK(fd == 102);
    if (!strcmp(path, "control")) { CHECK((flags & O_ACCMODE) == O_WRONLY); return opened(103); }
    CHECK((flags & O_ACCMODE) == O_RDONLY);
    if (!strcmp(path, "status")) return opened(104);
    CHECK(!strcmp(path, "value")); return opened(105);
}
static int m_fstat(int fd, struct stat *s)
{
    CHECK(fd >= 100 && fd <= 105 && live[fd - 100]);
    memset(s, 0, sizeof(*s)); s->st_uid = (uid_t)root_owner;
    s->st_mode = fd <= 102 ? S_IFDIR | 0755 : S_IFREG | (fd == 103 ? 0200 : 0400);
    if (attr_mode && fd == 103) s->st_mode = S_IFREG | 0600;
    return stat_result;
}
static int m_fstatfs(int fd, struct statfs *s)
{
    CHECK(fd >= 100 && fd <= 105 && live[fd - 100]);
    memset(s, 0, sizeof(*s)); s->f_type = filesystem_bad ? TMPFS_MAGIC : SYSFS_MAGIC; return fs_result;
}
static int m_fstatat(int fd, const char *path, struct stat *s, int flags)
{
    CHECK(fd == 100 && flags == AT_SYMLINK_NOFOLLOW && !strncmp(path, "bound", 5));
    memset(s, 0, sizeof(*s)); s->st_mode = S_IFLNK | 0777; return 0;
}
static DIR *m_fdopendir(int fd) { CHECK(fd == 100 && live[0]); return (DIR *)(void *)&scan; }
static struct dirent *m_readdir(DIR *dir)
{
    static struct dirent item;
    CHECK(dir == (DIR *)(void *)&scan);
    if (scan++ < (unsigned)(1 + duplicates)) {
        memset(&item, 0, sizeof(item)); snprintf(item.d_name, sizeof(item.d_name), "bound%u", scan); return &item;
    }
    errno = scan_error ? EIO : 0; return NULL;
}
static int m_close(int fd)
{
    CHECK(fd >= 100 && fd <= 105 && live[fd - 100]);
    live[fd - 100] = false; close_calls++;
    if (close_fail == fd) { errno = EIO; return -1; }
    return 0;
}
static int m_closedir(DIR *dir) { CHECK(dir == (DIR *)(void *)&scan); return m_close(100); }
static char *m_realpath(const char *path, char *resolved)
{
    CHECK(!strncmp(path, driver, strlen(driver)) || !strncmp(path, device, strlen(device)) || !strncmp(path, "/proc/self/fd/101/", 18));
    if (strlen(path) >= 7 && !strcmp(path + strlen(path) - 7, "/driver")) { strcpy(resolved, driver_bad ? "/sys/bus/platform/drivers/foreign" : driver); return resolved; }
    strcpy(resolved, strstr(path, "/of_node") ?
        ((node_bad || (rename_node && !strncmp(path, "/proc/", 6))) ? "/sys/firmware/devicetree/base/foreign" : "/sys/firmware/devicetree/base/system-controller@15460000/reboot-mode") : device);
    return resolved;
}
static ssize_t m_pread(int fd, void *buffer, size_t count, off_t offset)
{
    char text[512];
    const char *selected = text;
    CHECK(offset == 0 && (fd == 104 || fd == 105) && live[fd - 100]);
    read_calls++;
    if (fd == 104) { status_calls++; event('S'); } else { value_calls++; event('V'); }
    if (read_fail == (int)read_calls) { errno = EIO; return -1; }
    if (fd == 104) {
        snprintf(text, sizeof(text), "arm_attempted=%u arm_write_admitted=%u clear_attempted=%u sealed=%u last_read_valid=%u last_value=0x%08x last_error=%d\n",
                 arm_state, admitted, clear_state, sealed, valid, cached, last_error);
        if (fault_status_call == status_calls) selected = bad_status;
    } else {
        /* Like the real ABI, successful fresh reads erase cached last_error. */
        cached = reg_value; valid = 1; last_error = 0;
        snprintf(text, sizeof(text), "0x%08x\n", reg_value);
        if (fault_value_call == value_calls) selected = bad_value;
    }
    size_t n = strlen(selected); if (n > count) n = count;
    memcpy(buffer, selected, n); return (ssize_t)n;
}
static ssize_t m_pwrite(int fd, const void *buffer, size_t count, off_t offset)
{
    CHECK(fd == 103 && offset == 0 && live[3] && live[4] && live[5] && masked);
    bool clear = count == 6 && !memcmp(buffer, "clear\n", 6);
    CHECK(clear || (count == 4 && !memcmp(buffer, "arm\n", 4)));
    if (clear) { CHECK(arm_calls == 1 && clear_calls == 0); clear_calls++; event('C'); }
    else { CHECK(!arm_calls && !clear_calls); arm_calls++; event('A'); }
    unsigned ordinal = clear ? 2 : 1;
    if (write_fail != (int)ordinal || failed_write_effect) {
        if (clear) {
            if (!admitted) { last_error = -EPERM; errno = EPERM; return -1; }
            clear_state = 1;
            if (reg_value != 0 && reg_value != 0xfc) { last_error = -EBUSY; errno = EBUSY; return -1; }
            reg_value = 0;
        } else { arm_state = 1; admitted = 1; reg_value = 0xfc; }
        cached = reg_value; valid = 1; last_error = 0;
    }
    if (write_fail == (int)ordinal) { last_error = -EIO; errno = write_errno; return -1; }
    if (write_extra == (int)ordinal) return (ssize_t)count + 1;
    return write_short == (int)ordinal ? (ssize_t)count - 1 : (ssize_t)count;
}
static int m_sigprocmask(int how, const sigset_t *set, sigset_t *old)
{
    mask_calls++;
    if (mask_fail == (int)mask_calls) { errno = EPERM; return -1; }
    if (how == SIG_BLOCK) {
        CHECK(!masked && old);
        CHECK(sigismember(set, SIGHUP) == 1 && sigismember(set, SIGINT) == 1 && sigismember(set, SIGTERM) == 1 && sigismember(set, SIGPIPE) == 1);
        sigemptyset(old); masked = true;
    } else { CHECK(how == SIG_SETMASK && masked && !old); masked = false; }
    return 0;
}
static ssize_t m_write(int fd, const void *buffer, size_t count)
{
    CHECK(fd == STDOUT_FILENO && count < sizeof(output));
    for (unsigned i = 0; i < 8; i++) CHECK(!live[i]);
    memcpy(output, buffer, count); output[count] = 0;
    if (output_failure) { errno = EPIPE; return -1; }
    return (ssize_t)count;
}

#define main helper_main
#define getuid m_getuid
#define geteuid m_geteuid
#define getenv m_getenv
#define uname m_uname
#define open m_open
#define openat m_openat
#define fstat m_fstat
#define fstatfs m_fstatfs
#define fstatat m_fstatat
#define fdopendir m_fdopendir
#define readdir m_readdir
#define closedir m_closedir
#define realpath m_realpath
#define close m_close
#define pread m_pread
#define pwrite m_pwrite
#define sigprocmask m_sigprocmask
#define write m_write
#include "../tools/shiba-selector-control.c"
#undef main
#undef getuid
#undef geteuid
#undef getenv
#undef uname
#undef open
#undef openat
#undef fstat
#undef fstatfs
#undef fstatat
#undef fdopendir
#undef readdir
#undef closedir
#undef realpath
#undef close
#undef pread
#undef pwrite
#undef sigprocmask
#undef write

static void reset(void)
{
    arm_calls = clear_calls = read_calls = open_calls = close_calls = scan = mask_calls = 0;
    arm_state = admitted = clear_state = sealed = valid = cached = reg_value = 0;
    last_error = 0; memset(live, 0, sizeof(live)); masked = false;
    memset(output, 0, sizeof(output)); memset(events, 0, sizeof(events)); event_count = 0;
    real_uid = effective_uid = 0; trial = TRIAL; release = RELEASE;
    uname_result = mask_fail = open_fail = read_fail = write_fail = write_short = close_fail = 0;
    failed_write_effect = false; write_extra = output_failure = stat_result = fs_result = rename_node = 0; write_errno = EIO; fault_status_call = fault_value_call = status_calls = value_calls = 0;
    bad_status = bad_value = "";
    filesystem_bad = node_bad = driver_bad = duplicates = root_owner = attr_mode = scan_error = 0;
}
static int run(void) { char *argv[] = { "shiba-selector-control", NULL }; cases++; return helper_main(1, argv); }
int main(void)
{
    reset();
    CHECK(run() == 0);
    CHECK(arm_calls == 1 && clear_calls == 1 && !reg_value);
    CHECK(!strcmp(events, "SVSASVCSV"));
    CHECK(strstr(output, "\"accepted\":true") && strstr(output, "\"cleanup_verified\":true"));
    CHECK(!masked && mask_calls == 2 && close_calls == 6);
    reset(); driver_bad = 1;
    CHECK(run() == 1 && arm_calls == 0 && clear_calls == 0);

    /* Entry and fixed discovery must fail before any control call. */
    for (unsigned i = 0; i < 8; i++) {
        reset();
        if (i == 0) real_uid = 1000;
        if (i == 1) effective_uid = 1000;
        if (i == 2) trial = NULL;
        if (i == 3) trial = "mainline-bootloader-v1";
        if (i == 4) release = "7.3.0-rc7-shiba-bootloader1";
        if (i == 5) uname_result = -1;
        if (i == 6) uname_result = 1;
        if (i == 7) trial = "";
        CHECK(run() == 1 && !open_calls && !arm_calls && !clear_calls);
    }
    for (unsigned i = 0; i < 3; i++) {
        char *argv[] = { "shiba-selector-control", "forbidden", NULL };
        const int argc[] = {0, 2, INT_MAX};
        reset(); cases++;
        CHECK(helper_main(argc[i], argv) == 1 && !open_calls && !arm_calls && !clear_calls);
        CHECK(strstr(output, "\"gate\":\"arguments\""));
    }
    for (unsigned i = 1; i <= 6; i++) {
        reset(); open_fail = (int)i;
        CHECK(run() == 1 && !arm_calls && !clear_calls);
    }
    for (unsigned i = 0; i < 11; i++) {
        reset();
        if (i == 0) filesystem_bad = 1;
        if (i == 1) node_bad = 1;
        if (i == 2) duplicates = 1;
        if (i == 3) root_owner = 1;
        if (i == 4) attr_mode = 1;
        if (i == 5) scan_error = 1;
        if (i == 6) stat_result = -1;
        if (i == 7) stat_result = 1;
        if (i == 8) fs_result = -1;
        if (i == 9) fs_result = 1;
        if (i == 10) rename_node = 1;
        CHECK(run() == 1 && !arm_calls && !clear_calls);
    }
    for (unsigned i = 0; i < 7; i++) {
        reset();
        if (i == 0) arm_state = 1;
        if (i == 1) admitted = 1;
        if (i == 2) clear_state = 1;
        if (i == 3) sealed = 1;
        if (i == 4) last_error = -EIO;
        if (i == 5) reg_value = 0xfc;
        if (i == 6) reg_value = 0x100fc;
        CHECK(run() == 1 && !arm_calls && !clear_calls);
    }
    /* Initial cached value is not substituted for the independent fresh read. */
    reset(); valid = 1; cached = 0xfc;
    CHECK(run() == 0 && arm_calls == 1 && clear_calls == 1);
    for (unsigned i = 1; i <= 7; i++) {
        reset(); read_fail = (int)i;
        CHECK(run() == 1);
        CHECK(arm_calls == (i > 3) && clear_calls == (i > 3));
        CHECK(strstr(output, "\"accepted\":false"));
    }
    for (unsigned role = 1; role <= 2; role++) {
        for (unsigned effect = 0; effect <= 1; effect++) {
            reset(); write_fail = (int)role; failed_write_effect = effect;
            CHECK(run() == 1 && arm_calls == 1 && clear_calls == 1);
            CHECK(strstr(output, "\"write_errno\":5") && strstr(output, "\"last_error\":-5"));
            if (role == 1 && effect) {
                CHECK(!reg_value && strstr(output, "\"cleanup_verified\":true"));
                CHECK(strstr(output, "\"accepted\":false"));
            }
        }
        reset(); write_short = (int)role;
        CHECK(run() == 1 && arm_calls == 1 && clear_calls == 1);
        reset(); write_extra = (int)role;
        CHECK(run() == 1 && arm_calls == 1 && clear_calls == 1);
    }
    /* EINTR and errno-less errors are not retried, and never become success. */
    for (unsigned i = 0; i < 3; i++) {
        reset(); write_fail = 1; failed_write_effect = true;
        write_errno = i == 0 ? EINTR : i == 1 ? EACCES : 0;
        CHECK(run() == 1 && arm_calls == 1 && clear_calls == 1 && !reg_value);
        CHECK(strstr(output, "\"cleanup_verified\":true"));
    }
    const char *malformed_status[] = {
        "", "arm_attempted=0", "arm_attempted=2 arm_write_admitted=0 clear_attempted=0 sealed=0 last_read_valid=0 last_value=0x00000000 last_error=0\n",
        "arm_attempted=00 arm_write_admitted=0 clear_attempted=0 sealed=0 last_read_valid=0 last_value=0x00000000 last_error=0\n",
        "arm_attempted=0 arm_write_admitted=0 clear_attempted=0 sealed=0 last_read_valid=0 last_value=0x00000000 last_error=1\n",
        "arm_attempted=0 arm_write_admitted=0 clear_attempted=0 sealed=0 last_read_valid=0 last_value=0x00000000 last_error=-0\n",
        "arm_attempted=0 arm_write_admitted=0 clear_attempted=0 sealed=0 last_read_valid=0 last_value=0x00000000 last_error=-99999999999999999999999999\n",
        "arm_attempted=0 arm_write_admitted=0 clear_attempted=0 sealed=0 last_read_valid=0 last_value=0x00000000 last_error=0\r\n",
        "arm_attempted=0 arm_write_admitted=0 clear_attempted=0 sealed=0 last_read_valid=0 last_value=0x00000000 last_error=0\nextra"
    };
    for (unsigned i = 0; i < sizeof(malformed_status) / sizeof(malformed_status[0]); i++) {
        reset(); fault_status_call = 1; bad_status = malformed_status[i];
        CHECK(run() == 1 && !arm_calls && !clear_calls);
    }
    for (unsigned sample = 2; sample <= 4; sample++) {
        reset(); fault_status_call = sample; bad_status = "bad\n";
        CHECK(run() == 1 && arm_calls == (sample > 2) && clear_calls == (sample > 2));
    }
    const char *malformed_value[] = { "", "0\n", "0xfc\n", "0x000000FC\n", "0x00000000\r\n", "0x00000000\nextra" };
    for (unsigned i = 0; i < sizeof(malformed_value) / sizeof(malformed_value[0]); i++) {
        reset(); fault_value_call = 1; bad_value = malformed_value[i];
        CHECK(run() == 1 && !arm_calls && !clear_calls);
    }
    for (unsigned sample = 2; sample <= 3; sample++) {
        reset(); fault_value_call = sample; bad_value = "0x00000001\n";
        CHECK(run() == 1 && arm_calls == 1 && clear_calls == 1);
    }
    for (unsigned i = 0; i < 2; i++) {
        reset(); mask_fail = (int)i + 1;
        CHECK(run() == 1 && arm_calls == i && clear_calls == i);
    }
    for (int fd = 100; fd <= 105; fd++) {
        reset(); close_fail = fd;
        CHECK(run() == 1 && arm_calls == (fd != 100) && clear_calls == (fd != 100));
    }
    reset(); output_failure = 1;
    CHECK(run() == 1 && arm_calls == 1 && clear_calls == 1 && !reg_value);
    printf("selector helper: %u cases, %u checks passed\n", cases, checks);
    return 0;
}
