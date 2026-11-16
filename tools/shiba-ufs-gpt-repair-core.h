/* Offline original-layout repair core. Callbacks must retire synchronously.
 * Current cohort/archive freshness and exclusive producer ownership are external;
 * can_begin is a preflight, not a lock. No physical adapter or grant is supplied.
 */
#ifndef SHIBA_UFS_GPT_REPAIR_CORE_H
#define SHIBA_UFS_GPT_REPAIR_CORE_H

#include "shiba-ufs-gpt-core.h"

#define GPT_REPAIR_TOTAL_BLOCKS 62436352ULL
#define GPT_REPAIR_BACKUP_LBA (GPT_REPAIR_TOTAL_BLOCKS - 5)
#define GPT_REPAIR_TABLE_BYTES 16384U
#define GPT_REPAIR_DECLARED_BYTES (34U * 128U)

enum gpt_repair_role { GPT_REPAIR_PRIMARY = 1, GPT_REPAIR_BACKUP = 2 };
enum gpt_repair_copy { GPT_REPAIR_REFUSE = 0, GPT_REPAIR_ORIGINAL = 1, GPT_REPAIR_CRC_DAMAGE = 2 };

struct gpt_repair_archive {
	const unsigned char *primary;
	size_t primary_bytes;
	const unsigned char *backup;
	size_t backup_bytes;
	unsigned char primary_sha256[32], backup_sha256[32];
};

struct gpt_repair_transport {
	struct gpt_transport io;
	int (*set_repair_grant)(void *, enum gpt_repair_role, int);
};

struct gpt_repair_result {
	struct gpt_result io;
	enum gpt_repair_role role;
	enum gpt_repair_copy primary_state, backup_state;
	int archives_valid, stable_pair, quarantine_required;
};

static inline uint64_t gpt_repair_le(const unsigned char *p, unsigned bytes)
{
	uint64_t value = 0;
	for (unsigned i = 0; i < bytes; i++) value |= (uint64_t)p[i] << (8 * i);
	return value;
}

static inline int gpt_repair_zero(const unsigned char *p, unsigned bytes)
{
	for (unsigned i = 0; i < bytes; i++) if (p[i]) return 0;
	return 1;
}

static inline uint32_t gpt_repair_crc32(const unsigned char *p, unsigned bytes)
{
	uint32_t crc = UINT32_MAX;
	for (unsigned i = 0; i < bytes; i++) {
		crc ^= p[i];
		for (unsigned bit = 0; bit < 8; bit++)
			crc = (crc >> 1) ^ (0xedb88320U & (0U - (crc & 1U)));
	}
	return ~crc;
}

static inline int gpt_repair_header_crc(const unsigned char *h)
{
	unsigned char raw[92];
	memcpy(raw, h, sizeof(raw));
	memset(raw + 16, 0, 4);
	return gpt_repair_crc32(raw, sizeof(raw)) == gpt_repair_le(h + 16, 4);
}

static inline int gpt_repair_header_valid(const unsigned char *h,
					 const unsigned char *table, enum gpt_repair_role role)
{
	return !memcmp(h, "EFI PART", 8) && gpt_repair_le(h + 8, 4) == 0x10000 &&
		gpt_repair_le(h + 12, 4) == 92 && !gpt_repair_le(h + 20, 4) &&
		gpt_repair_le(h + 24, 8) == (role == GPT_REPAIR_PRIMARY ? 1 : GPT_REPAIR_TOTAL_BLOCKS - 1) &&
		gpt_repair_le(h + 32, 8) == (role == GPT_REPAIR_PRIMARY ? GPT_REPAIR_TOTAL_BLOCKS - 1 : 1) &&
		gpt_repair_le(h + 40, 8) == 6 && gpt_repair_le(h + 48, 8) == GPT_REPAIR_TOTAL_BLOCKS - 6 &&
		!gpt_repair_zero(h + 56, 16) &&
		gpt_repair_le(h + 72, 8) == (role == GPT_REPAIR_PRIMARY ? 2 : GPT_REPAIR_BACKUP_LBA) &&
		gpt_repair_le(h + 80, 4) == 34 && gpt_repair_le(h + 84, 4) == 128 &&
		gpt_repair_header_crc(h) &&
		gpt_repair_le(h + 88, 4) == gpt_repair_crc32(table, GPT_REPAIR_DECLARED_BYTES);
}

