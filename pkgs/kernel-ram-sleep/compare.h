/* SPDX-License-Identifier: GPL-2.0-only */
/* Only the RAM comparison profile has the per-task allocator observer. */
#ifndef SHIBA_WLAN_REPEAT
#error "SHIBA_WLAN_COMPARE requires SHIBA_WLAN_REPEAT"
#endif

#define LOCAL_SIZE 1500
#define LOCAL_SENDS 8192

struct compare_paths {
	unsigned long long all[3], task[3];
};

static bool compare_snapshot(int fd, struct compare_paths *p)
{
	char buf[512];
	int used = 0;
	ssize_t n = read(fd, buf, sizeof(buf) - 1);

	if (n <= 0 || buf[n - 1] != '\n')
		return false;
	buf[n] = 0;
#define ROW " direct=%llu empty=%llu fallback=%llu other=0 miss=0 bad=0\n"
	return sscanf(buf, "all" ROW "task" ROW "%n", &p->all[0], &p->all[1],
		      &p->all[2], &p->task[0], &p->task[1], &p->task[2], &used) == 6 &&
	       used == n;
#undef ROW
}

/* Match tools/shiba-wlan-slab.py byte for byte, alternating directions
 * only after the receiver has drained the entire group.
 */
static bool compare_group(int tx, int rx, unsigned int first, unsigned int depth)
{
	unsigned char data[32][LOCAL_SIZE], reply[LOCAL_SIZE];

	for (unsigned int i = 0; i < depth; i++) {
		struct iovec vec = { .iov_base = data[i], .iov_len = LOCAL_SIZE };
		struct msghdr msg = { .msg_iov = &vec, .msg_iovlen = 1 };
		uint32_t seq = htonl(first + i);

		for (size_t j = 0; j < LOCAL_SIZE; j += 260) {
			memcpy(data[i] + j, &seq, 4);
			for (size_t k = 0; k < 256 && j + 4 + k < LOCAL_SIZE; k++)
				data[i][j + 4 + k] = k;
		}
		if (sendmsg(tx, &msg, MSG_NOSIGNAL) != LOCAL_SIZE)
			return false;
	}
	for (unsigned int i = 0; i < depth; i++) {
		size_t done = 0;

		while (done < LOCAL_SIZE) {
			ssize_t n = recv(rx, reply + done, LOCAL_SIZE - done, 0);

			if (n <= 0)
				return false;
			done += n;
		}
		if (memcmp(reply, data[i], LOCAL_SIZE))
			return false;
	}
	return true;
}

