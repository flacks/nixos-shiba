/* SPDX-License-Identifier: GPL-2.0-only */
/* One public-key-only inetd session per wired checkpoint. No interactive shell. */
#include <poll.h>
#include <signal.h>
#include <sys/wait.h>

#define ECHO_COMMAND "shiba-rndis-echo"
#define ECHO_DONE "/run/echo-ok"
#define HOST_KEY "/run/host"

static int rndis_command(int argc, char **argv)
{
	static unsigned char block[65536];
	unsigned char extra;
	size_t pos = 0;

	if (argc != 3 || strcmp(argv[1], "-c") || strcmp(argv[2], ECHO_COMMAND))
		return 2;
	while (pos < sizeof(block)) {
		ssize_t n = read(STDIN_FILENO, block + pos, sizeof(block) - pos);

		if (n <= 0)
			return 3;
		pos += n;
	}
	if (read(STDIN_FILENO, &extra, 1))
		return 4;
	pos = 0;
	while (pos < sizeof(block)) {
		ssize_t n = write(STDOUT_FILENO, block + pos, sizeof(block) - pos);

		if (n <= 0)
			return 5;
		pos += n;
	}
	int fd = open(ECHO_DONE, O_WRONLY | O_CREAT | O_EXCL, 0600);

	return fd < 0 || close(fd);
}

static bool rndis_wait(pid_t child, long deadline)
{
	int status;

	if (child <= 0)
		return false;
	for (;;) {
		long now = now_ms();
		pid_t pid = waitpid(child, &status, WNOHANG);

		if (pid == child)
			return WIFEXITED(status) && WEXITSTATUS(status) == 0;
		if (pid < 0 && errno != EINTR)
			return false;
		if (now < 0 || now >= deadline)
			break;
		usleep(10000);
	}
	kill(child, SIGKILL);
	waitpid(child, NULL, 0);
	return false;
}

static bool rndis_stdio(void)
{
	/* Reserve stdio even when the boot console was unavailable. */
	int null = open("/dev/null", O_RDWR);

	if (null < 0)
		return false;
	if (logfd <= STDERR_FILENO) {
		int saved = fcntl(logfd, F_DUPFD_CLOEXEC, STDERR_FILENO + 1);

		if (saved < 0) {
			close(null);
			return false;
		}
		logfd = saved;
	}
	for (int i = 0; i <= STDERR_FILENO; ++i)
		if (dup2(null, i) < 0)
			return false;
	if (null > STDERR_FILENO)
		close(null);
	return true;
}

static bool rndis_host_key(void)
{
	long start = now_ms();
	char output[768], key[69];
	int fd = open("/run/keygen", O_RDWR | O_CREAT | O_EXCL | O_CLOEXEC, 0600);

	if (start < 0 || fd < 0)
		return false;
	pid_t child = fork();

	if (!child) {
		if (dup2(fd, STDOUT_FILENO) < 0 || dup2(fd, STDERR_FILENO) < 0)
			_exit(125);
		close(logfd);
		execl("/bin/dropbearkey", "dropbearkey", "-t", "ed25519", "-f", HOST_KEY, NULL);
		_exit(126);
	}
	bool ok = rndis_wait(child, start + 6000);
	ssize_t size = pread(fd, output, sizeof(output) - 1, 0);

	close(fd);
	if (!ok || size <= 0)
		return false;
	output[size] = 0;
	char *line = strstr(output, "ssh-ed25519 ");

	if (!line || sscanf(line, "ssh-ed25519 %68[A-Za-z0-9+/]", key) != 1 ||
	    strlen(key) != 68 || strncmp(key, "AAAAC3NzaC1lZDI1NTE5AAAAI", 25) ||
	    key[25] < 'A' || key[25] > 'P')
		return false;
	dprintf(logfd, "<5>shiba-ram-ssh: host ssh-ed25519 %s\n", key);
	return true;
}

static bool rndis_echo(unsigned int step)
{
	struct sockaddr_in addr = {
		.sin_family = AF_INET,
		.sin_port = htons(2222),
		.sin_addr.s_addr = inet_addr("172.16.88.2"),
	};
	struct sockaddr_in peer = {};
	socklen_t len = sizeof(peer);
	int fd = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
	struct pollfd pollfd = { .fd = fd, .events = POLLIN };
	int reuse = 1;
	long start = now_ms();

	if (start < 0 || fd < 0 || !access(ECHO_DONE, F_OK) ||
	    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse)) ||
	    setsockopt(fd, SOL_SOCKET, SO_BINDTODEVICE, "usb0", sizeof("usb0")) ||
	    bind(fd, (struct sockaddr *)&addr, sizeof(addr)) || listen(fd, 1) ||
	    poll(&pollfd, 1, 6500) != 1)
		return false;
	int client = accept(fd, (struct sockaddr *)&peer, &len);

	close(fd);
	if (client < 0 || len != sizeof(peer) || peer.sin_family != AF_INET ||
	    peer.sin_addr.s_addr != inet_addr("172.16.88.1"))
		return false;
	pid_t child = fork();

	if (!child) {
		int err = open("/run/sshd", O_WRONLY | O_CREAT | O_TRUNC, 0600);

		if (err < 0 || dup2(client, STDIN_FILENO) < 0 || dup2(client, STDOUT_FILENO) < 0 ||
		    dup2(err, STDERR_FILENO) < 0)
			_exit(125);
		close(err);
		close(client);
		close(logfd);
		execl("/bin/dropbear", "dropbear", "-i", "-E", "-s", "-j", "-k", "-m",
		      "-T", "1", "-I", "5", "-c", ECHO_COMMAND, "-r", HOST_KEY, NULL);
		_exit(126);
	}
	close(client);
	if (!rndis_wait(child, start + 9000) || unlink(ECHO_DONE)) {
		dprintf(logfd, "<5>shiba-ram-ssh: session failed step=%u\n", step);
		return false;
	}
	dprintf(logfd, "<5>shiba-ram-ssh: echo step=%u bytes=65536\n", step);
	return true;
}
