/* Checked GPT expansion over a synchronous transport. The caller owns
 * the LUN and holds Android boot quarantine before and after this transaction.
 */
#ifndef SHIBA_UFS_GPT_FORWARD_CORE_H
#define SHIBA_UFS_GPT_FORWARD_CORE_H

#include "shiba-ufs-gpt-rollback-core.h"

static inline int gpt_forward_pair_matches(const struct gpt_transport *t,
		const unsigned char *expected, void *buffer, struct gpt_result *r)
{
	for (unsigned int i = 0; i < 2; i++) {
		const struct gpt_rollback_extent *span = &gpt_rollback_extents[i];

		if (!gpt_read_compare(t, r->gate, span->first_lba, span->size,
				      buffer, expected + span->start, r))
			return 0;
	}
	return 1;
}

static inline void gpt_forward_transaction(const struct gpt_transport *t,
		const struct gpt_repair_archive *original,
		const struct gpt_repair_archive *proposal, struct gpt_result *r)
{
	static const unsigned char flush[10] = { 0x35 };
	static const struct {
		enum gpt_repair_role role;
		int header;
	} sequence[] = {
		{ GPT_REPAIR_BACKUP, 1 }, { GPT_REPAIR_PRIMARY, 1 },
		{ GPT_REPAIR_BACKUP, 0 }, { GPT_REPAIR_PRIMARY, 0 },
	};
	const unsigned int steps = sizeof(sequence) / sizeof(sequence[0]);
	unsigned char *archives = NULL, *buffer = NULL, *expected;
	const unsigned char *old, *next;

	if (!r)
		return;
	memset(r, 0, sizeof(*r));
	r->gate = "forward transport";
	if (!t || !t->submit || !t->can_begin || !t->set_grant ||
	    !t->stop_requested || gpt_stopped(t))
		goto out;
	r->gate = "archive authentication";
	archives = malloc(3 * GPT_ROLLBACK_PAIR_BYTES);
	buffer = aligned_alloc(GPT_BLOCK_BYTES, GPT_PRIMARY_BYTES);
	if (!archives || !buffer ||
	    !gpt_rollback_authenticate(original, archives) ||
	    !gpt_rollback_authenticate(proposal, archives + GPT_ROLLBACK_PAIR_BYTES))
		goto out;
	r->original_verified = 1;
	old = archives;
	next = archives + GPT_ROLLBACK_PAIR_BYTES;
	expected = archives + 2 * GPT_ROLLBACK_PAIR_BYTES;

	r->gate = "archive semantics";
	if (!gpt_repair_archive_valid(old, old + GPT_PRIMARY_BYTES) ||
	    !gpt_rollback_expansion_valid(old, next))
		goto out;
	r->gate = "shared padded table CRC";
	if (gpt_repair_crc32(old + 2 * GPT_BLOCK_BYTES, GPT_REPAIR_TABLE_BYTES) !=
	    gpt_repair_le(next + GPT_BLOCK_BYTES + 88, 4))
		goto out;
	memcpy(expected, old, GPT_ROLLBACK_PAIR_BYTES);

	r->gate = "before-read preflight";
	if (gpt_stopped(t) || t->can_begin(t->context) != 1 || gpt_stopped(t))
		goto out;
	r->gate = "fresh original pair";
	for (unsigned int repeat = 0; repeat < 2; repeat++)
		if (!gpt_forward_pair_matches(t, expected, buffer, r))
			goto out;
	r->before_matches = 1;
	r->gate = "before-grant preflight";
	if (gpt_stopped(t) || t->can_begin(t->context) != 1 || gpt_stopped(t))
		goto out;

	r->gate = "forward grant";
	r->grant_attempted = 1;
	if (t->set_grant(t->context, 1))
		goto out;
	r->granted = 1;
	for (unsigned int i = 0; i < steps; i++) {
		const struct gpt_rollback_extent *span =
			&gpt_rollback_extents[sequence[i].role == GPT_REPAIR_BACKUP];
		unsigned int offset = sequence[i].header ? span->header : span->table;
		uint64_t lba = span->first_lba + offset / GPT_BLOCK_BYTES;
		const unsigned char *source = next + span->start + offset;

		r->gate = "proposed block write";
		memcpy(buffer, source, GPT_BLOCK_BYTES);
		if (gpt_stopped(t))
			goto out;
		r->write_calls++;
		if (gpt_data(t, r->gate, 0x8a, lba, GPT_BLOCK_BYTES, buffer))
			goto out;
		r->write_successes++;
		if (gpt_stopped(t))
			goto out;
		r->gate = "checked whole-LUN flush";
		r->flush_calls++;
		if (t->submit(t->context, r->gate, flush, sizeof(flush), SG_DXFER_NONE, NULL, 0))
			goto out;
		r->flush_successes++;
		r->gate = "completed GPT pair readback";
		memcpy(expected + span->start + offset, source, GPT_BLOCK_BYTES);
		if (!gpt_forward_pair_matches(t, expected, buffer, r))
			goto out;
		r->completed_steps++;
	}
	r->gate = "final proposed pair";
	r->final_matches = !memcmp(expected, next, GPT_ROLLBACK_PAIR_BYTES);
out:
	if (r->grant_attempted)
		r->grant_closed = !t->set_grant(t->context, 0);
	r->interrupted = gpt_stopped(t);
	r->accepted = r->final_matches && r->granted && r->grant_closed &&
		r->completed_steps == steps && !r->interrupted;
	r->needs_recovery = (r->write_calls && !r->accepted) ||
		(r->grant_attempted && !r->grant_closed);
	if (r->accepted)
		r->gate = "proposed pair verified";
	free(buffer);
	free(archives);
}
#endif
