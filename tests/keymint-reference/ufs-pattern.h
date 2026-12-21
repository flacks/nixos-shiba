/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SHIBA_UFS_PATTERN_H
#define SHIBA_UFS_PATTERN_H

/* Only command direction, transfer length and transport outcome. One synchronous
 * proxy request normally ends with IN. A failed OUT can be retried and
 * look like a reliable write, so discard that group through its next IN.
 */
enum ufs_stage { UFS_DISPATCH, UFS_COMPLETE, UFS_REJECTED, UFS_TIMED_OUT };
enum ufs_event {
	OUT_START, IN_START, OUT_DONE, IN_DONE,
	UFS_BAD_CMD, UFS_REJECT, UFS_TIMEOUT, UFS_REQUEUE, UFS_STATUS,
	UFS_RESIDUAL, UFS_ATTENTION, UFS_RESET_OUT, UFS_SPLIT,
};

struct ufs_sizes {
	unsigned int one, two, larger;
};

struct ufs_response {
	unsigned int sense_len;
	bool seen, duplicate, lun, response, echo, tag, code, check;
	bool matched, underflow, overflow, full, zero;
};

struct ufs_counts {
	unsigned int single, paired, errors;
	struct ufs_sizes singles, pairs, suffixes;
	unsigned int bad_cmd, rejected, timed_out, requeue, attention, first_reset;
	unsigned int status, residual, sequence, split;
	unsigned int discarded_one, discarded_two;
	struct ufs_response reset;
	unsigned int hooks, good, echoed, tagged;
	bool reset_status, reset_sense, reset_q0, reset_one;
	unsigned int outs;
	enum ufs_event expected;
	bool busy, discard;
};

static inline bool ufs_incomplete(const struct ufs_counts *s)
{
	return s->busy || s->outs || s->discard;
}

static inline void ufs_count_size(struct ufs_sizes *sizes, unsigned int bytes)
{
	if (bytes == 512)
		sizes->one++;
	else if (bytes == 1024)
		sizes->two++;
	else
		sizes->larger++;
}

static inline void ufs_event(struct ufs_counts *s, enum ufs_event event,
			     unsigned int in_bytes)
{
	switch (event) {
	case OUT_START:
	case IN_START:
		if (s->busy)
			goto invalid;
		s->busy = true;
		s->expected = event == OUT_START ? OUT_DONE : IN_DONE;
		return;
	case OUT_DONE:
	case IN_DONE:
		if (!s->busy || event != s->expected)
			goto invalid;
		s->busy = false;
		if (event == OUT_DONE) {
			if (++s->outs > 2)
				goto invalid;
			return;
		}
		if (!in_bytes || in_bytes % 512) {
			s->bad_cmd++;
			break;
		}
		if (s->discard) {
			/* Count only the clean suffix after the last error. It
			 * cannot establish what was attempted before the error.
			 */
			if (s->outs == 1)
				s->discarded_one++;
			else if (s->outs == 2)
				s->discarded_two++;
			if (s->outs)
				ufs_count_size(&s->suffixes, in_bytes);
		} else if (s->outs == 1) {
			s->single++;
			ufs_count_size(&s->singles, in_bytes);
		} else if (s->outs == 2) {
			s->paired++;
			ufs_count_size(&s->pairs, in_bytes);
		} else
			goto invalid;
		s->outs = 0;
		s->discard = false;
		return;
	case UFS_BAD_CMD:
		s->bad_cmd++;
		break;
	case UFS_REJECT:
		s->rejected++;
		break;
	case UFS_TIMEOUT:
		s->timed_out++;
		break;
	case UFS_REQUEUE:
		s->requeue++;
		break;
	case UFS_ATTENTION:
	case UFS_RESET_OUT:
		s->attention++;
		if (event == UFS_RESET_OUT && !s->errors && !s->single &&
		    !s->paired && !s->outs && s->busy && s->expected == OUT_DONE)
			s->first_reset++;
		break;
	case UFS_STATUS:
		s->status++;
		break;
	case UFS_RESIDUAL:
		s->residual++;
		break;
	case UFS_SPLIT:
		s->split++;
		break;
invalid:
		s->sequence++;
		break;
	}
	s->errors++;
	s->busy = false;
	s->outs = 0;
	s->discard = true;
}

#endif