static bool compare_unix(unsigned int cycle, unsigned int depth, long end)
{
	struct compare_paths before, after;
	int pair[2], fd;
	unsigned int sent = 0;
	bool ok = false;

	fd = open("/proc/shiba_skb_path", O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
	if (fd < 0)
		return false;
	if (!compare_snapshot(fd, &before) ||
	    before.task[0] || before.task[1] || before.task[2] ||
	    socketpair(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0, pair))
		goto out;
	while (sent < LOCAL_SENDS && station_left(end, 1)) {
		if (!compare_group(pair[0], pair[1], sent, depth) ||
		    !compare_group(pair[1], pair[0], sent + depth, depth))
			break;
		sent += 2 * depth;
	}
	close(pair[0]);
	close(pair[1]);
	if (sent != LOCAL_SENDS || lseek(fd, 0, SEEK_SET) || !compare_snapshot(fd, &after))
		goto out;
	for (int i = 0; i < 3; i++) {
		if (after.task[i] > sent || after.all[i] < before.all[i] ||
		    after.all[i] - before.all[i] < after.task[i])
			goto out;
	}
	if (after.task[0] + after.task[1] + after.task[2] != sent)
		goto out;
	dprintf(logfd, "<5>shiba-ram-init: unix cycle=%u depth=%u sendmsg=8192 "
		"direct=%llu empty=%llu fallback=%llu all_direct=%llu all_empty=%llu all_fallback=%llu\n",
		cycle, depth, after.task[0], after.task[1], after.task[2],
		after.all[0], after.all[1], after.all[2]);
	ok = true;
out:
	close(fd);
	return ok;
}

#ifdef SHIBA_WLAN_SPARE
/* Read only cumulative counts. The last snapshot must show a full spare
 * was selected for flushing since the checkpoint before radio startup.
 */
static bool compare_spare(unsigned int cycle)
{
	static unsigned long long initial;
	unsigned long long saved, checked, flush, objects;
	char buf[256];
	int fd, used = 0;
	ssize_t n;

	fd = open("/proc/shiba_spare", O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
	if (fd < 0)
		return false;
	n = read(fd, buf, sizeof(buf) - 1);
	close(fd);
	if (n <= 0 || buf[n - 1] != '\n')
		return false;
	buf[n] = 0;
	if (sscanf(buf, "saved=%llu checked=%llu flush=%llu objects=%llu bad=0\n%n",
		   &saved, &checked, &flush, &objects, &used) != 4 ||
	    used != n || checked > saved || flush > checked || objects < flush)
		return false;
	if (!cycle)
		initial = flush;
	dprintf(logfd, "<5>shiba-ram-init: spare cycle=%u %s", cycle, buf);
	return cycle != 9 || flush > initial;
}
#endif

static bool compare_sockets(unsigned int cycle)
{
	long end = now_ms() + 2500;

	if (!compare_unix(cycle, 1, end) || !compare_unix(cycle, 32, end))
		return false;
#ifdef SHIBA_WLAN_SPARE
	return compare_spare(cycle);
#else
	return true;
#endif
}

static bool compare_io(int fd, bool tx, void *buf, size_t len, long end)
{
	struct pollfd p = { .fd = fd, .events = tx ? POLLOUT : POLLIN };
	unsigned char *data = buf;

	while (len) {
		int ms = station_left(end, 6000);
		ssize_t n;

		if (!ms || poll(&p, 1, ms) != 1 || !(p.revents & p.events))
			return false;
		n = tx ? send(fd, data, len, MSG_NOSIGNAL) : recv(fd, data, len, 0);
		if (n < 0 && errno == EAGAIN)
			continue;
		if (n <= 0)
			return false;
		data += n;
		len -= n;
	}
	return true;
}

/* One connection per association. In each direction the sender emits
 * 32 KiB numbered blocks for four seconds and a zero block to end.
 * The receiver checks every word and reports its exact block count.
 */
#define TCP_BLOCK 32768
#define TCP_LIMIT 32768

static bool compare_stream(int fd, bool tx, unsigned long long *bytes, long end)
{
	uint32_t data[TCP_BLOCK / 4], count = 0, wire;
	long start = now_ms();

	if (start < 0)
		return false;
	for (;;) {
		if (tx) {
			uint32_t seq = station_left(start + 4000, 1) ? htonl(count + 1) : 0;

			for (size_t i = 0; i < TCP_BLOCK / 4; i++)
				data[i] = seq;
		}
		if (!compare_io(fd, tx, data, sizeof(data), end))
			return false;
		if (!tx) {
			for (size_t i = 1; i < TCP_BLOCK / 4; i++)
				if (data[i] != data[0])
					return false;
		}
		if (!data[0])
			break;
		if (++count > TCP_LIMIT || ntohl(data[0]) != count)
			return false;
	}
	wire = htonl(count);
	if (!count || !compare_io(fd, !tx, &wire, sizeof(wire), end) || ntohl(wire) != count)
		return false;
	*bytes = (unsigned long long)count * TCP_BLOCK;
	return true;
}

static bool compare_tcp(unsigned int cycle, long end)
{
	struct sockaddr_in peer = { .sin_family = AF_INET, .sin_port = htons(45455) };
	unsigned long long out, in;
	uint32_t hello = htonl(cycle);
	long start, mid, finish;
	int fd = socket(AF_INET, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
	bool ok = false;

	if (fd < 0)
		return false;
	if (!station_bind(fd, &peer) ||
	    (connect(fd, (void *)&peer, sizeof(peer)) && errno != EINPROGRESS))
		goto done;
	/* The cycle echo also checks nonblocking connection completion. */
	start = now_ms();
	if (start < 0 || !station_left(end, 1))
		goto done;
	long ready = start + station_left(end, 1500);
	if (!compare_io(fd, true, &hello, sizeof(hello), ready) ||
	    !compare_io(fd, false, &hello, sizeof(hello), ready) || ntohl(hello) != cycle)
		goto done;
	start = now_ms();
	if (!compare_stream(fd, true, &out, start + station_left(end, 6000)))
		goto done;
	mid = now_ms();
	if (!compare_stream(fd, false, &in, mid + station_left(end, 6000)) ||
	    !compare_io(fd, false, &hello, sizeof(hello), end) || ntohl(hello) != cycle)
		goto done;
	finish = now_ms();
	if (mid - start < 4000 || finish - mid < 3900)
		goto done;
	dprintf(logfd, "<5>shiba-ram-init: tcp cycle=%u out_bytes=%llu out_kbps=%llu "
		"in_bytes=%llu in_kbps=%llu\n",
		cycle, out, 8 * out / (mid - start), in, 8 * in / (finish - mid));
	ok = true;
done:
	close(fd);
	return ok;
}
