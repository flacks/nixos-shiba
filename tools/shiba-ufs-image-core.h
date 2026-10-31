/* Fixed whole-boot_a restoration; each transport call must retire synchronously. */
#ifndef SHIBA_UFS_IMAGE_CORE_H
#define SHIBA_UFS_IMAGE_CORE_H

#include <openssl/evp.h>
#include <scsi/sg.h>
#include <stdlib.h>
#include <string.h>

#define IMAGE_RESTORE_BYTES 67108864U
#define IMAGE_RESTORE_CHUNK 65536U
#define IMAGE_RESTORE_CHUNKS 1024U
#define IMAGE_RESTORE_LBA 153478U

struct image_restore_transport {
	int (*submit)(void *, const char *, const unsigned char *, unsigned int,
		      int, void *, unsigned int);
	int (*can_begin)(void *);
	int (*stop_requested)(void *);
	void *context;
};

struct image_restore_result {
	int original_verified, before_read_ok, before_matches, persistence_proven;
	unsigned int write_commands, write_successes;
	int flush_ok, after_read_ok, after_matches, restored, interrupted, accepted;
	unsigned char before_sha[32], after_sha[32];
};

static int image_restore_stopped(const struct image_restore_transport *t)
{
	return t && t->stop_requested && t->stop_requested(t->context);
}

static int image_restore_data(const struct image_restore_transport *t,
			      const char *phase, unsigned char opcode,
			      unsigned int index, void *buffer)
{
	unsigned char cdb[16] = {0};
	unsigned long long lba = IMAGE_RESTORE_LBA + index * 16ULL;
	unsigned int i;

	cdb[0] = opcode;
	for (i = 0; i < 8; i++)
		cdb[9 - i] = (unsigned char)(lba >> (i * 8));
	cdb[13] = 16; /* Exactly 16 native 4096-byte blocks. */
	return !t->submit(t->context, phase, cdb, sizeof(cdb),
			 opcode == 0x88 ? SG_DXFER_FROM_DEV : SG_DXFER_TO_DEV,
			 buffer, IMAGE_RESTORE_CHUNK);
}

static int image_restore_read_hash(const struct image_restore_transport *t,
				   const char *phase, void *buffer,
				   unsigned char digest[32], int cancellable)
{
	EVP_MD_CTX *ctx = EVP_MD_CTX_new();
	unsigned int i, length = 0;
	int ok = 0;

	memset(digest, 0, 32);
	if (!ctx || EVP_DigestInit_ex(ctx, EVP_sha256(), NULL) != 1)
		goto out;
	for (i = 0; i < IMAGE_RESTORE_CHUNKS; i++) {
		if ((cancellable && image_restore_stopped(t)) ||
		    !image_restore_data(t, phase, 0x88, i, buffer) ||
		    EVP_DigestUpdate(ctx, buffer, IMAGE_RESTORE_CHUNK) != 1)
			goto out;
	}
	ok = EVP_DigestFinal_ex(ctx, digest, &length) == 1 && length == 32;
out:
	EVP_MD_CTX_free(ctx);
	if (!ok)
		memset(digest, 0, 32);
	return ok;
}

/* expected_original is a source-pinned constant in the production caller.
 * A missing/mismatched expected_before loses persistence proof but must not
 * prevent restoring a valid original after the separate filesystem kernel.
 */
static void image_restore_transaction(const struct image_restore_transport *t,
				       const unsigned char *original,
				       const unsigned char expected_original[32],
				       const unsigned char *expected_before,
				       struct image_restore_result *r)
{
	unsigned char digest[EVP_MAX_MD_SIZE], flush[10] = {0x35};
	unsigned int i, length = 0;
	void *buffer = NULL;

	memset(r, 0, sizeof(*r));
	if (!t || !t->submit || !t->can_begin || !original || !expected_original)
		goto out;
	if (image_restore_stopped(t))
		goto out;
	if (EVP_Digest(original, IMAGE_RESTORE_BYTES, digest, &length,
		       EVP_sha256(), NULL) != 1 || length != 32 ||
	    memcmp(digest, expected_original, 32))
		goto out;
	r->original_verified = 1;
	buffer = aligned_alloc(4096, IMAGE_RESTORE_CHUNK);
	if (!buffer || image_restore_stopped(t) || !t->can_begin(t->context) ||
	    image_restore_stopped(t))
		goto out;
	r->before_read_ok = image_restore_read_hash(t, "before-read", buffer,
						    r->before_sha, 1);
	r->before_matches = r->before_read_ok && expected_before &&
		!memcmp(r->before_sha, expected_before, 32);
	r->persistence_proven = r->before_matches;
	if (image_restore_stopped(t) || !t->can_begin(t->context) ||
	    image_restore_stopped(t))
		goto out;
	/* Once a write is attempted, finish this one restoration stream even on
	 * cancellation or a retired command error. No retry or competing producer.
	 */
	for (i = 0; i < IMAGE_RESTORE_CHUNKS; i++) {
		/* Reuse the aligned buffer already exercised by raw reads. Do not
		 * depend on the scatter layout of each slice of the backup.
		 */
		memcpy(buffer, original + i * IMAGE_RESTORE_CHUNK, IMAGE_RESTORE_CHUNK);
		if (!i && image_restore_stopped(t))
			goto out;
		r->write_commands++;
		r->write_successes += image_restore_data(t, "restore-write", 0x8a, i,
			buffer);
	}
	r->flush_ok = !t->submit(t->context, "restore-flush", flush, sizeof(flush),
				SG_DXFER_NONE, NULL, 0);
	r->after_read_ok = image_restore_read_hash(t, "after-read", buffer,
						   r->after_sha, 0);
	r->after_matches = r->after_read_ok && !memcmp(r->after_sha, expected_original, 32);
	r->restored = r->write_successes == IMAGE_RESTORE_CHUNKS && r->flush_ok &&
		r->after_matches;
out:
	r->interrupted = image_restore_stopped(t);
	r->accepted = r->persistence_proven && r->restored && !r->interrupted;
	free(buffer);
}

#endif
