// SPDX-License-Identifier: GPL-2.0-only
/* Test the application ID, request filter and file format with synthetic input. */
#define main root_client
#include "../tools/shiba-keymint-root.c"
#undef main
#include <assert.h>
#include <stdlib.h>
#ifdef FILTER_TEST
typedef uint8_t u8;
#define CONFIG_SHIBA_STORAGE_FOLLOW_TEST 1
#define CONFIG_SHIBA_DEVELOPMENT_UNLOCK 1
#include "shiba-keymint-generate.h"
#include "shiba-keymint-test.h"
#endif

int main(void)
{
	struct packet request;
	struct envelope e = { .size = MIN_BLOB }, copy;
	assert(generate_request(&request));
	assert(memmem(request.data, request.n, "shiba-devel-root-v1", 19));
	assert(!memmem(request.data, request.n, "shiba-disposable-v1", 19));
#ifdef FILTER_TEST
	assert(shiba_generate_matches(request.data, request.n));
	memcpy(memmem(request.data, request.n, application, 19), "shiba-disposable-v1", 19);
	assert(!shiba_generate_matches(request.data, request.n));
	for (int encrypt = 0; encrypt < 2; ++encrypt) {
		assert(begin_request(&request, &e, encrypt));
		assert(km_test_begin(request.data, request.data + request.n));
		memcpy(memmem(request.data, request.n, application, 19), "shiba-disposable-v1", 19);
		assert(!km_test_begin(request.data, request.data + request.n));
	}
#endif
	char dir[] = "./test-root-XXXXXX";
	assert(mkdtemp(dir) && !chdir(dir));
	assert(store("sample", &e) && !store("sample", &e));
	assert(load("sample", &copy) && copy.size == e.size);
	int fd = open("sample", O_WRONLY);
	assert(fd >= 0 && write(fd, "SHIBAG01", 8) == 8 && !close(fd));
	assert(!load("sample", &copy));
	assert(!unlink("sample") && !chdir("..") && !rmdir(dir));
	return 0;
}
