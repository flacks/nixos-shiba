/* Restore one copy of the original GPT before any userdata recreation or
 * new-root write. The caller binds the archive hashes to the approved
 * interrupted transaction, owns the LUN, and retires callbacks synchronously.
 */
#ifndef SHIBA_UFS_GPT_ROLLBACK_CORE_H
#define SHIBA_UFS_GPT_ROLLBACK_CORE_H

#include "shiba-ufs-gpt-repair-core.h"

#define GPT_ROLLBACK_PAIR_BYTES (GPT_PRIMARY_BYTES + GPT_BACKUP_BYTES)
#define GPT_ROLLBACK_VERIFY ((enum gpt_repair_role)3)
#define GPT_ROLLBACK_MARK_BACKUP ((enum gpt_repair_role)4)
#define GPT_ROLLBACK_MARKER_OFFSET (GPT_REPAIR_DECLARED_BYTES + 56U)

static inline int gpt_rollback_marker_pilot(enum gpt_repair_role role)
{
#ifdef GPT_ROLLBACK_BACKUP_MARKER_PILOT
	return role == GPT_ROLLBACK_MARK_BACKUP;
#else
	(void)role;
	return 0;
#endif
}

struct gpt_rollback_result {
	struct gpt_result io;
	enum gpt_repair_role role;
	int archives_valid, stable_pair, pair_restored, quarantine_required;
};

struct gpt_rollback_extent {
	uint64_t first_lba;
	unsigned int start, size;
	unsigned int table, header;
};

/* The only modified block of either table contains entries 33 through 35. */
static const struct gpt_rollback_extent gpt_rollback_extents[] = {
	{ 0, 0, GPT_PRIMARY_BYTES, 3 * GPT_BLOCK_BYTES, GPT_BLOCK_BYTES },
	{ GPT_REPAIR_BACKUP_LBA, GPT_PRIMARY_BYTES, GPT_BACKUP_BYTES,
	  GPT_BLOCK_BYTES, 4 * GPT_BLOCK_BYTES },
};

enum gpt_rollback_copy {
	GPT_ROLLBACK_UNKNOWN, GPT_ROLLBACK_ORIGINAL, GPT_ROLLBACK_PROPOSED,
	GPT_ROLLBACK_INTERRUPTED, GPT_ROLLBACK_WIDENED_ORIGINAL,
};

static inline int gpt_rollback_authenticate(const struct gpt_repair_archive *archive,
					  unsigned char *pair)
{
	if (!archive || !archive->primary || !archive->backup ||
	    archive->primary_bytes != GPT_PRIMARY_BYTES ||
	    archive->backup_bytes != GPT_BACKUP_BYTES)
		return 0;
	memcpy(pair, archive->primary, GPT_PRIMARY_BYTES);
	memcpy(pair + GPT_PRIMARY_BYTES, archive->backup, GPT_BACKUP_BYTES);
	return gpt_digest_matches(pair, GPT_PRIMARY_BYTES, archive->primary_sha256) &&
		gpt_digest_matches(pair + GPT_PRIMARY_BYTES, GPT_BACKUP_BYTES,
				   archive->backup_sha256);
}

static inline int gpt_rollback_expanded_header(const unsigned char *old,
		const unsigned char *expanded, uint32_t table_crc)
{
	/* Only header CRC, entry count and table CRC change. */
	return !memcmp(old, expanded, 16) &&
		!memcmp(old + 20, expanded + 20, 60) &&
		!memcmp(old + 84, expanded + 84, 4) &&
		!memcmp(old + 92, expanded + 92, GPT_BLOCK_BYTES - 92) &&
		gpt_repair_le(expanded + 80, 4) == 128 &&
		gpt_repair_le(expanded + 88, 4) == table_crc &&
		gpt_repair_header_crc(expanded);
}

