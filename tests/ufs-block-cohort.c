#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdlib.h>

static int open_attempts;
static int forbidden_open(const char *, int, ...);
#define open forbidden_open
#define main production_main
#include "../tools/shiba-ufs-block.c"
#undef open
#undef main

static int forbidden_open(const char *path, int flags, ...)
{
	(void)path; (void)flags;
	open_attempts++;
	errno = EACCES;
	return -1;
}

int main(void)
{
	char *argv[] = { "shiba-ufs-block", NULL };
	assert(!unsetenv("SHIBA_DEBUG_TRIAL"));
	assert(production_main(1, argv) == 1);
	assert(!setenv("SHIBA_DEBUG_TRIAL", "mainline-ufs-bounded-write-73", 1));
	assert(production_main(1, argv) == 1);
	assert(!setenv("SHIBA_DEBUG_TRIAL", "mainline-ufs-block-write-75", 1));
	assert(production_main(1, argv) == 1);
	assert(open_attempts == 0);
	return 0;
}
