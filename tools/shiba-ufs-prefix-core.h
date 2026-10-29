/* Shared bounded restoration engine; every backend submit must retire synchronously. */
#ifndef SHIBA_UFS_PREFIX_CORE_H
#define SHIBA_UFS_PREFIX_CORE_H
/* One synchronous producer for the separately approved boot_a prefix test. */
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <scsi/sg.h>

#define PREFIX_BYTES 65536U
#define PREFIX_LBA 153478U

static volatile sig_atomic_t abort_requested;

struct prefix_transport {
	int (*submit)(void *, const char *, const unsigned char *, unsigned int,
		      int, void *, unsigned int);
	void *context;
	int (*can_begin)(void *);
};

struct prefix_result {
	int original_matches, write_attempted;
	int pattern_written, pattern_flushed, pattern_matches;
	int restore_written, restore_flushed, restore_matches;
	int interrupted, accepted;
};

static int prefix_completion_ok(int rc, const sg_io_hdr_t *h)
{
	return rc == 0 && h->status == 0 && h->masked_status == 0 &&
		h->msg_status == 0 && h->host_status == 0 && h->driver_status == 0 &&
		h->info == 0 && h->resid == 0 && h->sb_len_wr == 0;
}

static void prefix_prepare_io(sg_io_hdr_t *h, const unsigned char *cdb,
			      unsigned int cdb_len, int direction, void *buffer,
			      unsigned int bytes, unsigned char *sense,
			      unsigned int sense_bytes)
{
	memset(h, 0, sizeof(*h));
	memset(sense, 0, sense_bytes);
	h->interface_id = 'S';
	h->cmdp = (unsigned char *)cdb;
	h->cmd_len = (unsigned char)cdb_len;
	h->dxfer_direction = direction;
	h->dxferp = buffer;
	h->dxfer_len = bytes;
	h->sbp = sense;
	h->mx_sb_len = (unsigned char)sense_bytes;
	h->timeout = 10000;
}

static int prefix_command(const struct prefix_transport *t, const char *phase,
			  unsigned char opcode, void *buffer)
{
	unsigned char cdb[16] = {0};
	unsigned int i;
	unsigned long long lba = PREFIX_LBA;
	int direction = SG_DXFER_NONE;
	unsigned int length = 10, bytes = 0;

	cdb[0] = opcode;
	if (opcode != 0x35) {
		length = 16;
		bytes = PREFIX_BYTES;
		direction = opcode == 0x88 ? SG_DXFER_FROM_DEV : SG_DXFER_TO_DEV;
		for (i = 0; i < 8; i++) cdb[9 - i] = (unsigned char)(lba >> (i * 8));
		cdb[13] = 16;
	}
	return t->submit(t->context, phase, cdb, length, direction, buffer, bytes);
}

static void prefix_transaction(const struct prefix_transport *t,
			       const unsigned char original[PREFIX_BYTES],
			       struct prefix_result *r)
{
	unsigned char pattern[PREFIX_BYTES], readback[PREFIX_BYTES];
	unsigned int i;

	memset(r, 0, sizeof(*r));
	if (abort_requested) goto done;
	if (prefix_command(t, "original-read", 0x88, readback)) goto done;
	r->original_matches = memcmp(original, readback, PREFIX_BYTES) == 0;
	if (!r->original_matches || abort_requested) goto done;
	if (t->can_begin && !t->can_begin(t->context)) goto done;
	for (i = 0; i < PREFIX_BYTES; i++) pattern[i] = original[i] ^ 0xa5;
	if (abort_requested) goto done;
	r->write_attempted = 1;
	r->pattern_written = !prefix_command(t, "pattern-write", 0x8a, pattern);
	/* Each submit returns only after its synchronous ioctl completes. Never
	 * start a concurrent restore on a host timeout or cancellation request.
	 * Even an error may follow a device write, so always attempt restoration.
	 */
	r->pattern_flushed = !prefix_command(t, "pattern-flush", 0x35, NULL);
	if (r->pattern_written && r->pattern_flushed && !abort_requested &&
	    !prefix_command(t, "pattern-read", 0x88, readback))
		r->pattern_matches = memcmp(pattern, readback, PREFIX_BYTES) == 0;
	r->restore_written = !prefix_command(t, "restore-write", 0x8a,
					     (void *)original);
	r->restore_flushed = !prefix_command(t, "restore-flush", 0x35, NULL);
	if (!prefix_command(t, "restore-read", 0x88, readback))
		r->restore_matches = memcmp(original, readback, PREFIX_BYTES) == 0;
done:
	r->interrupted = !!abort_requested;
	r->accepted = r->original_matches && r->pattern_written &&
		r->pattern_flushed && r->pattern_matches && r->restore_written &&
		r->restore_flushed && r->restore_matches && !r->interrupted;
}


#endif
