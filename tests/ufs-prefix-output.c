/* A blocked diagnostic sink must not delay restoration after a possible write. */
#define main production_main
#define ioctl modeled_ioctl
#include "../tools/shiba-ufs-prefix.c"
#undef main
#undef ioctl
#include <stdarg.h>
#include <sys/mman.h>
#include <sys/wait.h>

struct shared_state {
	unsigned char disk[PREFIX_BYTES];
	volatile unsigned int calls, writes;
};
static struct shared_state *state;

int modeled_ioctl(int fd, unsigned long request, ...)
{
	va_list args;
	sg_io_hdr_t *h;
	(void)fd;
	va_start(args, request); h = va_arg(args, sg_io_hdr_t *); va_end(args);
	if (request != SG_IO) abort();
	state->calls++;
	if (h->cmdp[0] == 0x88) memcpy(h->dxferp, state->disk, h->dxfer_len);
	if (h->cmdp[0] == 0x8a) {
		memcpy(state->disk, h->dxferp, h->dxfer_len); state->writes++;
		if (state->writes == 1) {
			int flags = fcntl(1, F_GETFL);
			char fill[4096] = {0};
			if (fcntl(1, F_SETFL, flags | O_NONBLOCK)) abort();
			while (write(1, fill, sizeof(fill)) > 0) {}
			if (errno != EAGAIN || fcntl(1, F_SETFL, flags)) abort();
		}
	}
	return 0;
}

int main(void)
{
	int pipefd[2], status = 0, done = 0;
	pid_t child;
	state = mmap(NULL, sizeof(*state), PROT_READ | PROT_WRITE,
		     MAP_SHARED | MAP_ANONYMOUS, -1, 0);
	if (state == MAP_FAILED || pipe(pipefd)) return 2;
	child = fork();
	if (child < 0) return 2;
	if (child == 0) {
		unsigned char original[PREFIX_BYTES] = {0};
		struct prefix_result r;
		int fake_fd = 100;
		struct prefix_transport t = { submit_io, &fake_fd, NULL };
		close(pipefd[0]);
		if (dup2(pipefd[1], 1) < 0) _exit(2);
		close(pipefd[1]);
		prefix_transaction(&t, original, &r);
		_exit(r.accepted ? 0 : 3);
	}
	close(pipefd[1]);
	for (int i = 0; i < 200; i++) {
		if (waitpid(child, &status, WNOHANG) == child) { done = 1; break; }
		usleep(10000);
	}
	if (!done) { kill(child, SIGKILL); waitpid(child, &status, 0); }
	close(pipefd[0]);
	if (!done || !WIFEXITED(status) || WEXITSTATUS(status) ||
	    state->calls != 7 || state->writes != 2 || state->disk[0] != 0) {
		fprintf(stderr, "blocked output delayed restoration: done=%d calls=%u writes=%u byte0=%02x\n",
			done, state->calls, state->writes, state->disk[0]);
		return 1;
	}
	munmap(state, sizeof(*state));
	puts("blocked stdout: production submit completed restoration before diagnostics");
	return 0;
}
