/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SHIBA_UFS_PATTERN_H
#define SHIBA_UFS_PATTERN_H

/* Input is command direction and transport outcome only. One synchronous
 * proxy request normally ends with IN. A failed OUT can be retried and
 * look like a reliable write, so discard that group through its next IN.
 */
enum ufs_event { OUT_START, IN_START, OUT_DONE, IN_DONE, IO_FAILURE };

struct ufs_counts {
	unsigned int single, paired, errors;
	unsigned int outs;
	enum ufs_event expected;
	bool busy, discard;
};

static inline bool ufs_incomplete(const struct ufs_counts *s)
{
	return s->busy || s->outs || s->discard;
}

static inline void ufs_event(struct ufs_counts *s, enum ufs_event event)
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
		if (!s->discard) {
			if (s->outs == 1)
				s->single++;
			else if (s->outs == 2)
				s->paired++;
			else
				goto invalid;
		}
		s->outs = 0;
		s->discard = false;
		return;
	case IO_FAILURE:
		break;
	}
invalid:
	s->errors++;
	s->busy = false;
	s->outs = 0;
	s->discard = true;
}

#endif
