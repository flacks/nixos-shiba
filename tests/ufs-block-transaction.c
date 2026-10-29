#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <scsi/sg.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/wait.h>
#include <unistd.h>

static ssize_t model_pread(int, void *, size_t, off_t);
static ssize_t model_pwrite(int, const void *, size_t, off_t);
static int model_fdatasync(int);
static int model_ioctl(int, unsigned long, ...);
#define pread model_pread
#define pwrite model_pwrite
#define fdatasync model_fdatasync
#define ioctl model_ioctl
#define SHIBA_UFS_BLOCK_TEST
#include "../tools/shiba-ufs-block.c"
#undef pread
#undef pwrite
#undef fdatasync
#undef ioctl

static int active_fd;
static char calls[32];
static unsigned int call_count;
static const char *scenario;
static unsigned int reads, writes, syncs, flushes;

static void note(int fd, char operation)
{
	assert(fd == active_fd && call_count < sizeof(calls) - 1);
	calls[call_count++] = operation;
	calls[call_count] = 0;
}

static ssize_t model_pread(int fd, void *buffer, size_t bytes, off_t offset)
{
	ssize_t result;
	note(fd, 'R');
	reads++;
	assert(bytes == PREFIX_BYTES && offset == BLOCK_PREFIX_OFFSET);
	assert((uintptr_t)buffer % 4096 == 0);
	if (!strcmp(scenario, "short-original") && reads == 1)
		return pread(fd, buffer, 4096, offset);
	result = pread(fd, buffer, bytes, offset);
	if (result == PREFIX_BYTES &&
	    ((!strcmp(scenario, "wrong-original") && reads == 1) ||
	     (!strcmp(scenario, "wrong-pattern") && reads == 2) ||
	     (!strcmp(scenario, "wrong-restore") && reads == 3)))
		((unsigned char *)buffer)[0] ^= 1;
	return result;
}

static ssize_t model_pwrite(int fd, const void *buffer, size_t bytes, off_t offset)
{
	ssize_t result;
	note(fd, 'W');
	writes++;
	assert(bytes == PREFIX_BYTES && offset == BLOCK_PREFIX_OFFSET);
	assert((uintptr_t)buffer % 4096 == 0);
	if ((!strcmp(scenario, "short-pattern") && writes == 1) ||
	    (!strcmp(scenario, "short-restore") && writes == 2))
		return pwrite(fd, buffer, 4096, offset);
	result = pwrite(fd, buffer, bytes, offset);
	if (writes == 1 && !strcmp(scenario, "blocked-output")) {
		int flags = fcntl(STDOUT_FILENO, F_GETFL);
		char fill[4096] = {0};
		assert(flags >= 0 && !fcntl(STDOUT_FILENO, F_SETFL, flags | O_NONBLOCK));
		while (write(STDOUT_FILENO, fill, sizeof(fill)) > 0) {}
		assert(errno == EAGAIN && !fcntl(STDOUT_FILENO, F_SETFL, flags));
		errno = 0;
	}
	if (writes == 1 && (!strcmp(scenario, "error-after-write") ||
			    !strcmp(scenario, "eintr-after-write"))) {
		assert(result == PREFIX_BYTES);
		errno = !strcmp(scenario, "eintr-after-write") ? EINTR : EIO;
		return -1;
	}
	if (writes == 1 && !strcmp(scenario, "interrupt-after-write")) abort_requested = 1;
	return result;
}

static int model_fdatasync(int fd)
{
	note(fd, 'D');
	syncs++;
	if ((!strcmp(scenario, "data-sync-error") && syncs == 1) ||
	    (!strcmp(scenario, "restore-sync-error") && syncs == 2)) {
		assert(!fdatasync(fd));
		errno = EIO;
		return -1;
	}
	return fdatasync(fd);
}

