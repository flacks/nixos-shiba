#define _GNU_SOURCE
#include "../tools/shiba-ufs-receive-core.h"
#include <assert.h>
#include <fcntl.h>
#include <openssl/evp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static void zero_digest(unsigned char digest[32])
{
	unsigned char buffer[65536] = {0};
	unsigned int length = 0;
	EVP_MD_CTX *ctx = EVP_MD_CTX_new();
	assert(ctx && EVP_DigestInit_ex(ctx, EVP_sha256(), NULL) == 1);
	for (unsigned int i = 0; i < 1024; i++)
		assert(EVP_DigestUpdate(ctx, buffer, sizeof(buffer)) == 1);
	assert(EVP_DigestFinal_ex(ctx, digest, &length) == 1 && length == 32);
	EVP_MD_CTX_free(ctx);
}

int main(void)
{
	const char header[] = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\n";
	char directory[] = "/dev/shm/shiba-image-stream-XXXXXX";
	unsigned char digest[32];
	struct stat s;
	int parent, input, output;
	assert(mkdtemp(directory));
	parent = open(directory, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
	assert(parent >= 0);
	zero_digest(digest);
	for (unsigned int fault = 0; fault < 4; fault++) {
		struct image_receive_result result;
		unsigned char expected[32];
		memcpy(expected, digest, sizeof(expected));
		if (fault == 3) expected[0] ^= 1;
		input = openat(parent, "packet", O_CREAT | O_TRUNC | O_RDWR, 0600);
		output = openat(parent, "original", O_CREAT | O_TRUNC | O_RDWR, 0600);
		assert(input >= 0 && output >= 0);
		assert(write(input, header, sizeof(header) - 1) == 65);
		assert(!ftruncate(input, 65 + IMAGE_RECEIVE_BYTES + (fault == 2 ? 1 : fault == 1 ? -1 : 0)));
		assert(!lseek(input, 0, SEEK_SET));
		int accepted = image_receive_stream(input, output, expected, &result);
		assert(accepted == !fault);
		if (!fault) {
			assert(result.original_verified && result.expected_status == 1);
			assert(result.bytes == IMAGE_RECEIVE_BYTES);
			assert(!memcmp(result.original_sha, digest, sizeof(digest)));
			assert(!memcmp(result.expected_line, header, sizeof(header) - 1));
			assert(!fstat(output, &s) && s.st_size == IMAGE_RECEIVE_BYTES);
		}
		assert(!close(input) && !close(output));
	}
	assert(!unlinkat(parent, "packet", 0) && !unlinkat(parent, "original", 0));
	assert(!close(parent) && !rmdir(directory));
	puts("actual RAM receive stream:4 exact-length/hash cases passed; no device");
	return 0;
}
