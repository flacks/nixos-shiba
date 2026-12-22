// SPDX-License-Identifier: GPL-2.0-only
/* Host stubs for the USB-only KeyMint diagnostic. */
#include <assert.h>
#define memzero_explicit(p, n) memset(p, 0, n)
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef uint8_t u8;
#ifdef CONFIG_SHIBA_STORAGE_GENERATE_TEST
#include "shiba-keymint-generate.h"
static bool gate_open, gate_used;
static bool shiba_storage_generate_claim(const u8 *data, size_t len)
{
	if (!gate_open || gate_used || !shiba_generate_matches(data, len))
		return false;
	gate_used = true;
	return true;
}
struct tipc_msg_buf { u8 bytes[sizeof(shiba_generate_request)]; };
#else
struct tipc_msg_buf { u8 bytes[3]; };
#endif
struct tipc_dn_chan { int chan; };
struct file { void *private_data; int f_flags; };
struct kiocb { struct file *ki_filp; };
struct iov_iter { u8 *data; size_t count, copied; };
static struct tipc_msg_buf buffer;
static size_t copied_bytes;
static unsigned connects, allocations, sends, releases;
static int wait_result, queue_result, no_buffer;
static size_t space = sizeof(buffer.bytes);
static const u8 allowed[] = { 0x82, 0x11, 0x80 };

#define __user
#define MAX_SRV_NAME_LEN 64
#define REPLY_TIMEOUT 10
#define TXBUF_TIMEOUT 20
#define trace_trusty_ipc_connect_end(channel, result) ((void)0)
#define dn_wait_for_reply(dn, timeout) wait_result
#define iov_iter_count(it) ((it)->count)
#define IS_ERR(ptr) (!(ptr))
#define PTR_ERR(ptr) (-ETIMEDOUT)
#define mb_avail_space(buf) space
#define mb_put_data(buf, len) (copied_bytes = (len), (buf)->bytes)
#define tipc_chan_put_txbuf(channel, buf) (++releases)

static int strncpy_from_user(char *dst, const char *src, size_t limit)
{
	if (!src)
		return -EFAULT;
	size_t n = strnlen(src, limit);
	memcpy(dst, src, n < limit ? n + 1 : n);
	return n;
}

static int tipc_chan_connect(int channel, const char *name)
{
	assert(channel == 1 && !strcmp(name, "com.android.trusty.keymint"));
	++connects;
	return 0;
}

static size_t copy_from_iter(void *dst, size_t size, struct iov_iter *it)
{
	assert(it->copied <= size);
	memcpy(dst, it->data, it->copied);
	/* Mutating the user buffer after the copy must not change the packet. */
	memset(it->data, 0xff, it->copied);
	return it->copied;
}

static struct tipc_msg_buf *tipc_chan_get_txbuf_timeout(int channel, int timeout)
{
	assert(channel == 1 && timeout == TXBUF_TIMEOUT);
	++allocations;
	return no_buffer ? NULL : &buffer;
}

static int tipc_chan_queue_msg(int channel, struct tipc_msg_buf *buf)
{
	assert(channel == 1);
#ifdef CONFIG_SHIBA_STORAGE_GENERATE_TEST
	assert((copied_bytes == sizeof(allowed) && !memcmp(buf->bytes, allowed, sizeof(allowed))) ||
	       shiba_generate_matches(buf->bytes, copied_bytes));
#else
	assert(copied_bytes == sizeof(allowed) && !memcmp(buf->bytes, allowed, sizeof(allowed)));
#endif
	++sends;
	return queue_result;
}

#include "driver.h"

static ssize_t send_test(struct kiocb *io, size_t count, size_t copied)
{
	u8 data[sizeof(allowed)];
	memcpy(data, allowed, sizeof(data));
	struct iov_iter it = { data, count, copied };
	return tipc_write_iter(io, &it);
}

int main(void)
{
	struct tipc_dn_chan dn = { 1 };
	struct file file = { &dn, 0 };
	struct kiocb io = { &file };
	char long_name[MAX_SRV_NAME_LEN + 1];
	memset(long_name, 'x', sizeof(long_name) - 1);
	long_name[MAX_SRV_NAME_LEN] = '\0';
	assert(dn_connect_ioctl(&dn, NULL) == -EFAULT);
	assert(dn_connect_ioctl(&dn, long_name) == -ENAMETOOLONG);
	assert(dn_connect_ioctl(&dn, "") == -EPERM);
	assert(dn_connect_ioctl(&dn, "com.android.trusty.keymint.extra") == -EPERM);
	assert(dn_connect_ioctl(&dn, "com.android.trusty.storage.proxy") == -EPERM);
	assert(!connects);
	wait_result = -ETIMEDOUT;
	assert(dn_connect_ioctl(&dn, "com.android.trusty.keymint") == -ETIMEDOUT);
	wait_result = 0;
	assert(!dn_connect_ioctl(&dn, "com.android.trusty.keymint") && connects == 2);
	assert(send_test(&io, 0, 0) == -EPERM);
	assert(send_test(&io, 2, 2) == -EPERM);
#ifdef CONFIG_SHIBA_STORAGE_GENERATE_TEST
	assert(send_test(&io, 4, 3) == -EFAULT);
#else
	assert(send_test(&io, 4, 3) == -EPERM);
#endif
	assert(send_test(&io, 3, 2) == -EFAULT);
	for (size_t i = 0; i < sizeof(allowed); ++i) {
		for (int byte = 0; byte < 256; ++byte) {
			if (byte == allowed[i])
				continue;
			u8 data[sizeof(allowed)];
			memcpy(data, allowed, sizeof(data));
			data[i] = byte;
			struct iov_iter it = { data, 3, 3 };
			assert(tipc_write_iter(&io, &it) == -EPERM);
		}
	}
	assert(!allocations && !sends && !releases);
	no_buffer = 1;
	assert(send_test(&io, 3, 3) == -ETIMEDOUT && !releases);
	no_buffer = 0;
	space = 2;
	assert(send_test(&io, 3, 3) == -EMSGSIZE && !sends && releases == 1);
	space = 3;
	queue_result = -EIO;
	assert(send_test(&io, 3, 3) == -EIO && sends == 1 && releases == 2);
	queue_result = 0;
	assert(send_test(&io, 3, 3) == 3 && sends == 2 && releases == 2);
	puts("KeyMint diagnostic accepts hardware info and rejects all 765 single-byte mutations");
#ifdef CONFIG_SHIBA_STORAGE_GENERATE_TEST
	for (int fault = 0; fault < 4; fault++) {
		u8 data[sizeof(shiba_generate_request)];
		struct iov_iter it = { data, sizeof(data) - 1, sizeof(data) - 1 };
		gate_open = gate_used = false;
		memcpy(data, shiba_generate_request, sizeof(data));
		assert(tipc_write_iter(&io, &it) == -EPERM && !gate_used);
		gate_open = true;
		memcpy(data, shiba_generate_request, sizeof(data));
		no_buffer = fault == 1;
		space = fault == 2 ? 3 : sizeof(buffer.bytes);
		queue_result = fault == 3 ? -EIO : 0;
		ssize_t expected = fault == 1 ? -ETIMEDOUT : fault == 2 ? -EMSGSIZE : fault == 3 ? -EIO : (ssize_t)sizeof(data) - 1;
		assert(tipc_write_iter(&io, &it) == expected && gate_used);
		memcpy(data, shiba_generate_request, sizeof(data));
		assert(tipc_write_iter(&io, &it) == -EPERM);
	}
	puts("Ready-window IPC gate preserves the private request and consumes failures without retry");
#endif
	return 0;
}