static inline int gpt_rollback_expansion_valid(const unsigned char *original,
					      const unsigned char *expanded)
{
	static const unsigned char luks_type[] = {
		0xcb, 0x7c, 0x7d, 0xca, 0xed, 0x63, 0x53, 0x4c,
		0x86, 0x1c, 0x17, 0x42, 0x53, 0x60, 0x59, 0xcc,
	};
	static const unsigned char root_name[72] = {
		'n', 0, 'i', 0, 'x', 0, 'o', 0, 's', 0, '-', 0,
		'r', 0, 'o', 0, 'o', 0, 't', 0,
	};
	const unsigned int table_start = 2 * GPT_BLOCK_BYTES;
	const unsigned int userdata_end = 33 * 128 + 40;
	const unsigned int root_entry = 34 * 128;
	const unsigned int after_root = 35 * 128;
	const unsigned char *old_table = original + table_start;
	const unsigned char *table = expanded + table_start;
	const unsigned char *root = table + root_entry;
	const unsigned char *root_id = root + sizeof(luks_type);
	const unsigned int backup_header = GPT_ROLLBACK_PAIR_BYTES - GPT_BLOCK_BYTES;
	uint32_t crc = gpt_repair_crc32(table, GPT_REPAIR_TABLE_BYTES);

	if (memcmp(original, expanded, GPT_BLOCK_BYTES) ||
	    memcmp(table, expanded + GPT_PRIMARY_BYTES, GPT_REPAIR_TABLE_BYTES) ||
	    !gpt_rollback_expanded_header(original + GPT_BLOCK_BYTES,
					 expanded + GPT_BLOCK_BYTES, crc) ||
	    !gpt_rollback_expanded_header(original + backup_header,
					 expanded + backup_header, crc) ||
	    memcmp(table, old_table, userdata_end) ||
	    memcmp(table + userdata_end + 8, old_table + userdata_end + 8,
		   root_entry - userdata_end - 8) ||
	    memcmp(table + after_root, old_table + after_root,
		   GPT_REPAIR_TABLE_BYTES - after_root) ||
	    gpt_repair_le(table + userdata_end, 8) != 2449894 + 8388608 - 1 ||
	    memcmp(root, luks_type, sizeof(luks_type)) || gpt_repair_zero(root_id, 16) ||
	    gpt_repair_le(root + 32, 8) != 10838528 ||
	    gpt_repair_le(root + 40, 8) != GPT_REPAIR_TOTAL_BLOCKS - 6 ||
	    gpt_repair_le(root + 48, 8) || memcmp(root + 56, root_name, sizeof(root_name)) ||
	    !memcmp(root_id, original + GPT_BLOCK_BYTES + 56, 16))
		return 0;
	for (unsigned int i = 0; i < 34; i++)
		if (!memcmp(root_id, old_table + i * 128 + 16, 16))
			return 0;
	return 1;
}

/* At changed byte positions, the non-original bytes must form one
 * contiguous run from the proposed (or zeroed) block. This includes either
 * direction of a forward tear, and a shorter run after a torn restore.
 */
static inline int gpt_rollback_splice(const unsigned char *live,
		const unsigned char *original, const unsigned char *other)
{
	int began = 0, ended = 0;

	for (unsigned int i = 0; i < GPT_BLOCK_BYTES; i++) {
		if (live[i] == original[i]) {
			if (began && original[i] != other[i])
				ended = 1;
			continue;
		}
		if (ended || live[i] != other[i])
			return 0;
		began = 1;
	}
	return 1;
}

static inline enum gpt_rollback_copy gpt_rollback_classify(
		const struct gpt_rollback_extent *span, const unsigned char *live,
		const unsigned char *old, const unsigned char *expanded)
{
	static const unsigned char zero_block[GPT_BLOCK_BYTES];
	const unsigned int header_end = span->header + GPT_BLOCK_BYTES;
	const unsigned char *old_entries = old + span->table - GPT_BLOCK_BYTES;
	const unsigned char *new_header = expanded + span->header;

	if (!memcmp(live, old, span->size))
		return GPT_ROLLBACK_ORIGINAL;
	if (!memcmp(live, expanded, span->size))
		return GPT_ROLLBACK_PROPOSED;
	/* The writable table block is the second of the four entry-array
	 * blocks. The exact padded original can be a survivor only when
	 * the authenticated expanded header also covers its CRC.
	 */
	if (!memcmp(live + span->header, new_header, GPT_BLOCK_BYTES) &&
	    !memcmp(live, old, span->header) &&
	    !memcmp(live + header_end, old + header_end, span->size - header_end) &&
	    gpt_repair_crc32(old_entries, GPT_REPAIR_TABLE_BYTES) == gpt_repair_le(new_header + 88, 4))
		return GPT_ROLLBACK_WIDENED_ORIGINAL;
	for (unsigned int offset = 0; offset < span->size; offset += GPT_BLOCK_BYTES) {
		if (offset == span->table || offset == span->header) {
			if (!gpt_rollback_splice(live + offset, old + offset, expanded + offset) &&
			    !gpt_rollback_splice(live + offset, old + offset, zero_block))
				return GPT_ROLLBACK_UNKNOWN;
		} else if (memcmp(live + offset, old + offset, GPT_BLOCK_BYTES)) {
			return GPT_ROLLBACK_UNKNOWN;
		}
	}
	return GPT_ROLLBACK_INTERRUPTED;
}

