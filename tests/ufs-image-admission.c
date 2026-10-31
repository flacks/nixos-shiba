/* Actual ready/preflight control flow with only OS response boundaries modeled. */
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/capability.h>
#include <linux/fs.h>
#include <linux/magic.h>
#include <signal.h>
#include <stdio.h>
#include <stdarg.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/utsname.h>
#include <sys/vfs.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
static long now, after;
static unsigned clocks, forks, waits;
static int status_value, interrupt_wait, fail_fork, fail_wait, fail_clock;
static int model_clock(clockid_t kind, struct timespec *t)
{
    assert(kind == CLOCK_BOOTTIME);
    clocks++;
    if (fail_clock == (int)clocks) return -1;
    t->tv_sec = now; t->tv_nsec = 0;
    return 0;
}
static int model_fstat(int fd, struct stat *s)
{
    assert(fd == 42);
    *s = (struct stat){ .st_mode = S_IFBLK | 0400, .st_rdev = makedev(8,0) };
    return 0;
}
static int model_ioctl(int fd, unsigned long request, ...)
{
    va_list args;
    assert(fd == 42);
    va_start(args, request); void *v = va_arg(args, void *); va_end(args);
    if (request == BLKROGET) *(int *)v = 1;
    else if (request == BLKSSZGET || request == BLKPBSZGET) *(int *)v = 4096;
    else if (request == BLKGETSIZE64) *(unsigned long long *)v = 499490816ULL * 512;
    else assert(0);
    return 0;
}
static pid_t model_fork(void) { forks++; return fail_fork ? -1 : 123; }
static pid_t model_wait(pid_t child, int *status, int options)
{
    assert(child == 123 && options == 0);
    waits++;
    if (interrupt_wait && waits == 1) { errno = EINTR; return -1; }
    if (fail_wait) { errno = ECHILD; return -1; }
    *status = status_value; now = after;
    return child;
}
#define clock_gettime model_clock
#define fstat model_fstat
#define ioctl model_ioctl
#define fork model_fork
#define waitpid model_wait
#define main image_program_main
#include "../tools/shiba-ufs-image-restore.c"
#undef main
static void reset(void)
{
    now = after = 599; clocks = forks = waits = 0;
    status_value = interrupt_wait = fail_fork = fail_wait = fail_clock = 0;
}
int main(void)
{
    struct image_context c = { .fd = 42 };
    reset(); after = 601;
    assert(!image_target_ready(&c) && clocks == 2 && waits == 1);
    reset();
    assert(image_target_ready(&c) && clocks == 2 && waits == 1);
    reset(); now = 600;
    assert(!image_target_ready(&c) && !forks);
    reset(); interrupt_wait = 1; after = 601;
    assert(!image_target_ready(&c) && clocks == 2 && waits == 2);
    reset(); status_value = 1 << 8;
    assert(!image_target_ready(&c));
    reset(); status_value = SIGTERM;
    assert(!image_target_ready(&c));
    reset(); fail_fork = 1;
    assert(!image_target_ready(&c) && !waits);
    reset(); fail_wait = 1;
    assert(!image_target_ready(&c));
    reset(); fail_clock = 2;
    assert(!image_target_ready(&c));
    puts("actual ready/preflight control:9 clock/child-retirement cases passed");
    return 0;
}
