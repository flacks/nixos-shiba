// SPDX-License-Identifier: GPL-2.0-only
/* Header-only metadata against the pinned AOSP storage protocol. */
#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#define __packed __attribute__((packed))
#include "../handheld-storage-kind.h"
#include "shiba-storage-command.h"
#include "storage.h"

_Static_assert(sizeof(struct storage_msg) == SHIBA_STORAGE_HEADER, "header size");
_Static_assert((STORAGE_MSG_FLAG_BATCH | STORAGE_MSG_FLAG_PRE_COMMIT |
	STORAGE_MSG_FLAG_POST_COMMIT | STORAGE_MSG_FLAG_PRE_COMMIT_CHECKPOINT |
	STORAGE_MSG_FLAG_TRANSACT_CHECKPOINT | STORAGE_MSG_FLAG_FS_REPAIRED_ACK |
	STORAGE_MSG_FLAG_STAGE_IF_CHECKPOINT) == 127, "known flags");

static void check(u32 command, const char *name, u32 flags, size_t len)
{
	struct storage_msg header = {
		.cmd = htole32(command), .flags = htole32(flags), .size = htole32(len),
	};
	struct shiba_command_info info;
	u8 *bytes = malloc(len);

	assert(bytes && len >= sizeof(header));
	memset(bytes, 0xa5, len);
	memcpy(bytes, &header, sizeof(header));
	assert(shiba_command_ready(bytes, len) ==
	       (command == STORAGE_READY_FOR_CLIENTS && len == sizeof(header) && !flags));
	shiba_command_decode(bytes, len, &info);
	memset(bytes, 0xee, len);
	free(bytes);
	assert(!strcmp(info.name, name) && info.bytes == len);
	assert(info.flags == (flags > 127 ? 128 : flags));
}

static void invalid(const u8 *bytes, size_t len)
{
	struct shiba_command_info info = { "stale", 99, 99 };

	assert(!shiba_command_ready(bytes, len));
	shiba_command_decode(bytes, len, &info);
	assert(!strcmp(info.name, "invalid") && !info.bytes && !info.flags);
}

int main(void)
{
	static const struct { u32 command; const char *name; } commands[] = {
		{ STORAGE_FILE_DELETE, "file-delete" }, { STORAGE_FILE_OPEN, "file-open" },
		{ STORAGE_FILE_CLOSE, "file-close" }, { STORAGE_FILE_READ, "file-read" },
		{ STORAGE_FILE_WRITE, "file-write" }, { STORAGE_FILE_GET_SIZE, "file-get-size" },
		{ STORAGE_FILE_SET_SIZE, "file-set-size" }, { STORAGE_RPMB_SEND, "rpmb" },
		{ STORAGE_END_TRANSACTION, "end-transaction" }, { STORAGE_FILE_MOVE, "file-move" },
		{ STORAGE_FILE_LIST, "file-list" }, { STORAGE_FILE_GET_MAX_SIZE, "file-get-max-size" },
		{ STORAGE_CHECKPOINTING_STATE, "checkpointing-state" },
		{ STORAGE_READY_FOR_CLIENTS, "ready-for-clients" },
	};
	static const u32 flags[] = { 0, 1, 7, 127, 128, UINT32_MAX };
	static const size_t sizes[] = { SHIBA_STORAGE_HEADER, SHIBA_STORAGE_HEADER + 17, U16_MAX };
	struct storage_msg header = {
		.cmd = htole32(STORAGE_READY_FOR_CLIENTS), .size = htole32(sizeof(header)),
	};

	for (size_t cmd = 0; cmd < sizeof(commands) / sizeof(commands[0]); cmd++)
		for (size_t flag = 0; flag < sizeof(flags) / sizeof(flags[0]); flag++)
			for (size_t size = 0; size < sizeof(sizes) / sizeof(sizes[0]); size++)
				check(commands[cmd].command, commands[cmd].name, flags[flag], sizes[size]);
	check(0, "other", 0, sizeof(header));
	check(28, "other", 127, sizeof(header));
	check(0xfeedbeee, "other", UINT32_MAX, sizeof(header));
	for (size_t n = 0; n < sizeof(header); n++) {
		u8 *short_msg = malloc(n ? n : 1);

		assert(short_msg);
		memcpy(short_msg, &header, n);
		invalid(short_msg, n);
		free(short_msg);
	}
	for (unsigned field = 0; field < 5; field++) {
		struct storage_msg bad = header;

		switch (field) {
		case 0: bad.cmd |= htole32(STORAGE_RESP_BIT); break;
		case 1: bad.size = htole32(sizeof(bad) - 1); break;
		case 2: bad.size = htole32(sizeof(bad) + 1); break;
		case 3: bad.result = htole32(1); break;
		case 4: bad.__reserved = htole32(1); break;
		}
		invalid((const u8 *)&bad, sizeof(bad));
	}
	u8 *large = calloc(1, U16_MAX + 1u);

	assert(large);
	header.size = htole32(U16_MAX + 1u);
	memcpy(large, &header, sizeof(header));
	invalid(large, U16_MAX + 1u);
	free(large);
	puts("Trusty command metadata passed 14 AOSP commands, opaque payloads, unknown values and malformed headers");
	return 0;
}
