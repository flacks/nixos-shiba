// SPDX-License-Identifier: GPL-2.0-only
/* Exercise AOSP file open/read on a throwaway regular file. No TIPC or RPMB. */
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <libgen.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/uio.h>
#include <unistd.h>
#include "storage.h"

typedef int handle_t;
typedef uint64_t ns_handle_t;
typedef uint64_t ns_off_t;
typedef uint64_t data_block_t;
#define NO_ERROR 0
#define ERR_GENERIC (-1)
#define ERR_IO (-2)
#define ERR_NOT_VALID (-3)
#define ERR_NOT_IMPLEMENTED (-4)
#define SS_DBG_IO(...) ((void)0)
#define SS_ERR(...) ((void)0)
#define ALOGE(...) ((void)0)
#define ALOGW(...) ((void)0)
#define ALOGV(...) ((void)0)
#define ALOGI(...) ((void)0)
#define countof(x) (sizeof(x) / sizeof((x)[0]))

struct watcher;
struct storage_mapping_node;
static bool alternate_mode;
static const char *ssdir_name = "ss";
#define ALTERNATE_DATA_DIR "alternate/"
#define MAX_READ_SIZE 4096
static struct {
	struct storage_file_read_resp hdr;
	uint8_t data[MAX_READ_SIZE];
} read_rsp;

#define watch_progress(...) ((void)0)
#define sync_parent(...) ((void)0)
#define insert_fd(flags, fd, mapping) (fd)
#define lookup_fd(handle, dirty) ((int)(handle))
#define is_pending_symlink(handle) false
static int open_possibly_mapped_file(const char *name, const char *path, int flags,
				     struct storage_mapping_node **mapping)
{
	/* The Shiba init command supplies no file mappings. */
	assert(!strcmp(name, "0") && !strcmp(path, "ss/0") && !*mapping);
	assert(flags == O_RDWR || flags == (O_RDWR | O_CREAT));
	return open(path, flags | O_NOFOLLOW, 0600);
}

/* Synchronous in-process copy between the AOSP request and response handlers. */
static struct iovec *reply;
static int ipc_respond(struct storage_msg *msg, const void *data, size_t size)
{
	assert(size <= reply->iov_len);
	if (size)
		memcpy(reply->iov_base, data, size);
	msg->cmd |= STORAGE_RESP_BIT;
	return sizeof(*msg) + size;
}

/* The size handler must only use the regular-file branch. */
#define ioctl(...) (abort(), -1)
#include "proxy-ops.h"
#undef ioctl

static int sync_ipc_send_msg(int channel, struct iovec *tx, size_t n, struct iovec *rx, size_t nr)
{
	struct storage_msg *msg = tx[0].iov_base;
	assert(nr == 2 && msg == rx[0].iov_base);
	reply = &rx[1];
	if (msg->cmd == STORAGE_FILE_OPEN) {
		struct storage_file_open_req *request;
		assert(n == 3 && tx[1].iov_len == sizeof(*request) && tx[2].iov_len == 1);
		request = calloc(1, sizeof(*request) + 2);
		assert(request);
		memcpy(request, tx[1].iov_base, sizeof(*request));
		memcpy(request->name, tx[2].iov_base, 1);
		int result = storage_file_open(msg, request, sizeof(*request) + 1, NULL);
		free(request);
		return result;
	}
	assert(n == 2);
	if (msg->cmd == STORAGE_FILE_GET_MAX_SIZE)
		return storage_file_get_max_size(msg, tx[1].iov_base, tx[1].iov_len, NULL);
	assert(msg->cmd == STORAGE_FILE_READ);
	return storage_file_read(msg, tx[1].iov_base, tx[1].iov_len, NULL);
}

#include "ns-ops.h"

int main(void)
{
	char dir[] = "probe.XXXXXX";
	ns_handle_t file;
	data_block_t limit;
	uint8_t byte;

	assert(mkdtemp(dir) && !chdir(dir));
	assert(ns_open_file(1, "0", &file, true) < 0);
	assert(!mkdir("ss", 0700));
	assert(!ns_open_file(1, "0", &file, true));
	assert(!ns_get_max_size(1, file, &limit) && limit == max_file_size && limit >= 8 * 4096);
	assert(ns_read_pos(1, file, 0, &byte, 1) == 0);
	assert(write(file, "x", 1) == 1);
	assert(ns_read_pos(1, file, 0, &byte, 1) == 1 && byte == 'x');
	assert(!close(file));
	assert(ns_read_pos(1, file, 0, &byte, 1) < 0);
	puts("Trusty proxy passed absent directory, new file, maximum size, populated file and read error");
}