static int model_ioctl(int fd, unsigned long command, ...)
{
	va_list args;
	sg_io_hdr_t *io;
	unsigned int i;

	note(fd, 'F');
	flushes++;
	assert(command == SG_IO);
	va_start(args, command);
	io = va_arg(args, sg_io_hdr_t *);
	va_end(args);
	assert(io->interface_id == 'S' && io->cmd_len == 10);
	assert(io->cmdp[0] == 0x35);
	for (i = 1; i < 10; i++) assert(io->cmdp[i] == 0);
	assert(io->dxfer_direction == SG_DXFER_NONE);
	assert(!io->dxferp && !io->dxfer_len && !io->flags && !io->iovec_count);
	assert(io->timeout == 10000 && io->mx_sb_len == 96);
	if (flushes == 1) {
		if (!strcmp(scenario, "flush-error")) { errno = EIO; return -1; }
		if (!strcmp(scenario, "flush-status")) io->status = 2;
		if (!strcmp(scenario, "flush-residual")) io->resid = 1;
		if (!strcmp(scenario, "flush-sense")) { io->sb_len_wr = 1; io->sbp[0] = 0x70; }
	}
	return 0;
}

static int ready(void *context)
{
	struct block_transport *t = context;
	assert(t->fd == active_fd);
	if (!strcmp(scenario, "interrupt-at-begin")) abort_requested = 1;
	return 1;
}

