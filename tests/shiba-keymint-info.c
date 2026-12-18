// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the actual client over a packet socket. Never access a device. */
#define main keymint_main
#include "../tools/shiba-keymint-info.c"
#undef main
#include <assert.h>
#include <sys/socket.h>

/* Single final fragment, version 300, TEE, "test", "unit", clock present. */
static const uint8_t valid[] = {
	0, 0x82, 0, 0x81, 0x82, 0x11, 0x81, 0x85,
	0x19, 1, 0x2c, 1, 0x64, 't', 'e', 's', 't',
	0x64, 'u', 'n', 'i', 't', 0xf4,
};

static void exchange(const uint8_t *reply, size_t size, int expected)
{
	int pair[2];
	struct info info = { 0 };
	uint8_t sent[16];

	assert(socketpair(AF_UNIX, SOCK_SEQPACKET, 0, pair) == 0);
	if (reply)
		assert(write(pair[1], reply, size) == (ssize_t)size);
	assert(query(pair[0], 20, &info) == expected);
	assert(recv(pair[1], sent, sizeof(sent), MSG_DONTWAIT) == 3);
	assert(sent[0] == 0x82 && sent[1] == 0x11 && sent[2] == 0x80);
	assert(recv(pair[1], sent, sizeof(sent), MSG_DONTWAIT) == -1 && errno == EAGAIN);
	if (expected)
		assert(info.version == 0);
	else
		assert(info.version == 300 && !info.timestamp_required);
	close(pair[0]);
	close(pair[1]);
}

int main(void)
{
	const uint8_t service_error[] = { 0, 0x82, 0x20, 0x80 };
	uint8_t data[sizeof(valid) + 1] = { 0 };
	struct info info = { 0 };

	exchange(valid, sizeof(valid), 0);
	exchange(NULL, 0, -ETIMEDOUT);
	exchange(service_error, sizeof(service_error), -EPROTO);
	for (size_t i = 0; i < sizeof(valid); i++)
		assert(!decode(valid, i, &info));
	memcpy(data, valid, sizeof(valid));
	assert(!decode(data, sizeof(data), &info));
	/* More fragments, malformed/error envelopes and wrong response codes. */
	for (size_t i = 0; i < 8; i++) {
		data[i] ^= 1;
		assert(!decode(data, sizeof(valid), &info));
		data[i] ^= 1;
	}
	const uint8_t changes[][2] = {
		{8, 0x1b}, {8, 0x20}, {9, 0}, {11, 0}, {11, 2}, {11, 100},
		{12, 0x60}, {12, 0x44}, {12, 0x7f}, {12, 0x7a}, {13, 10},
		{17, 0x66}, {22, 0xf6},
	};
	for (size_t i = 0; i < sizeof(changes) / sizeof(changes[0]); i++) {
		memcpy(data, valid, sizeof(valid));
		data[changes[i][0]] = changes[i][1];
		assert(!decode(data, sizeof(valid), &info));
	}
	memcpy(data, valid, sizeof(valid));
	data[22] = 0xf5;
	assert(decode(data, sizeof(valid), &info) && info.timestamp_required);
	puts("KeyMint query, transport timeout and response checks passed");
	return 0;
}
