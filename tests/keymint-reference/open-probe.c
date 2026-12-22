// SPDX-License-Identifier: GPL-2.0-only
/* Classify synthetic messages against the pinned AOSP wire definitions. */
#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#define __packed __attribute__((packed))
#include "../handheld-storage-kind.h"
#include "shiba-storage-open.h"
#include "storage.h"

#define SAME(a, b) _Static_assert((unsigned)(a) == (unsigned)(b), #a " != " #b)
SAME(SHIBA_OPEN_CREATE, STORAGE_FILE_OPEN_CREATE);
SAME(SHIBA_OPEN_EXCLUSIVE, STORAGE_FILE_OPEN_CREATE_EXCLUSIVE);
SAME(SHIBA_OPEN_TRUNCATE, STORAGE_FILE_OPEN_TRUNCATE);
SAME(SHIBA_OPEN_MASK, STORAGE_FILE_OPEN_MASK);
SAME(SHIBA_OPEN_NOT_FOUND, STORAGE_ERR_NOT_FOUND);
SAME(SHIBA_OPEN_ALTERNATE_SIZE, sizeof(struct storage_msg) + sizeof(struct storage_file_open_req) + sizeof("alternate/0") - 1);
SAME(SHIBA_OPEN_DATA_SIZE, sizeof(struct storage_msg) + sizeof(struct storage_file_open_req) + 1);
SAME(SHIBA_OPEN_MSG_MASK, STORAGE_MSG_FLAG_BATCH | STORAGE_MSG_FLAG_PRE_COMMIT |
     STORAGE_MSG_FLAG_POST_COMMIT | STORAGE_MSG_FLAG_PRE_COMMIT_CHECKPOINT |
     STORAGE_MSG_FLAG_TRANSACT_CHECKPOINT | STORAGE_MSG_FLAG_FS_REPAIRED_ACK |
     STORAGE_MSG_FLAG_STAGE_IF_CHECKPOINT);
SAME(sizeof(struct storage_msg), SHIBA_STORAGE_HEADER);
SAME(sizeof(struct storage_file_open_req), 4);
SAME(offsetof(struct storage_file_open_req, name), 4);

static size_t request(u8 *buf, const char *name, size_t namesize, u32 flags, u32 message)
{
	struct storage_msg hdr = {
		.cmd = htole32(STORAGE_FILE_OPEN), .flags = htole32(message),
		.size = htole32(sizeof(hdr) + 4 + namesize),
	};
	u32 wire = htole32(flags);

	memcpy(buf, &hdr, sizeof(hdr));
	memcpy(buf + sizeof(hdr), &wire, sizeof(wire));
	memcpy(buf + sizeof(hdr) + sizeof(wire), name, namesize);
	return sizeof(hdr) + sizeof(wire) + namesize;
}

static void check(const char *name, size_t size, u32 flags, u32 message,
		  const char *file, const char *mode, unsigned expected_message)
{
	struct shiba_open_info info;
	u8 bytes[128];
	size_t len = request(bytes, name, size, flags, message);

	assert(shiba_open_data_create(bytes, len) ==
	       (size == 1 && name[0] == '0' && flags == STORAGE_FILE_OPEN_CREATE && !message));
	assert(shiba_open_alternate_create(bytes, len) ==
	       (size == 11 && !memcmp(name, "alternate/0", 11) && flags == STORAGE_FILE_OPEN_CREATE && !message));
	shiba_open_decode(bytes, len, &info);
	memset(bytes, 0xee, sizeof(bytes));
	assert(!strcmp(info.file, file) && !strcmp(info.mode, mode));
	assert(info.message_flags == expected_message);
}

int main(void)
{
	static const struct { const char *name, *file; } names[] = {
		{ "0", "data" }, { "alternate/0", "alternate" },
		{ "persist/0", "persist" }, { "persist/nsp", "nsp" },
	};
	static const char *const modes[] = {
		"existing", "create", "exclusive", "create-exclusive",
		"truncate", "create-truncate", "exclusive-truncate", "create-exclusive-truncate",
	};
	static const char *const other[] = {
		"00", "alternate/00", "persist/00", "persist/nsp/0", "../0", "/0",
		"unlisted-object", "persist", "alternate", "0/", "persist/../0",
	};
	struct shiba_open_info info;
	u8 bytes[128];

	for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); i++)
		for (unsigned flags = 0; flags <= STORAGE_FILE_OPEN_MASK; flags++)
			for (unsigned message = 0; message <= SHIBA_OPEN_MSG_MASK; message++)
				check(names[i].name, strlen(names[i].name), flags, message,
				      names[i].file, modes[flags], message);
	for (size_t i = 0; i < sizeof(other) / sizeof(other[0]); i++)
		check(other[i], strlen(other[i]), 1, 0, "other", "create", 0);
	check("0", 2, 1, 0, "other", "create", 0);
	check("alternate/0", 12, 1, 0, "other", "create", 0);
	check("persist/0\0extra", 15, 1, 0, "other", "create", 0);
	check("", 0, 1, 0, "invalid", "invalid", 0);
	check("0", 1, 8, 0, "data", "other", 0);
	check("0", 1, UINT32_MAX, 0, "data", "other", 0);
	check("0", 1, 1, 0x80000000u, "data", "create", SHIBA_OPEN_MSG_OTHER);
	check("0", 1, 1, UINT32_MAX, "data", "create", SHIBA_OPEN_MSG_OTHER);

	for (size_t name = 0; name < sizeof(names) / sizeof(names[0]); name++) {
		size_t full = request(bytes, names[name].name, strlen(names[name].name), 1, 0);

		for (size_t n = 0; n < full; n++) {
			u8 *short_msg = malloc(n ? n : 1);

			assert(short_msg);
			memcpy(short_msg, bytes, n);
			assert(!shiba_open_data_create(short_msg, n));
			assert(!shiba_open_alternate_create(short_msg, n));
			shiba_open_decode(short_msg, n, &info);
			assert(!strcmp(info.file, "invalid") && !strcmp(info.mode, "invalid"));
			free(short_msg);
		}
		for (size_t n = 24; n <= 28; n++) {
			u32 wire = htole32(n);

			memcpy(bytes + 12, &wire, 4);
			assert(!shiba_open_data_create(bytes, n));
			assert(!shiba_open_alternate_create(bytes, n));
			shiba_open_decode(bytes, n, &info);
			assert(!strcmp(info.file, "invalid") && !strcmp(info.mode, "invalid"));
		}
		for (unsigned field = 0; field < 6; field++) {
			size_t n = request(bytes, names[name].name, strlen(names[name].name), 1, 0);
			static const unsigned offsets[] = { 0, 12, 16, 20, 1, 13 };

			bytes[offsets[field]] ^= 1;
			assert(!shiba_open_data_create(bytes, n));
			assert(!shiba_open_alternate_create(bytes, n));
			shiba_open_decode(bytes, n, &info);
			assert(!strcmp(info.file, "invalid") && !strcmp(info.mode, "invalid"));
		}
	}
	puts("Shiba open categories passed 4096 AOSP flag combinations, unknown names and malformed messages");
	return 0;
}
