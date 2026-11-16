/* Fixed manual RESTART2 request; a returned syscall never proves a reboot. */
#define _GNU_SOURCE
#include <errno.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <sys/utsname.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    const char *gate = "arguments";
    const char *trial;
    struct utsname identity;
    long result = 0;
    int attempted = 0, saved_errno = 0;
    (void)argv;

    if (argc != 1) goto out;
    gate = "cohort";
    if (getuid() || geteuid()) goto out;
    trial = getenv("SHIBA_DEBUG_TRIAL");
    if (!trial || strcmp(trial, "mainline-bootloader-v1") ||
        uname(&identity) || strcmp(identity.release, "7.3.0-rc7-shiba-bootloader1"))
        goto out;

    sync();
    attempted = 1;
    errno = 0;
    result = syscall(SYS_reboot, (unsigned long)LINUX_REBOOT_MAGIC1,
                     (unsigned long)LINUX_REBOOT_MAGIC2,
                     (unsigned long)LINUX_REBOOT_CMD_RESTART2,
                     (const char *)"bootloader");
    saved_errno = errno;
    gate = "syscall-returned";
out:
    if (printf("{\"kind\":\"shiba-bootloader-reboot-v1\",\"accepted\":false,"
               "\"gate\":\"%s\",\"syscall_attempted\":%d,\"syscall_return\":%ld,\"errno\":%d}\n",
               gate, attempted, result, saved_errno) < 0)
        return EXIT_FAILURE;
    return EXIT_FAILURE;
}
