/* Real helper C, with every potentially effective boundary replaced in process. */
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/utsname.h>
#include <unistd.h>
#include <linux/reboot.h>

static unsigned uid_calls, euid_calls, env_calls, uname_calls, sync_calls, syscall_calls;
static unsigned output_calls, sequence;
static uid_t real_uid, effective_uid;
static int uname_error, call_errno;
static long call_result;
static const char *trial;
static const char *release;
static char output[512];

static uid_t model_getuid(void) { uid_calls++; return real_uid; }
static uid_t model_geteuid(void) { euid_calls++; return effective_uid; }
static char *model_getenv(const char *name)
{
    assert(!strcmp(name, "SHIBA_DEBUG_TRIAL"));
    env_calls++;
    return (char *)trial;
}
static int model_uname(struct utsname *identity)
{
    uname_calls++;
    memset(identity, 0, sizeof(*identity));
    assert(strlen(release) < sizeof(identity->release));
    strcpy(identity->release, release);
    return uname_error;
}
static void model_sync(void) { assert(!sequence); sequence = 1; sync_calls++; }
static long model_syscall(long number, ...)
{
    va_list arguments;
    assert(number == SYS_reboot && sequence == 1);
    va_start(arguments, number);
    assert(va_arg(arguments, unsigned long) == (unsigned long)LINUX_REBOOT_MAGIC1);
    assert(va_arg(arguments, unsigned long) == (unsigned long)LINUX_REBOOT_MAGIC2);
    assert(va_arg(arguments, unsigned long) == (unsigned long)LINUX_REBOOT_CMD_RESTART2);
    assert(!strcmp(va_arg(arguments, const char *), "bootloader"));
    va_end(arguments);
    assert(!syscall_calls);
    syscall_calls++;
    sequence = 2;
    errno = call_errno;
    return call_result;
}
static int model_printf(const char *format, ...)
{
    va_list arguments;
    va_start(arguments, format);
    int count = vsnprintf(output, sizeof(output), format, arguments);
    va_end(arguments);
    assert(count > 0 && count < (int)sizeof(output));
    output_calls++;
    return count;
}

#if __has_include("../tools/shiba-reboot-bootloader.c")
#define main reboot_program_main
#define getuid model_getuid
#define geteuid model_geteuid
#define getenv model_getenv
#define uname model_uname
#define sync model_sync
#define syscall model_syscall
#define printf model_printf
#include "../tools/shiba-reboot-bootloader.c"
#undef main
#undef getuid
#undef geteuid
#undef getenv
#undef uname
#undef sync
#undef syscall
#undef printf
#else
/* Explicit feature-absence adapter for the initial RED; no helper existed. */
static int reboot_program_main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    /* Keep boundary adapters referenced without executing any of them. */
    (void)model_getuid;
    (void)model_geteuid;
    (void)model_getenv;
    (void)model_uname;
    (void)model_sync;
    (void)model_syscall;
    (void)model_printf;
    return 1;
}
#endif

static void reset(void)
{
    uid_calls = euid_calls = env_calls = uname_calls = sync_calls = syscall_calls = 0;
    output_calls = sequence = 0;
    real_uid = effective_uid = 0;
    uname_error = call_errno = 0;
    call_result = -1;
    trial = "mainline-bootloader-v1";
    release = "7.3.0-rc7-shiba-bootloader1";
    memset(output, 0, sizeof(output));
}

int main(void)
{
    unsigned cases = 0;
    char *argv[] = {"shiba-reboot-bootloader", NULL};
    /* Vertical slice: a valid fixed cohort must make exactly one request.
     * Any return, including zero, is a failure rather than reboot acceptance. */
    reset();
    assert(reboot_program_main(1, argv) == 1);
    assert(syscall_calls == 1 && sync_calls == 1 && sequence == 2);
    assert(strstr(output, "\"accepted\":false") && strstr(output, "\"gate\":\"syscall-returned\""));
    cases++;
    for (unsigned i = 0; i < 4; i++) {
        const int counts[] = {0, 2, 3, 2147483647};
        reset();
        assert(reboot_program_main(counts[i], argv) == 1);
        assert(!uid_calls && !euid_calls && !env_calls && !uname_calls && !sync_calls && !syscall_calls);
        assert(strstr(output, "\"gate\":\"arguments\""));
        cases++;
    }
    for (unsigned bad = 0; bad < 7; bad++) {
        reset();
        if (bad == 0) real_uid = 1000;
        if (bad == 1) effective_uid = 1000;
        if (bad == 2) trial = NULL;
        if (bad == 3) trial = "mainline-gpt-original-v1";
        if (bad == 4) release = "7.3.0-rc7-shiba-gpt-original1";
        if (bad == 5) uname_error = -1; /* plausible release still must fail */
        if (bad == 6) trial = "";
        assert(reboot_program_main(1, argv) == 1);
        assert(!sync_calls && !syscall_calls);
        assert(strstr(output, "\"gate\":\"cohort\""));
        cases++;
    }
    const int errors[] = {EPERM, EIO, EINTR, 0};
    for (unsigned i = 0; i < sizeof(errors) / sizeof(errors[0]); i++) {
        reset();
        call_errno = errors[i];
        assert(reboot_program_main(1, argv) == 1 && syscall_calls == 1 && sync_calls == 1);
        assert(strstr(output, "\"accepted\":false"));
        cases++;
    }
    for (long value = 0; value < 2; value++) {
        reset();
        call_result = value;
        assert(reboot_program_main(1, argv) == 1 && syscall_calls == 1 && sync_calls == 1);
        assert(strstr(output, "\"accepted\":false"));
        cases++;
    }
    printf("{\"fixed_reboot_helper\":\"passed\",\"cases\":%u,\"real_reboot_syscalls\":0}\n", cases);
    return 0;
}