static inline enum gpt_repair_role gpt_rollback_victim(enum gpt_rollback_copy primary,
						     enum gpt_rollback_copy backup)
{
	if (primary == GPT_ROLLBACK_UNKNOWN || backup == GPT_ROLLBACK_UNKNOWN)
		return 0;
	if (primary == GPT_ROLLBACK_ORIGINAL)
		return GPT_REPAIR_BACKUP;
	if (backup == GPT_ROLLBACK_ORIGINAL || backup == GPT_ROLLBACK_PROPOSED ||
	    backup == GPT_ROLLBACK_WIDENED_ORIGINAL)
		return GPT_REPAIR_PRIMARY;
	return primary == GPT_ROLLBACK_PROPOSED || primary == GPT_ROLLBACK_WIDENED_ORIGINAL ?
	       GPT_REPAIR_BACKUP : 0;
}

static inline void gpt_rollback_transaction(const struct gpt_repair_transport *t,
		enum gpt_repair_role role, const struct gpt_repair_archive *original,
		const struct gpt_repair_archive *proposed, struct gpt_rollback_result *r)
{
	static const unsigned char flush[10] = { 0x35 };
	const struct gpt_transport *io = t ? &t->io : NULL;
	const struct gpt_rollback_extent *victim, *peer;
	unsigned char *archives = NULL, *live = NULL, *buffer = NULL;
	unsigned char *marked_backup = NULL;
	const unsigned char *old, *expanded, *restore, *survivor;
	enum gpt_rollback_copy state[2];
	unsigned int offsets[2];
	const int verify = role == GPT_ROLLBACK_VERIFY;
	const int marker = gpt_rollback_marker_pilot(role);
	const enum gpt_repair_role write_role = marker ? GPT_REPAIR_BACKUP : role;
	const unsigned int steps = marker ? 1 : 2;
	int original_pair = 0;

	if (!r)
		return;
	memset(r, 0, sizeof(*r));
	r->role = role;
	r->quarantine_required = r->io.needs_recovery = 1;
	r->io.gate = "rollback arguments";
	if (!t || !io->submit || !io->can_begin || !io->stop_requested || gpt_stopped(io))
		goto out;
	if (verify ? t->set_repair_grant != NULL :
	    (!t->set_repair_grant || (write_role != GPT_REPAIR_PRIMARY && write_role != GPT_REPAIR_BACKUP)))
		goto out;
	r->io.gate = "archive authentication";
	archives = malloc(2 * GPT_ROLLBACK_PAIR_BYTES);
	live = aligned_alloc(GPT_BLOCK_BYTES, GPT_ROLLBACK_PAIR_BYTES);
	buffer = aligned_alloc(GPT_BLOCK_BYTES, GPT_PRIMARY_BYTES);
	if (!archives || !live || !buffer)
		goto out;
	old = archives;
	expanded = archives + GPT_ROLLBACK_PAIR_BYTES;
	if (!gpt_rollback_authenticate(original, archives) ||
	    !gpt_rollback_authenticate(proposed, archives + GPT_ROLLBACK_PAIR_BYTES))
		goto out;
	r->io.original_verified = 1;
	r->io.gate = "archive semantics";
	if (!gpt_repair_archive_valid(old, old + GPT_PRIMARY_BYTES) ||
	    !gpt_rollback_expansion_valid(old, expanded))
		goto out;
	r->archives_valid = 1;

	r->io.gate = "before-read preflight";
	if (gpt_stopped(io) || io->can_begin(io->context) != 1 || gpt_stopped(io))
		goto out;
	r->io.gate = "stable live pair";
	for (unsigned int i = 0; i < 2; i++) {
		const struct gpt_rollback_extent *span = &gpt_rollback_extents[i];
		r->io.read_calls++;
		if (gpt_data(io, "live GPT copy", 0x88, span->first_lba, span->size, live + span->start))
			goto out;
	}
	for (unsigned int i = 0; i < 2; i++) {
		const struct gpt_rollback_extent *span = &gpt_rollback_extents[i];
		if (!gpt_read_compare(io, "stable GPT copy", span->first_lba, span->size,
				      buffer, live + span->start, &r->io))
			goto out;
		state[i] = gpt_rollback_classify(span, live + span->start, old + span->start,
						 expanded + span->start);
	}
	r->stable_pair = 1;
	if (marker && (state[0] != GPT_ROLLBACK_ORIGINAL || state[1] != GPT_ROLLBACK_ORIGINAL)) {
		r->io.gate = "intact originals required for backup marker";
		goto out;
	}
	if (!marker && state[0] == GPT_ROLLBACK_ORIGINAL && state[1] == GPT_ROLLBACK_ORIGINAL) {
		r->io.before_matches = r->io.final_matches = original_pair = 1;
		goto out;
	}
	if (verify) {
		r->io.gate = "original pair required";
		goto out;
	}
	r->io.gate = "known survivor and explicit role";
	if (!marker && role != gpt_rollback_victim(state[0], state[1]))
		goto out;
	r->io.before_matches = 1;
	victim = &gpt_rollback_extents[write_role == GPT_REPAIR_BACKUP];
	peer = &gpt_rollback_extents[write_role == GPT_REPAIR_PRIMARY];
	restore = old + victim->start;
	survivor = live + peer->start;
	offsets[0] = victim->table;
	offsets[1] = victim->header;
	if (marker) {
		r->io.gate = "fixed backup name byte";
		/* Entry 35 remains unused. Its type, extents and both headers
		 * stay original. The marker is one byte from the proposal. */
		if (restore[GPT_ROLLBACK_MARKER_OFFSET] ||
		    expanded[victim->start + GPT_ROLLBACK_MARKER_OFFSET] != 'n')
			goto out;
		marked_backup = malloc(victim->size);
		if (!marked_backup)
			goto out;
		memcpy(marked_backup, restore, victim->size);
		marked_backup[GPT_ROLLBACK_MARKER_OFFSET] = 'n';
		restore = marked_backup;
	}

	r->io.gate = "before-arm preflight";
	if (gpt_stopped(io) || io->can_begin(io->context) != 1 || gpt_stopped(io))
		goto out;
	r->io.gate = "role rollback grant";
	r->io.grant_attempted = 1;
	if (t->set_repair_grant(io->context, write_role, 1))
		goto out;
	r->io.granted = 1;
	for (unsigned int step = 0; step < steps; step++) {
		uint64_t lba = victim->first_lba + offsets[step] / GPT_BLOCK_BYTES;
		const unsigned char *source = restore + offsets[step];
		r->io.gate = marker ? "backup marker write" : "original block write";
		memcpy(buffer, source, GPT_BLOCK_BYTES);
		if (gpt_stopped(io))
			goto out;
		r->io.write_calls++;
		if (gpt_data(io, r->io.gate, 0x8a, lba, GPT_BLOCK_BYTES, buffer))
			goto out;
		r->io.write_successes++;
		if (gpt_stopped(io))
			goto out;
		r->io.gate = "checked whole-LUN flush";
		r->io.flush_calls++;
		if (io->submit(io->context, "checked whole-LUN flush", flush, sizeof(flush),
			       SG_DXFER_NONE, NULL, 0))
			goto out;
		r->io.flush_successes++;
		r->io.gate = "written block and peer readback";
		if (!gpt_read_compare(io, "written block", lba, GPT_BLOCK_BYTES, buffer, source, &r->io) ||
		    !gpt_read_compare(io, "untouched peer", peer->first_lba, peer->size,
				      buffer, survivor, &r->io))
			goto out;
		r->io.completed_steps++;
	}
	r->io.gate = "complete copy readbacks";
	if (!gpt_read_compare(io, "final restored copy", victim->first_lba, victim->size,
			      buffer, restore, &r->io) ||
	    !gpt_read_compare(io, "final untouched peer", peer->first_lba, peer->size,
			      buffer, survivor, &r->io))
		goto out;
	r->io.final_matches = 1;
	original_pair = !marker && !memcmp(survivor, old + peer->start, peer->size);
out:
	if (r->io.grant_attempted)
		r->io.grant_closed = !t->set_repair_grant(io->context, write_role, 0);
	r->io.interrupted = gpt_stopped(io);
	r->io.accepted = r->io.final_matches && !r->io.interrupted &&
		(r->io.grant_attempted ? (r->io.granted && r->io.completed_steps == steps &&
					 r->io.grant_closed) : original_pair);
	r->pair_restored = r->io.accepted && original_pair;
	r->io.needs_recovery = !r->pair_restored;
	if (r->io.accepted && marker)
		r->io.gate = "backup marker verified";
	else if (r->io.accepted)
		r->io.gate = r->pair_restored ? "original pair verified" : "one copy restored";
	free(marked_backup);
	free(buffer);
	free(live);
	free(archives);
}
#endif
