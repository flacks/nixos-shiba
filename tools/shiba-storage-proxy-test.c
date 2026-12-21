// SPDX-License-Identifier: GPL-2.0-only
/* Host-controlled simulation on an inherited anonymous packet socket.
 * No listener, device, path argument, file access or Trusty connection.
 */
#define _GNU_SOURCE
#include <poll.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include "shiba-storage-model.h"

enum { MAX_REQUESTS = 64, IDLE_MS = 2000, SIMULATED_BLOCKS = 32768 };

static int anonymous_pair(int fd)
{
	struct sockaddr_un addr;
	int type;
	socklen_t n = sizeof(type);

	if (getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &n) ||
	    n != sizeof(type) || type != SOCK_SEQPACKET)
		return 0;
	n = sizeof(addr);
	if (getsockname(fd, (struct sockaddr *)&addr, &n) ||
	    n != offsetof(struct sockaddr_un, sun_path) || addr.sun_family != AF_UNIX)
		return 0;
	n = sizeof(addr);
	return !getpeername(fd, (struct sockaddr *)&addr, &n) &&
	       n == offsetof(struct sockaddr_un, sun_path) && addr.sun_family == AF_UNIX;
}

int main(int argc, char **argv)
{
	const int fd = STDIN_FILENO;
	struct pollfd pfd = { .fd = fd, .events = POLLIN };

	if (argc != 2 || strcmp(argv[1], "--simulate") || !anonymous_pair(fd))
		return 2;
	for (unsigned i = 0; i < MAX_REQUESTS; i++) {
		/* Include space to explicitly deny two reliable frames plus
		 * a result request. Never process a truncated prefix.
		 */
		uint8_t packet[sizeof(struct model_header) + sizeof(struct model_transfer) +
			       3 * sizeof(struct model_frame)];
		struct iovec buf = { packet, sizeof(packet) };
		struct msghdr msg = { .msg_iov = &buf, .msg_iovlen = 1 };
		struct model_reply reply;

		if (poll(&pfd, 1, IDLE_MS) != 1 || !(pfd.revents & POLLIN))
			return 1;
		ssize_t n = recvmsg(fd, &msg, MSG_DONTWAIT);
		if (n < 0 || (msg.msg_flags & (MSG_TRUNC | MSG_CTRUNC)))
			return 1;
		if (!n)
			return (pfd.revents & POLLHUP) ? 0 : 1;
		size_t size = shiba_storage_model(packet, n, &reply, SIMULATED_BLOCKS);
		if (!size || send(fd, &reply, size, MSG_DONTWAIT | MSG_NOSIGNAL) != (ssize_t)size)
			return 1;
	}
	return 0;
}
