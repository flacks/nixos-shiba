/* Fixed restore-cohort stdin receiver; all published data stays on private RAM. */
#define _GNU_SOURCE
#include "shiba-ufs-receive-core.h"
#include <fcntl.h>
#include <inttypes.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/utsname.h>
#include <unistd.h>

static const unsigned char receive_original_sha[32] = {
	0x1a,0x87,0x5b,0x0a,0x3f,0x9e,0xa9,0x33,0xdc,0x13,0x53,0xc1,0x3e,0xfc,0x22,0x21,
	0xfc,0xdd,0xe8,0x11,0x11,0xf5,0x95,0xd1,0x58,0xac,0xea,0x6b,0x84,0x6d,0xe4,0x78
};

int main(int argc, char **argv)
{
	const char *trial = getenv("SHIBA_DEBUG_TRIAL"), *gate = "cohort";
	struct image_receive_result r = {.gate = "cohort", .expected_status = -1};
	struct sigaction action = {.sa_handler = SIG_IGN};
	struct utsname u;
	struct stat s;
	int directory = -1, accepted = 0;
	(void)argv;
	close(3); umask(077);
	if (argc != 1 || !trial || strcmp(trial, "mainline-ufs-image-restore-v1") ||
	    geteuid() || uname(&u) || strcmp(u.release, "7.3.0-rc7-shiba-ufs-restore1")) goto out;
	gate = "stdio-input";
	if (fstat(STDIN_FILENO, &s) ||
	    !(S_ISREG(s.st_mode) || S_ISFIFO(s.st_mode) || S_ISSOCK(s.st_mode))) goto out;
	gate = "signal";
	sigemptyset(&action.sa_mask);
	if (sigaction(SIGPIPE, &action, NULL)) goto out;
	gate = "private-tmpfs-directory";
	directory = open("/run/ufs-image-restore", O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
	if (directory < 0) goto out;
	accepted = image_receive_at(directory, STDIN_FILENO, 0, receive_original_sha, &r);
	gate = r.gate;
out:
	if (directory >= 0) close(directory);
	/* The marker, not delivery of this output, is the readiness authority.
	 * All file writes/fds retire before it. Lost output must not cause a retry.
	 */
	printf("{\"kind\":\"restore-receive\",\"gate\":\"%s\",\"bytes\":%" PRIu64 ","
	       "\"original_verified\":%d,\"original_published\":%d,\"expected_status\":%d,"
	       "\"expected_published\":%d,\"ready_published\":%d,\"original_sha256\":\"",
	       gate, r.bytes, r.original_verified, r.original_published, r.expected_status,
	       r.expected_published, r.ready_published);
	for (unsigned int i = 0; i < 32; i++) printf("%02x", r.original_sha[i]);
	printf("\",\"accepted\":%s}\n", accepted ? "true" : "false");
	return accepted ? 0 : 1;
}
