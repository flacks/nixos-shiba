/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SHIBA_PROXY_OPEN_H
#define SHIBA_PROXY_OPEN_H

/* Only for the temporary Android reference boot and the host test. */
enum shiba_backing { SS_SKIP, SS_DATA, SS_ALT, SS_PERSIST, SS_NSP, SS_LIMIT };

struct shiba_open_counts {
	enum shiba_backing first;
	unsigned int pending, overlap;
	struct {
		unsigned int ok, absent, other;
	} file[SS_LIMIT];
};

static inline enum shiba_backing shiba_backing_id(const char *comm, const char *path,
						  unsigned int flags)
{
	if ((flags & O_ACCMODE) != O_RDWR || strcmp(comm, "storageproxyd"))
		return SS_SKIP;
	if (!strcmp(path, "/data/vendor/ss/0"))
		return SS_DATA;
	if (!strcmp(path, "/data/vendor/ss/alternate/0"))
		return SS_ALT;
	if (!strcmp(path, "/data/vendor/ss/persist/0"))
		return SS_PERSIST;
	if (!strcmp(path, "/data/vendor/ss/persist/nsp"))
		return SS_NSP;
	return SS_SKIP;
}

static inline void shiba_open_begin(struct shiba_open_counts *s, enum shiba_backing id)
{
	if (!s->first)
		s->first = id;
	if (s->pending++)
		s->overlap++;
}

static inline void shiba_open_end(struct shiba_open_counts *s, enum shiba_backing id, int rc)
{
	if (!s->pending) {
		s->overlap++;
		return;
	}
	s->pending--;
	if (rc >= 0)
		s->file[id].ok++;
	else if (rc == -ENOENT)
		s->file[id].absent++;
	else
		s->file[id].other++;
}

#ifdef __KERNEL__
/* Only the category and open outcome go to the observer. */
bool shiba_proxy_active(void);
void shiba_proxy_begin(enum shiba_backing id);
void shiba_proxy_end(enum shiba_backing id, int rc);

static inline enum shiba_backing shiba_proxy_start(const char *path, unsigned int flags)
{
	char comm[TASK_COMM_LEN];
	enum shiba_backing id;

	if ((flags & O_ACCMODE) != O_RDWR || !shiba_proxy_active())
		return SS_SKIP;
	get_task_comm(comm, current->group_leader);
	id = shiba_backing_id(comm, path, flags);
	if (id)
		shiba_proxy_begin(id);
	return id;
}
#endif
#endif
