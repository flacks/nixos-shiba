// SPDX-License-Identifier: GPL-2.0-only
/* Host helpers for the kernel storage message classifier. */
#include <endian.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <sys/types.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint16_t __be16;
typedef uint32_t __be32;
#define U16_MAX UINT16_MAX

static u32 get_unaligned_le32(const void *p)
{
	u32 x;
	memcpy(&x, p, sizeof(x));
	return le32toh(x);
}

static u32 get_unaligned_be32(const void *p)
{
	u32 x;
	memcpy(&x, p, sizeof(x));
	return be32toh(x);
}

static u16 get_unaligned_be16(const void *p)
{
	u16 x;
	memcpy(&x, p, sizeof(x));
	return be16toh(x);
}

static bool memchr_inv(const u8 *p, u8 value, size_t len)
{
	while (len--)
		if (*p++ != value)
			return true;
	return false;
}

#include "shiba-storage-message.h"