int main(int argc, char **argv)
{
	char name[] = "/tmp/shiba-block-transaction-XXXXXX";
	unsigned char *original, *check, *sentinel;
	struct block_transport backend = {0};
	struct prefix_result result;
	struct prefix_transport transport = { .submit = block_submit_io,
		.context = &backend, .can_begin = ready };
	unsigned int i;
	int fd = mkstemp(name);

	assert(argc == 2);
	scenario = argv[1];
	assert(fd >= 0 && !ftruncate(fd, BLOCK_PREFIX_OFFSET + PREFIX_BYTES + 4096));
	assert(!close(fd));
	fd = open(name, O_RDWR | O_DIRECT | O_CLOEXEC);
	assert(fd >= 0 && block_fd_flags_valid(fd));
	{
		int buffered = open(name, O_RDWR | O_CLOEXEC);
		int readonly = open(name, O_RDONLY | O_DIRECT | O_CLOEXEC);
		int synced = open(name, O_RDWR | O_DIRECT | O_DSYNC | O_CLOEXEC);
		int flags;
		assert(buffered >= 0 && readonly >= 0 && synced >= 0);
		assert(!block_fd_flags_valid(buffered) && !block_fd_flags_valid(readonly));
		assert(!block_fd_flags_valid(synced));
		assert(!close(buffered) && !close(readonly) && !close(synced));
		flags = fcntl(fd, F_GETFL);
		assert(flags >= 0 && !fcntl(fd, F_SETFL, flags | O_APPEND));
		assert(!block_fd_flags_valid(fd));
		assert(!fcntl(fd, F_SETFL, flags) && block_fd_flags_valid(fd));
	}
	assert(!unlink(name));
	assert(!posix_memalign((void **)&original, 4096, PREFIX_BYTES));
	assert(!posix_memalign((void **)&check, 4096, PREFIX_BYTES));
	assert(!posix_memalign((void **)&sentinel, 4096, 4096));
	assert(!posix_memalign(&backend.aligned, 4096, PREFIX_BYTES));
	for (i = 0; i < PREFIX_BYTES; i++) original[i] = (unsigned char)(i * 17U + i / 31U);
	memset(sentinel, 0x6d, 4096);
	assert(pwrite(fd, original, PREFIX_BYTES, BLOCK_PREFIX_OFFSET) == PREFIX_BYTES);
	assert(pwrite(fd, sentinel, 4096, BLOCK_PREFIX_OFFSET - 4096) == 4096);
	assert(pwrite(fd, sentinel, 4096, BLOCK_PREFIX_OFFSET + PREFIX_BYTES) == 4096);
	backend.fd = active_fd = fd;
	abort_requested = !strcmp(scenario, "pre-abort");
	if (!strcmp(scenario, "buffered")) {
		int flags = fcntl(fd, F_GETFL);
		assert(flags >= 0 && !fcntl(fd, F_SETFL, flags & ~O_DIRECT));
	}
	if (!strcmp(scenario, "blocked-output")) {
		int output[2], retired[2], status;
		char proof;
		pid_t child;
		struct pollfd event;

		assert(!pipe(output) && !pipe(retired));
		child = fork();
		assert(child >= 0);
		if (!child) {
			close(output[0]); close(retired[0]);
			assert(dup2(output[1], STDOUT_FILENO) >= 0);
			close(output[1]);
			assert(!setvbuf(stdout, NULL, _IONBF, 0));
			prefix_transaction(&transport, original, &result);
			assert(result.accepted && backend.record_count == 9);
			assert(!strcmp(calls, "RWDFRWDFR"));
			assert(write(retired[1], "R", 1) == 1);
			block_print_records(&backend); /* Must block only after restoration. */
			_exit(3);
		}
		close(output[1]); close(retired[1]);
		event = (struct pollfd){ .fd = retired[0], .events = POLLIN };
		status = poll(&event, 1, 3000);
		if (status != 1 || !(event.revents & POLLIN)) {
			kill(child, SIGKILL); waitpid(child, NULL, 0);
			assert(!"blocked diagnostics delayed restoration");
		}
		assert(read(retired[0], &proof, 1) == 1 && proof == 'R');
		usleep(50000);
		assert(waitpid(child, &status, WNOHANG) == 0);
		assert(!kill(child, SIGKILL) && waitpid(child, &status, 0) == child);
		assert(pread(fd, check, PREFIX_BYTES, BLOCK_PREFIX_OFFSET) == PREFIX_BYTES);
		assert(!memcmp(check, original, PREFIX_BYTES));
		assert(pread(fd, check, 4096, BLOCK_PREFIX_OFFSET - 4096) == 4096);
		assert(!memcmp(check, sentinel, 4096));
		assert(pread(fd, check, 4096, BLOCK_PREFIX_OFFSET + PREFIX_BYTES) == 4096);
		assert(!memcmp(check, sentinel, 4096));
		assert(!close(fd) && !close(output[0]) && !close(retired[0]));
		free(original); free(check); free(sentinel); free(backend.aligned);
		puts("{\"case\":\"blocked-output\",\"restored_before_diagnostics\":true,\"actual_direct_io\":true}");
		return 0;
	}
	prefix_transaction(&transport, original, &result);
	assert(result.accepted == !strcmp(scenario, "success"));
	if (result.accepted) assert(result.restore_matches && !result.interrupted);
	if (!strcmp(scenario, "success")) assert(strcmp(calls, "RWDFRWDFR") == 0);
	assert(backend.record_count == call_count && call_count <= 9);
	if (!strcmp(scenario, "pre-abort") || !strcmp(scenario, "buffered"))
		assert(!reads && !writes && !syncs && !flushes);
	else if (!strcmp(scenario, "short-original") || !strcmp(scenario, "wrong-original") ||
		 !strcmp(scenario, "interrupt-at-begin"))
		assert(reads == 1 && !writes && !syncs && !flushes);
	else
		assert(writes == 2 && syncs == 2 && flushes == 2);
	assert(pread(fd, check, PREFIX_BYTES, BLOCK_PREFIX_OFFSET) == PREFIX_BYTES);
	assert((memcmp(check, original, PREFIX_BYTES) == 0) == (strcmp(scenario, "short-restore") != 0));
	assert(pread(fd, check, 4096, BLOCK_PREFIX_OFFSET - 4096) == 4096);
	assert(!memcmp(check, sentinel, 4096));
	assert(pread(fd, check, 4096, BLOCK_PREFIX_OFFSET + PREFIX_BYTES) == 4096);
	assert(!memcmp(check, sentinel, 4096));
	block_print_records(&backend);
	printf("{\"case\":\"%s\",\"actual_direct_io\":true,\"syscalls\":%u,\"accepted\":%s,"
	       "\"restored\":%s,\"calls\":\"%s\"}\n", scenario, call_count,
	       result.accepted ? "true" : "false", strcmp(scenario, "short-restore") ? "true" : "false", calls);
	assert(!close(fd));
	free(original); free(check); free(sentinel); free(backend.aligned);
	return 0;
}
