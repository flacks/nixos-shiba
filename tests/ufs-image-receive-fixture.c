/* Test-only public fixture producer for actual receiver -> shell handoff. */
#define _GNU_SOURCE
#include "../tools/shiba-ufs-receive-core.h"
#include <assert.h>
#include <fcntl.h>
#include <openssl/evp.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

int main(int argc, char **argv)
{
	unsigned char zero[65536] = {0}, digest[32], header[65];
	unsigned int length;
	struct image_receive_result result;
	assert(argc == 2);
	int directory = open(argv[1], O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
	int packet = memfd_create("public-image-fixture", MFD_CLOEXEC);
	assert(directory >= 0 && packet >= 0);
	memset(header, '-', 64); header[64] = '\n';
	assert(write(packet, header, sizeof(header)) == sizeof(header));
	assert(!ftruncate(packet, sizeof(header) + IMAGE_RECEIVE_BYTES));
	assert(!lseek(packet, 0, SEEK_SET));
	EVP_MD_CTX *ctx = EVP_MD_CTX_new();
	assert(ctx && EVP_DigestInit_ex(ctx, EVP_sha256(), NULL) == 1);
	for (unsigned int i = 0; i < 1024; i++) assert(EVP_DigestUpdate(ctx, zero, sizeof(zero)) == 1);
	assert(EVP_DigestFinal_ex(ctx, digest, &length) == 1 && length == 32);
	EVP_MD_CTX_free(ctx);
	assert(image_receive_at(directory, packet, geteuid(), digest, &result));
	assert(result.original_verified && result.ready_published && result.expected_status == 0);
	assert(!close(packet) && !close(directory));
	return 0;
}
