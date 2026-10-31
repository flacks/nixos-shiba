#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/utsname.h>
#include <unistd.h>

static int scenario, opens, receives;
static char *fixture_path;
uid_t receive_entry_uid(void);
int receive_entry_uname(struct utsname *u);
int receive_entry_fstat(int fd, struct stat *s);
int receive_entry_open(const char *path, int flags, ...);
#define main image_receive_program_main
#define geteuid receive_entry_uid
#define uname receive_entry_uname
#define fstat receive_entry_fstat
#define open receive_entry_open
#define image_receive_at receive_entry_at
#include "../tools/shiba-ufs-image-receive.c"
#undef main
#undef geteuid
#undef uname
#undef fstat
#undef open
#undef image_receive_at

uid_t receive_entry_uid(void) { return scenario == 4 ? 1000 : 0; }

int receive_entry_uname(struct utsname *u)
{
	memset(u, 0, sizeof(*u));
	strcpy(u->release, scenario == 6 ? "wrong-kernel" : "7.3.0-rc7-shiba-ufs-restore1");
	return scenario == 5 ? -1 : 0;
}

int receive_entry_fstat(int fd, struct stat *s)
{
	assert(fd == STDIN_FILENO);
	if (scenario == 8) { errno = EBADF; return -1; }
	memset(s, 0, sizeof(*s));
	s->st_mode = scenario == 7 ? S_IFCHR : S_IFIFO;
	return 0;
}

int receive_entry_open(const char *path, int flags, ...)
{
	assert(!strcmp(path, "/run/ufs-image-restore"));
	assert((flags & O_ACCMODE) == O_RDONLY && (flags & O_DIRECTORY) &&
		(flags & O_NOFOLLOW) && (flags & O_CLOEXEC));
	assert(fcntl(3, F_GETFD) < 0 && errno == EBADF);
	opens++;
	if (scenario == 9) { errno = EACCES; return -1; }
	return open(fixture_path, flags);
}

int receive_entry_at(int directory, int input, uid_t owner,
		     const unsigned char original_sha[32], struct image_receive_result *r)
{
	const unsigned char expected[32] = {
		0x1a,0x87,0x5b,0x0a,0x3f,0x9e,0xa9,0x33,0xdc,0x13,0x53,0xc1,0x3e,0xfc,0x22,0x21,
		0xfc,0xdd,0xe8,0x11,0x11,0xf5,0x95,0xd1,0x58,0xac,0xea,0x6b,0x84,0x6d,0xe4,0x78
	};
	assert(directory >= 0 && input == STDIN_FILENO && owner == 0);
	assert(!memcmp(original_sha, expected, 32));
	receives++;
	memset(r, 0, sizeof(*r));
	r->gate = scenario == 10 ? "sha256" : "complete";
	r->bytes = IMAGE_RECEIVE_BYTES;
	r->expected_status = 1;
	r->original_verified = r->original_published = r->ready_published = scenario != 10;
	memcpy(r->original_sha, expected, sizeof(expected));
	return scenario != 10;
}

int main(void)
{
	char path[] = "/dev/shm/shiba-receive-entry-XXXXXX";
	assert(mkdtemp(path)); fixture_path = path;
	for (scenario = 0; scenario <= 10; scenario++) {
		char *argv[] = {"shiba-ufs-image-receive", "/dev/sda", NULL};
		assert(!setenv("SHIBA_DEBUG_TRIAL", scenario == 2 ? "wrong" : "mainline-ufs-image-restore-v1", 1));
		if (scenario == 1) assert(!unsetenv("SHIBA_DEBUG_TRIAL"));
		int fd = open(path, O_RDONLY | O_DIRECTORY);
		assert(fd >= 0 && dup2(fd, 3) == 3);
		if (fd != 3) assert(!close(fd));
		opens = receives = 0;
		int rc = image_receive_program_main(scenario == 3 ? 2 : 1, argv);
		assert(rc == (scenario ? 1 : 0));
		assert(opens == (scenario == 0 || scenario >= 9));
		assert(receives == (scenario == 0 || scenario == 10));
		assert(fcntl(3, F_GETFD) < 0 && errno == EBADF);
	}
	assert(!rmdir(path));
	puts("actual fixed receiver entry:11 cohort/input/path/fd3 cases passed; identity and core boundary modeled");
	return 0;
}
