// SPDX-License-Identifier: GPL-2.0-only
/* Host stubs for the USB-only KeyMint diagnostic. */
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef uint8_t u8;
struct tipc_msg_buf { u8 bytes[3]; };
struct tipc_dn_chan { int chan; };
struct file { void *private_data; int f_flags; };
struct kiocb { struct file *ki_filp; };
struct iov_iter { u8 *data; size_t count, copied; };
static struct tipc_msg_buf buffer;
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
#define mb_put_data(buf, len) ((buf)->bytes)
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
	assert(channel == 1 && !memcmp(buf->bytes, allowed, sizeof(allowed)));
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
	assert(send_test(&io, 4, 3) == -EPERM);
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
	return 0;
}
