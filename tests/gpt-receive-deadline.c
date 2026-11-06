/* Actual stream/EOF with modeled scheduling delays at readiness and read. */
#define _GNU_SOURCE
#include <time.h>
#include <poll.h>
#include <unistd.h>
#include <sys/mman.h>
#include <assert.h>
static int model_clock(clockid_t, struct timespec *);
static int model_poll(struct pollfd *, nfds_t, int);
static ssize_t model_read(int, void *, size_t);
#define clock_gettime model_clock
#define poll model_poll
#define read model_read
#define main receiver_entry
#include "../tools/shiba-gpt-receive.c"
#undef main
#undef read
#undef poll
#undef clock_gettime

static long milliseconds;
static unsigned scenario, polls;

static int model_clock(clockid_t clock, struct timespec *out)
{
	assert(clock == CLOCK_MONOTONIC);
	out->tv_sec = milliseconds / 1000;
	out->tv_nsec = milliseconds % 1000 * 1000000;
	return 0;
}

static int model_poll(struct pollfd *fds, nfds_t count, int timeout)
{
	(void)timeout;
	int ready = poll(fds, count, 0);
	polls++;
	if ((scenario == 1 && polls == 1) || (scenario == 2 && polls == 2)) milliseconds = 30001;
	return ready;
}

static ssize_t model_read(int fd, void *buffer, size_t bytes)
{
	ssize_t result = read(fd, buffer, bytes);
	if (scenario == 3 && result == 0) milliseconds = 30001;
	return result;
}

int main(void)
{
	for (scenario = 0; scenario < 4; scenario++) {
		unsigned char raw[GPT_RECEIVE_BYTES] = {0}, buffer[GPT_RECEIVE_BYTES];
		struct gpt_receive_result result = {0};
		int input = memfd_create("public receiver deadline fixture", MFD_CLOEXEC);
		assert(input >= 0 && write(input, raw, sizeof(raw)) == sizeof(raw) && lseek(input, 0, SEEK_SET) == 0);
		int flags = fcntl(input, F_GETFL);
		milliseconds = 0; polls = 0;
		int accepted = gpt_receive_stream(input, buffer, 30000, &result);
		assert(fcntl(input, F_GETFL) == flags && close(input) == 0);
		if (accepted != (scenario == 0)) {
			fprintf(stderr, "Receiver deadline scenario %u accepted=%d at %ld ms\n", scenario, accepted, milliseconds);
			return 1;
		}
	}
	puts("Actual GPT stream: four data, readiness and EOF deadline controls passed.");
	return 0;
}
