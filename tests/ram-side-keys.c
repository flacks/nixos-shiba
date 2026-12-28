// SPDX-License-Identifier: GPL-2.0-only
/* Run the actual RAM event and wakeup checks on a pipe and a temporary file. */
#include <assert.h>

#define SHIBA_RAM_SIDE_KEYS 1
#define SHIBA_CORE_WATCHDOG 1
#define SHIBA_PINCTRL 1
#define main ram_init_main
#include "init.c"
#undef main

#ifdef SHIBA_RAM_KEY_WAKE
static bool pair(const struct input_event *events, int count, int code, long age)
{
	int fds[2];
	ssize_t size = count * sizeof(*events);

	assert(!pipe(fds));
	assert(write(fds[1], events, size) == size);
	bool ok = key_pair(fds[0], code, now_ms() - age);
	close(fds[0]);
	close(fds[1]);
	return ok;
}

int main(void)
{
	struct input_event normal[] = {
		{ .type = EV_KEY, .code = KEY_POWER, .value = 1 }, {},
		{ .type = EV_KEY, .code = KEY_POWER }, {}, {},
	};
	struct input_event quick[] = { normal[0], normal[2], {} };

	assert(pair(normal, 4, KEY_POWER, 0));
	assert(pair(quick, 3, KEY_POWER, 0));
	assert(!pair(normal, 4, KEY_POWER, 2000));
	assert(!pair(normal, 5, KEY_POWER, 0));
	assert(!pair(quick, 3, KEY_VOLUMEUP, 0));
	normal[1].code = SYN_DROPPED;
	assert(!pair(normal, 4, KEY_POWER, 0));
	normal[1].code = SYN_REPORT;
	normal[0].code = normal[2].code = KEY_VOLUMEUP;
	assert(pair(normal, 4, KEY_VOLUMEUP, 0));
	quick[0].code = quick[1].code = KEY_VOLUMEUP;
	assert(!pair(quick, 3, KEY_VOLUMEUP, 0));
	return 0;
}
#else
static bool feed(const void *data, size_t bytes, long age)
{
	int fds[2];

	assert(!pipe(fds));
	assert(write(fds[1], data, bytes) == (ssize_t)bytes);
	bool ok = keys_capture(fds[0], now_ms() - age);
	close(fds[0]);
	close(fds[1]);
	return ok;
}

static void check_wakeup(const char *path, const char *value, bool allowed)
{
	int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0600);

	assert(fd >= 0);
	assert(write(fd, value, strlen(value)) == (ssize_t)strlen(value));
	close(fd);
	assert(keys_runtime_only(path) == allowed);
	if (allowed && strcmp(value, "\n"))
		assert(read_attr(path, "disabled\n"));
}

int main(int argc, char **argv)
{
	const int order[] = { 115, 114, 116 };
	unsigned char caps[KEY_CNT / 8] = {}, down[KEY_CNT / 8] = {};
	struct input_event events[12] = {};

	assert(argc == 2);
	logfd = STDOUT_FILENO;
	check_wakeup(argv[1], "enabled\n", true);
	check_wakeup(argv[1], "disabled\n", true);
	check_wakeup(argv[1], "\n", true);
	check_wakeup(argv[1], "invalid\n", false);
	check_wakeup(argv[1], "", false);
	for (int i = 0; i < 3; i++) {
		int code = order[i];

		assert(!keys_released(caps, down));
		caps[code / 8] |= 1U << (code % 8);
		for (int j = 0; j < 2; j++)
			events[i * 4 + j * 2] = (struct input_event){
				.type = EV_KEY, .code = code, .value = 1 - j,
			};
	}
	assert(keys_released(caps, down));
	down[KEY_POWER / 8] = 1U << (KEY_POWER % 8);
	assert(!keys_released(caps, down));
	down[KEY_POWER / 8] = 0;
	caps[0] = 1;
	assert(!keys_released(caps, down));

	assert(feed(events, sizeof(events), 0));
	assert(!feed(events, sizeof(events), KEY_WINDOW_MS));
	assert(!feed(events, sizeof(events) - 1, 0));
	for (int i = 0; i < 12; i++) {
		struct input_event original = events[i];

		events[i].code = SYN_DROPPED;
		assert(!feed(events, sizeof(events), 0));
		events[i] = original;
		events[i].type = EV_MSC;
		assert(!feed(events, sizeof(events), 0));
		events[i] = original;
		if (!(i & 1)) {
			events[i].value ^= 1;
			assert(!feed(events, sizeof(events), 0));
			events[i].value = 2;
			assert(!feed(events, sizeof(events), 0));
			events[i] = original;
		}
	}
	events[0].code = KEY_POWER;
	assert(!feed(events, sizeof(events), 0));
	return 0;
}
#endif