static inline int gpt_repair_name_valid(const unsigned char *name)
{
	unsigned count = 0;
	int ended = 0;
	for (unsigned i = 0; i < 36; i++) {
		unsigned c = name[2 * i];
		if (name[2 * i + 1]) return 0;
		if (!c) { ended = 1; continue; }
		if (ended || !((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
			(c >= '0' && c <= '9') || c == '_' || c == '-' || c == '.')) return 0;
		count++;
	}
	return count != 0;
}

static inline int gpt_repair_archive_valid(const unsigned char *p, const unsigned char *b)
{
	const unsigned char *pt = p + 8192, *ph = p + 4096, *bh = b + 16384;
	static const unsigned char userdata[72] = {'u',0,'s',0,'e',0,'r',0,'d',0,'a',0,'t',0,'a',0};
	uint64_t prior = 5;
	unsigned protective = 0;
	if (p[510] != 0x55 || p[511] != 0xaa) return 0;
	for (unsigned i = 0; i < 4; i++) {
		const unsigned char *e = p + 446 + i * 16;
		if (e[4] == 0xee) {
			protective++;
			if (gpt_repair_le(e + 8, 4) != 1 || gpt_repair_le(e + 12, 4) != UINT32_MAX) return 0;
		} else if (e[4]) return 0;
	}
	if (protective != 1 || !gpt_repair_header_valid(ph, pt, GPT_REPAIR_PRIMARY) ||
	    !gpt_repair_header_valid(bh, b, GPT_REPAIR_BACKUP) || memcmp(ph + 56, bh + 56, 16) ||
	    memcmp(pt, b, GPT_REPAIR_TABLE_BYTES) ||
	    !gpt_repair_zero(pt + GPT_REPAIR_DECLARED_BYTES, GPT_REPAIR_TABLE_BYTES - GPT_REPAIR_DECLARED_BYTES)) return 0;
	for (unsigned i = 0; i < 34; i++) {
		const unsigned char *e = pt + i * 128;
		uint64_t first = gpt_repair_le(e + 32, 8), last = gpt_repair_le(e + 40, 8);
		if (gpt_repair_zero(e, 16) || gpt_repair_zero(e + 16, 16) || !gpt_repair_name_valid(e + 56) ||
		    first <= prior || first > last || last > GPT_REPAIR_TOTAL_BLOCKS - 6) return 0;
		for (unsigned j = 0; j < i; j++)
			if (!memcmp(e + 16, pt + j * 128 + 16, 16) || !memcmp(e + 56, pt + j * 128 + 56, 72)) return 0;
		if (i == 33 && (first != 2449894 || last != GPT_REPAIR_TOTAL_BLOCKS - 6 || memcmp(e + 56, userdata, 72))) return 0;
		prior = last;
	}
	return 1;
}

/* Called only with complete buffers and an authenticated, validated archive.
 * Header/table components are checked independently. A valid changed component
 * is not made repairable by damage to the other component.
 */
static inline enum gpt_repair_copy gpt_repair_classify(const unsigned char *live,
					 const unsigned char *archive, enum gpt_repair_role role)
{
	unsigned bytes = role == GPT_REPAIR_PRIMARY ? GPT_PRIMARY_BYTES : GPT_BACKUP_BYTES;
	unsigned ho = role == GPT_REPAIR_PRIMARY ? 4096 : 16384;
	unsigned to = role == GPT_REPAIR_PRIMARY ? 8192 : 0;
	const unsigned char *h = live + ho, *a = archive + ho, *table = live + to;
	if (!memcmp(live, archive, bytes)) return GPT_REPAIR_ORIGINAL;
	if (role == GPT_REPAIR_PRIMARY && memcmp(live, archive, 4096)) return GPT_REPAIR_REFUSE;
	for (unsigned i = 0; i < 4096; i++)
		if (!((i >= 16 && i < 20) || (i >= 88 && i < 92)) && h[i] != a[i]) return GPT_REPAIR_REFUSE;
	if (memcmp(table + GPT_REPAIR_DECLARED_BYTES, archive + to + GPT_REPAIR_DECLARED_BYTES,
		   GPT_REPAIR_TABLE_BYTES - GPT_REPAIR_DECLARED_BYTES)) return GPT_REPAIR_REFUSE;
	if (gpt_repair_header_crc(h) && memcmp(h, a, 4096)) return GPT_REPAIR_REFUSE;
	if ((gpt_repair_crc32(table, GPT_REPAIR_DECLARED_BYTES) == gpt_repair_le(h + 88, 4) ||
	     gpt_repair_crc32(table, GPT_REPAIR_DECLARED_BYTES) == gpt_repair_le(a + 88, 4)) &&
	    memcmp(table, archive + to, GPT_REPAIR_TABLE_BYTES)) return GPT_REPAIR_REFUSE;
	return GPT_REPAIR_CRC_DAMAGE;
}

static inline void gpt_repair_transaction(const struct gpt_repair_transport *t,
		 enum gpt_repair_role role, const struct gpt_repair_archive *archive,
		 struct gpt_repair_result *r)
{
	unsigned char *originals = NULL, *live_p = NULL, *live_b = NULL, *buffer = NULL;
	const unsigned char *p, *b, *victim, *survivor;
	unsigned char flush[10] = {0x35};
	uint64_t survivor_lba, table_lba, header_lba;
	unsigned survivor_bytes, table_offset, header_offset;
	const struct gpt_transport *io = t ? &t->io : NULL;
	if (!r) return;
	memset(r, 0, sizeof(*r)); r->role = role;
	r->io.needs_recovery = r->quarantine_required = 1;
	r->io.gate = "repair arguments";
	if (!t || !io->submit || !io->can_begin || !io->stop_requested || !t->set_repair_grant ||
	    (role != GPT_REPAIR_PRIMARY && role != GPT_REPAIR_BACKUP) || !archive || !archive->primary || !archive->backup ||
	    archive->primary_bytes != GPT_PRIMARY_BYTES || archive->backup_bytes != GPT_BACKUP_BYTES) goto out;
	if (gpt_stopped(io)) goto out;
	r->io.gate = "archive authentication";
	originals = malloc(GPT_PRIMARY_BYTES + GPT_BACKUP_BYTES);
	live_p = aligned_alloc(4096, GPT_PRIMARY_BYTES); live_b = aligned_alloc(4096, GPT_BACKUP_BYTES);
	buffer = aligned_alloc(4096, GPT_PRIMARY_BYTES);
	if (!originals || !live_p || !live_b || !buffer) goto out;
	memcpy(originals, archive->primary, GPT_PRIMARY_BYTES);
	memcpy(originals + GPT_PRIMARY_BYTES, archive->backup, GPT_BACKUP_BYTES);
	p = originals; b = originals + GPT_PRIMARY_BYTES;
	if (!gpt_digest_matches(p, GPT_PRIMARY_BYTES, archive->primary_sha256) ||
	    !gpt_digest_matches(b, GPT_BACKUP_BYTES, archive->backup_sha256)) goto out;
	r->io.original_verified = 1; r->io.gate = "archive semantics";
	if (!gpt_repair_archive_valid(p, b)) goto out;
	r->archives_valid = 1; r->io.gate = "before-read preflight";
	if (gpt_stopped(io) || io->can_begin(io->context) != 1 || gpt_stopped(io)) goto out;
	r->io.gate = "stable live pair";
	r->io.read_calls++; if (gpt_data(io, "live primary", 0x88, 0, GPT_PRIMARY_BYTES, live_p)) goto out;
	r->io.read_calls++; if (gpt_data(io, "live backup", 0x88, GPT_REPAIR_BACKUP_LBA, GPT_BACKUP_BYTES, live_b)) goto out;
	if (!gpt_read_compare(io, "stable primary", 0, GPT_PRIMARY_BYTES, buffer, live_p, &r->io) ||
	    !gpt_read_compare(io, "stable backup", GPT_REPAIR_BACKUP_LBA, GPT_BACKUP_BYTES, buffer, live_b, &r->io)) goto out;
	r->stable_pair = 1;
	r->primary_state = gpt_repair_classify(live_p, p, GPT_REPAIR_PRIMARY);
	r->backup_state = gpt_repair_classify(live_b, b, GPT_REPAIR_BACKUP);
	r->io.gate = "explicit survivor role";
	if ((role == GPT_REPAIR_PRIMARY && (r->primary_state != GPT_REPAIR_CRC_DAMAGE || r->backup_state != GPT_REPAIR_ORIGINAL)) ||
	    (role == GPT_REPAIR_BACKUP && (r->backup_state != GPT_REPAIR_CRC_DAMAGE || r->primary_state != GPT_REPAIR_ORIGINAL))) goto out;
	r->io.before_matches = 1; r->io.gate = "before-arm preflight";
	if (gpt_stopped(io) || io->can_begin(io->context) != 1 || gpt_stopped(io)) goto out;
	r->io.gate = "role repair grant"; r->io.grant_attempted = 1;
	if (t->set_repair_grant(io->context, role, 1)) goto out;
	r->io.granted = 1;
	victim = role == GPT_REPAIR_PRIMARY ? p : b;
	survivor = role == GPT_REPAIR_PRIMARY ? b : p;
	survivor_lba = role == GPT_REPAIR_PRIMARY ? GPT_REPAIR_BACKUP_LBA : 0;
	survivor_bytes = role == GPT_REPAIR_PRIMARY ? GPT_BACKUP_BYTES : GPT_PRIMARY_BYTES;
	table_lba = role == GPT_REPAIR_PRIMARY ? 2 : GPT_REPAIR_BACKUP_LBA;
	header_lba = role == GPT_REPAIR_PRIMARY ? 1 : GPT_REPAIR_TOTAL_BLOCKS - 1;
	table_offset = role == GPT_REPAIR_PRIMARY ? 8192 : 0;
	header_offset = role == GPT_REPAIR_PRIMARY ? 4096 : 16384;
	for (unsigned step = 0; step < 5; step++) {
		uint64_t lba = step < 4 ? table_lba + step : header_lba;
		const unsigned char *source = victim + (step < 4 ? table_offset + 4096 * step : header_offset);
		if (gpt_stopped(io)) goto out;
		r->io.gate = "victim block write";
		memcpy(buffer, source, 4096);
		if (gpt_stopped(io)) goto out;
		r->io.write_calls++; if (gpt_data(io, "victim block write", 0x8a, lba, 4096, buffer)) goto out;
		r->io.write_successes++;
		if (gpt_stopped(io)) goto out;
		r->io.gate = "checked repair flush"; r->io.flush_calls++;
		if (io->submit(io->context, "checked repair flush", flush, 10, SG_DXFER_NONE, NULL, 0)) goto out;
		r->io.flush_successes++; r->io.gate = "victim block readback";
		if (!gpt_read_compare(io, "victim block readback", lba, 4096, buffer, source, &r->io)) goto out;
		r->io.gate = "complete survivor readback";
		if (!gpt_read_compare(io, "complete survivor readback", survivor_lba, survivor_bytes, buffer, survivor, &r->io)) goto out;
		r->io.completed_steps++;
	}
	r->io.gate = "final original pair";
	if (!gpt_read_compare(io, "final primary", 0, GPT_PRIMARY_BYTES, buffer, p, &r->io) ||
	    !gpt_read_compare(io, "final backup", GPT_REPAIR_BACKUP_LBA, GPT_BACKUP_BYTES, buffer, b, &r->io)) goto out;
	r->io.final_matches = 1;
out:
	if (r->io.grant_attempted) r->io.grant_closed = !t->set_repair_grant(io->context, role, 0);
	r->io.interrupted = gpt_stopped(io);
	r->io.accepted = r->archives_valid && r->stable_pair && r->io.granted &&
		r->io.completed_steps == 5 && r->io.final_matches && r->io.grant_closed && !r->io.interrupted;
	r->io.needs_recovery = r->quarantine_required = !r->io.accepted;
	if (r->io.accepted) r->io.gate = "repair complete";
	free(buffer); free(live_b); free(live_p); free(originals);
}
#endif
