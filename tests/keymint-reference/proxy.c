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
#include "shiba-proxy-open.h"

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
static struct shiba_open_counts opens;
static char summary[512];
#define pr_notice(...) do { \
	size_t used = strlen(summary); \
	int n = snprintf(summary + used, sizeof(summary) - used, __VA_ARGS__); \
	assert(n > 0 && (size_t)n < sizeof(summary) - used); \
} while (0)
#include "proxy-report.h"

static int open_possibly_mapped_file(const char *name, const char *path, int flags,
				     struct storage_mapping_node **mapping)
{
	/* The Shiba init command supplies no file mappings. */
	assert(!*mapping);
	assert(!strncmp(path, "ss/", 3) && !strcmp(path + 3, name));
	assert(flags == O_RDWR || flags == (O_RDWR | O_CREAT));
	/* Model the vendor prefix for classification only. Open relative to
	 * the throwaway working directory, as in the original fixture.
	 */
	char label[64];
	int len = snprintf(label, sizeof(label), "/data/vendor/%s", path);
	assert(len > 0 && (size_t)len < sizeof(label));
	enum shiba_backing id = shiba_backing_id("storageproxyd", label, flags);
	assert(id == SS_DATA || id == SS_ALT || id == SS_PERSIST || id == SS_NSP);
	shiba_open_begin(&opens, id);
	int fd = open(path, flags | O_NOFOLLOW, 0600);
	shiba_open_end(&opens, id, fd < 0 ? -errno : 0);
	return fd;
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
/* Host dirname may truncate its input. Keep the full alternate pathname
 * for the proxy's subsequent open, as observed on the handset.
 */
#define dirname(path) dirname(strdupa(path))
#include "proxy-ops.h"
#undef dirname
#undef ioctl

static int sync_ipc_send_msg(int channel, struct iovec *tx, size_t n, struct iovec *rx, size_t nr)
{
	struct storage_msg *msg = tx[0].iov_base;
	assert(nr == 2 && msg == rx[0].iov_base);
	reply = &rx[1];
	if (msg->cmd == STORAGE_FILE_OPEN) {
		struct storage_file_open_req *request;
		assert(n == 3 && tx[1].iov_len == sizeof(*request));
		size_t len = tx[2].iov_len;
		assert(len == 1 || len == strlen("persist/0") || len == strlen("alternate/0"));
		request = calloc(1, sizeof(*request) + len + 1);
		assert(request);
		memcpy(request, tx[1].iov_base, sizeof(*request));
		memcpy(request->name, tx[2].iov_base, len);
		int result = storage_file_open(msg, request, sizeof(*request) + len, NULL);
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

static void check_observer(void)
{
	const char *data = "/data/vendor/ss/0";
	const char *proxy = "storageproxyd";
	struct shiba_open_counts s = {};

	assert(!shiba_backing_id("other", data, O_RDWR));
	assert(!shiba_backing_id("storageproxyd2", data, O_RDWR));
	assert(!shiba_backing_id(proxy, data, O_RDONLY));
	assert(!shiba_backing_id(proxy, data, O_WRONLY));
	assert(!shiba_backing_id(proxy, "/data/vendor/ss/01", O_RDWR));
	assert(!shiba_backing_id(proxy, "/data/vendor/ss/persist/00", O_RDWR));
	assert(shiba_backing_id(proxy, "/data/vendor/ss/alternate/0", O_RDWR) == SS_ALT);
	assert(shiba_backing_id(proxy, "/data/vendor/ss/persist/nsp", O_RDWR) == SS_NSP);
	shiba_open_begin(&s, SS_DATA);
	shiba_open_begin(&s, SS_PERSIST);
	shiba_open_end(&s, SS_PERSIST, -EACCES);
	assert(s.first == SS_DATA && s.pending == 1 && s.overlap && s.file[SS_PERSIST].other == 1);
	s = (struct shiba_open_counts){};
	shiba_open_end(&s, SS_DATA, 0);
	assert(s.overlap && !s.pending && !s.file[SS_DATA].ok);
}

int main(void)
{
	char dir[] = "probe.XXXXXX";
	ns_handle_t file;
	data_block_t limit;
	uint8_t byte;

	check_observer();
	assert(mkdtemp(dir) && !chdir(dir));
	assert(ns_open_file(1, "persist/0", &file, true) < 0);
	assert(opens.first == SS_PERSIST && opens.file[SS_PERSIST].absent == 2);
	opens = (struct shiba_open_counts){};
	assert(ns_open_file(1, "0", &file, true) < 0);
	assert(ns_open_file(1, "alternate/0", &file, true) < 0);
	report_opens("before-data", &opens);
	assert(!strcmp(summary,
		       "shiba-ss before-data first=1 pending=0 overlap=0\n"
		       "shiba-ss before-data data=0/2/0 alt=0/2/0\n"
		       "shiba-ss before-data persist=0/0/0 nsp=0/0/0\n"));
	opens = (struct shiba_open_counts){};
	assert(!mkdir("ss", 0700));
	assert(!mkdir("ss/persist", 0700));
	assert(!ns_open_file(1, "0", &file, true));
	assert(!ns_get_max_size(1, file, &limit) && limit == max_file_size && limit >= 8 * 4096);
	assert(ns_read_pos(1, file, 0, &byte, 1) == 0);
	assert(write(file, "x", 1) == 1);
	assert(ns_read_pos(1, file, 0, &byte, 1) == 1 && byte == 'x');
	assert(!close(file));
	assert(ns_read_pos(1, file, 0, &byte, 1) < 0);
	assert(!ns_open_file(1, "persist/0", &file, true) && !close(file));
	assert(!ns_open_file(1, "persist/nsp", &file, true) && !close(file));
	assert(opens.file[SS_DATA].absent == 1 && opens.file[SS_DATA].ok == 1);
	opens = (struct shiba_open_counts){};
	assert(!ns_open_file(1, "0", &file, true) && !close(file));
	assert(!ns_open_file(1, "persist/0", &file, true) && !close(file));
	assert(!ns_open_file(1, "persist/nsp", &file, true) && !close(file));
	summary[0] = 0;
	report_opens("after-data", &opens);
	assert(!strcmp(summary,
		       "shiba-ss after-data first=1 pending=0 overlap=0\n"
		       "shiba-ss after-data data=1/0/0 alt=0/0/0\n"
		       "shiba-ss after-data persist=1/0/0 nsp=1/0/0\n"));
	puts("Trusty proxy open order, retries, outcomes, filtering and split cases passed");
	puts("Trusty proxy passed absent directory, new file, maximum size, populated file and read error");
}
