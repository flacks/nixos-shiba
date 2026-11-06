/* Original GPT rewrites only. Every transport callback must retire synchronously. */
#ifndef SHIBA_UFS_GPT_CORE_H
#define SHIBA_UFS_GPT_CORE_H

#include <openssl/evp.h>
#include <scsi/sg.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define GPT_PRIMARY_BYTES 24576U
#define GPT_BACKUP_BYTES 20480U
#define GPT_BLOCK_BYTES 4096U

struct gpt_transport {
	int (*submit)(void *, const char *, const unsigned char *, unsigned int,
		      int, void *, unsigned int);
	int (*can_begin)(void *);
	int (*set_grant)(void *, int);
	int (*stop_requested)(void *);
	void *context;
};

struct gpt_result {
	const char *gate;
	unsigned int read_calls, write_calls, write_successes, flush_calls;
	unsigned int flush_successes, completed_steps;
	int original_verified, before_matches, grant_attempted, granted;
	int final_matches, grant_closed, interrupted, needs_recovery, accepted;
};

static inline int gpt_stopped(const struct gpt_transport *t)
{
	return t && t->stop_requested && t->stop_requested(t->context);
}

static inline int gpt_digest_matches(const unsigned char *raw, unsigned bytes,
				     const unsigned char expected[32])
{
	unsigned char digest[EVP_MAX_MD_SIZE];
	unsigned int length = 0;

	return EVP_Digest(raw, bytes, digest, &length, EVP_sha256(), NULL) == 1 &&
		length == 32 && !memcmp(digest, expected, 32);
}

static inline int gpt_data(const struct gpt_transport *t, const char *phase,
			   unsigned char opcode, uint64_t lba,
			   unsigned int bytes, void *buffer)
{
	unsigned char cdb[16] = {0};
	unsigned int i, blocks = bytes / GPT_BLOCK_BYTES;

	cdb[0] = opcode;
	for (i = 0; i < 8; i++) cdb[9 - i] = (unsigned char)(lba >> (i * 8));
	for (i = 0; i < 4; i++) cdb[13 - i] = (unsigned char)(blocks >> (i * 8));
	if (gpt_stopped(t)) return -1;
	return t->submit(t->context, phase, cdb, sizeof(cdb),
		opcode == 0x88 ? SG_DXFER_FROM_DEV : SG_DXFER_TO_DEV, buffer, bytes);
}

static inline int gpt_read_compare(const struct gpt_transport *t, const char *phase,
				   uint64_t lba, unsigned int bytes, void *buffer,
				   const unsigned char *expected, struct gpt_result *r)
{
	if (gpt_stopped(t)) return 0;
	r->read_calls++;
	return !gpt_data(t, phase, 0x88, lba, bytes, buffer) && !memcmp(buffer, expected, bytes);
}

static inline void gpt_transaction(const struct gpt_transport *t,
				   const unsigned char *primary,
				   const unsigned char *backup,
				   const unsigned char expected_primary[32],
				   const unsigned char expected_backup[32],
				   struct gpt_result *r)
{
	static const uint64_t lbas[4] = {62436348, 62436351, 3, 1};
	static const unsigned int offsets[4] = {4096, 16384, 12288, 4096};
	unsigned char flush[10] = {0x35};
	unsigned char *originals = NULL, *buffer = NULL;
	const unsigned char *p, *b;
	unsigned int step, repeat;

	if (!r) return;
	memset(r, 0, sizeof(*r));
	r->gate = "transport";
	if (!t || !t->submit || !t->can_begin || !t->set_grant || !t->stop_requested ||
	    !primary || !backup || !expected_primary || !expected_backup) goto out;
	if (gpt_stopped(t)) goto out;
	r->gate = "original authentication";
	originals = malloc(GPT_PRIMARY_BYTES + GPT_BACKUP_BYTES);
	buffer = aligned_alloc(GPT_BLOCK_BYTES, GPT_PRIMARY_BYTES);
	if (!originals || !buffer) goto out;
	memcpy(originals, primary, GPT_PRIMARY_BYTES);
	memcpy(originals + GPT_PRIMARY_BYTES, backup, GPT_BACKUP_BYTES);
	p = originals;
	b = originals + GPT_PRIMARY_BYTES;
	if (!gpt_digest_matches(p, GPT_PRIMARY_BYTES, expected_primary) ||
	    !gpt_digest_matches(b, GPT_BACKUP_BYTES, expected_backup)) goto out;
	r->original_verified = 1;
	r->gate = "before-read preflight";
	if (gpt_stopped(t) || t->can_begin(t->context) != 1) goto out;
	r->gate = "fresh original pair";
	for (repeat = 0; repeat < 2; repeat++) {
		if (!gpt_read_compare(t, "original primary", 0, GPT_PRIMARY_BYTES, buffer, p, r) ||
		    !gpt_read_compare(t, "original backup", 62436347, GPT_BACKUP_BYTES, buffer, b, r)) goto out;
	}
	r->before_matches = 1;
	r->gate = "before-grant preflight";
	if (gpt_stopped(t) || t->can_begin(t->context) != 1 || gpt_stopped(t)) goto out;
	r->gate = "grant";
	r->grant_attempted = 1;
	if (t->set_grant(t->context, 1)) goto out;
	r->granted = 1;
	for (step = 0; step < 4; step++) {
		const unsigned char *source = (step < 2 ? b : p) + offsets[step];
		if (gpt_stopped(t)) goto out;
		r->gate = "original block write";
		memcpy(buffer, source, GPT_BLOCK_BYTES);
		if (gpt_stopped(t)) goto out;
		r->write_calls++;
		if (gpt_data(t, "original block write", 0x8a, lbas[step], GPT_BLOCK_BYTES, buffer)) goto out;
		r->write_successes++;
		if (gpt_stopped(t)) goto out;
		r->gate = "checked whole-LUN flush";
		r->flush_calls++;
		if (t->submit(t->context, "checked whole-LUN flush", flush, sizeof(flush), SG_DXFER_NONE, NULL, 0)) goto out;
		r->flush_successes++;
		r->gate = "written block readback";
		if (!gpt_read_compare(t, "written block readback", lbas[step], GPT_BLOCK_BYTES, buffer, source, r)) goto out;
		r->gate = "untouched copy readback";
		if (!gpt_read_compare(t, "untouched copy readback", step < 2 ? 0 : 62436347,
			step < 2 ? GPT_PRIMARY_BYTES : GPT_BACKUP_BYTES, buffer, step < 2 ? p : b, r)) goto out;
		r->completed_steps++;
	}
	r->gate = "final original pair";
	if (!gpt_read_compare(t, "final primary", 0, GPT_PRIMARY_BYTES, buffer, p, r) ||
	    !gpt_read_compare(t, "final backup", 62436347, GPT_BACKUP_BYTES, buffer, b, r)) goto out;
	r->final_matches = 1;
out:
	/* Even an arm error can follow an accepted request with failed readback.
	 * Disable after synchronous retirement, without further device commands.
	 */
	if (r->grant_attempted) r->grant_closed = !t->set_grant(t->context, 0);
	r->interrupted = gpt_stopped(t);
	r->accepted = r->original_verified && r->before_matches && r->granted &&
		r->completed_steps == 4 && r->final_matches && r->grant_closed && !r->interrupted;
	r->needs_recovery = (r->write_calls && !r->accepted) || (r->grant_attempted && !r->grant_closed);
	if (r->accepted) r->gate = "complete";
	free(buffer);
	free(originals);
}

#endif
