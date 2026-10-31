/* Private-RAM receiver. The production entry fixes all paths and source SHA. */
#ifndef SHIBA_UFS_RECEIVE_CORE_H
#define SHIBA_UFS_RECEIVE_CORE_H

#include <stdint.h>
#include <sys/types.h>

#define IMAGE_RECEIVE_BYTES 67108864U
#define IMAGE_RECEIVE_HEADER 65U
#define IMAGE_RECEIVE_READY "SHIBA_UFS_IMAGE_RECEIVED_V1\n"

struct image_receive_result {
	uint64_t bytes;
	int original_verified, original_published, expected_status;
	int expected_published, ready_published;
	const char *gate;
	unsigned char expected_line[IMAGE_RECEIVE_HEADER], original_sha[32];
};

int image_receive_stream(int input, int output,
			 const unsigned char original_sha[32],
			 struct image_receive_result *result);
int image_receive_at(int directory, int input, uid_t owner,
		     const unsigned char original_sha[32], struct image_receive_result *result);

#endif
