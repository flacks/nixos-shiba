/* SPDX-License-Identifier: GPL-2.0-only */
/* One disposable WPA2 association. Never log subprocess or control data. */
#include <arpa/inet.h>
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <sys/random.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>

#define STATION_SYS "/sys/class/net/wlan0/"
#define STATION_IP "192.0.2.2/30"

static int station_left(long end, int limit)
{
	long now = now_ms();

	if (now < 0 || now >= end)
		return 0;
	return end - now < limit ? (int)(end - now) : limit;
}

static pid_t station_spawn(char **argv, int output)
{
	pid_t child = fork();

	if (child == 0) {
		/* PID 1 may own watchdog or log handles even in slots 0..2. */
		int sink = open("/dev/null", O_RDWR);
		char *env[] = { "PATH=/bin", "LC_ALL=C", NULL };

		if (sink < 0 || dup2(sink, 0) < 0 || dup2(sink, 2) < 0 ||
		    dup2(output < 0 ? sink : output, 1) < 0 || close_range(3, ~0U, 0))
			_exit(126);
		execve(argv[0], argv, env);
		_exit(127);
	}
	return child;
}

static bool station_reap(pid_t child, long end)
{
	int status;
	pid_t pid;

	if (child <= 0)
		return false;
	do {
		pid = waitpid(child, &status, WNOHANG);
		if (pid == child)
			return WIFEXITED(status) && WEXITSTATUS(status) == 0;
		if (pid < 0 && errno != EINTR)
			return false;
		usleep(10000);
	} while (station_left(end, 1));
	kill(child, SIGKILL);
	/* No further network attempts after a timeout. */
	end = now_ms() + 300;
	while (waitpid(child, &status, WNOHANG) == 0 && station_left(end, 1))
		usleep(10000);
	return false;
}

static bool station_run(char **argv, long end)
{
	int ms = station_left(end, 2500);

	return ms && station_reap(station_spawn(argv, -1), now_ms() + ms);
}

static bool station_attr(const char *path, char *buf, size_t len)
{
	int fd = open(path, O_RDONLY);
	ssize_t n;

	if (fd < 0)
		return false;
	n = read(fd, buf, len);
	close(fd);
	if (n < 2 || (size_t)n >= len || buf[n - 1] != '\n')
		return false;
	buf[n - 1] = 0;
	return true;
}

/* Ignore the global domain. Require exactly one entry for this wiphy. */
static bool station_us(char *report, const char *index)
{
	char name[32], *line;
	size_t len;
	bool found = false;

	if (!*index || index[strspn(index, "0123456789")] || (index[0] == '0' && index[1]))
		return false;
	len = snprintf(name, sizeof(name), "phy#%s", index);
	if (len >= sizeof(name))
		return false;
	while ((line = strsep(&report, "\n"))) {
		if (strncmp(line, name, len) || (line[len] && line[len] != ' '))
			continue;
		if (found || strcmp(line + len, " (self-managed)") || !report)
			return false;
		line = strsep(&report, "\n");
		if (strcmp(line, "country US: DFS-FCC") && strcmp(line, "country US: DFS-UNSET"))
			return false;
		found = true;
	}
	return found;
}

static bool station_country(long end)
{
	const char *path = STATION_SYS "phy80211/index";
	char first[16], current[16], report[16384];
	char *argv[] = { "/bin/iw", "reg", "get", NULL };

	if (!station_attr(path, first, sizeof(first)))
		return false;
	while (station_left(end, 1)) {
		/* A regular unlinked file avoids a full stdout pipe blocking iw. */
		int fd = open("/run/iw", O_RDWR | O_CREAT | O_EXCL, 0600);
		ssize_t n;

		if (fd < 0)
			return false;
		if (fd < 3) {
			int high = fcntl(fd, F_DUPFD_CLOEXEC, 3);

			close(fd);
			fd = high;
		}
		if (unlink("/run/iw") || fd < 0 ||
		    !station_reap(station_spawn(argv, fd), end)) {
			close(fd);
			return false;
		}
		n = pread(fd, report, sizeof(report), 0);
		close(fd);
		if (n <= 0 || n == sizeof(report))
			return false;
		report[n] = 0;
		if (station_us(report, first))
			return station_attr(path, current, sizeof(current)) && !strcmp(current, first);
		usleep(150000);
	}
	return false;
}

static ssize_t station_recv(int fd, void *buf, size_t len, long end)
{
	struct pollfd p = { .fd = fd, .events = POLLIN };
	int ms = station_left(end, 600);

	if (!ms || poll(&p, 1, ms) != 1 || !(p.revents & POLLIN))
		return -1;
	return recv(fd, buf, len, MSG_TRUNC | MSG_DONTWAIT);
}

enum station_request { STATION_ONLINE, STATION_DISCONNECT, STATION_OFFLINE };

static bool station_status(char *reply, bool online)
{
	char *line;
	bool state = false, frequency = false;

	while ((line = strsep(&reply, "\n"))) {
		if (!strncmp(line, "wpa_state=", 10)) {
			if (state)
				return false;
			if (online ? strcmp(line, "wpa_state=COMPLETED") :
			    (strcmp(line, "wpa_state=DISCONNECTED") &&
			     strcmp(line, "wpa_state=INACTIVE")))
				return false;
			state = true;
		}
		if (!online && !strncmp(line, "bssid=", 6))
			return false;
		if (online && !strncmp(line, "freq=", 5)) {
			if (frequency || strcmp(line, "freq=2437"))
				return false;
			frequency = true;
		}
	}
	return state && (!online || frequency);
}

static bool station_control(enum station_request request, long end)
{
	const char *cmd = request == STATION_DISCONNECT ? "DISCONNECT" : "STATUS";
	struct sockaddr_un local = { .sun_family = AF_UNIX, .sun_path = "/run/client" };
	struct sockaddr_un remote = { .sun_family = AF_UNIX, .sun_path = "/run/wpa/wlan0" };
	char buf[4096];
	int fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
	ssize_t n;
	bool ok = false;

	if (fd < 0)
		return false;
	if (!bind(fd, (void *)&local, sizeof(local)) &&
	    !connect(fd, (void *)&remote, sizeof(remote)) &&
	    send(fd, cmd, strlen(cmd), 0) == (ssize_t)strlen(cmd)) {
		n = station_recv(fd, buf, sizeof(buf), end);
		if (n > 0 && n < (ssize_t)sizeof(buf) && !memchr(buf, 0, n)) {
			buf[n] = 0;
			ok = request == STATION_DISCONNECT ? !strcmp(buf, "OK\n") :
			     station_status(buf, request == STATION_ONLINE);
		}
	}
	close(fd);
	unlink(local.sun_path);
	return ok;
}

static bool station_carrier(char level)
{
	char carrier[8];

	return station_attr(STATION_SYS "carrier", carrier, sizeof(carrier)) &&
	       carrier[0] == level && !carrier[1];
}

static bool station_bind(int fd, struct sockaddr_in *peer)
{
	struct sockaddr_in local = { .sin_family = AF_INET };

	return inet_pton(AF_INET, "192.0.2.2", &local.sin_addr) == 1 &&
	       inet_pton(AF_INET, "192.0.2.1", &peer->sin_addr) == 1 &&
	       !setsockopt(fd, SOL_SOCKET, SO_BINDTODEVICE, "wlan0", sizeof("wlan0")) &&
	       !bind(fd, (void *)&local, sizeof(local));
}

static bool station_echo(long end)
{
	struct sockaddr_in peer = { .sin_family = AF_INET, .sin_port = htons(45454) };
	unsigned char request[1024], reply[1024];
	int fd = socket(AF_INET, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
	bool ok = false;

	if (fd < 0)
		return false;
	if (!station_bind(fd, &peer) || connect(fd, (void *)&peer, sizeof(peer)))
		goto out;
	for (int i = 0; i < 8; i++) {
		bool matched = false;

		if (getrandom(request, sizeof(request), GRND_NONBLOCK) != sizeof(request))
			goto out;
		for (int tries = 0; tries < 3 && station_left(end, 1); tries++) {
			if (send(fd, request, sizeof(request), 0) != sizeof(request))
				goto out;
			if (station_recv(fd, reply, sizeof(reply), end) == sizeof(reply) &&
			    !memcmp(request, reply, sizeof(reply))) {
				matched = true;
				break;
			}
		}
		if (!matched)
			goto out;
	}
	ok = true;
out:
	close(fd);
	return ok;
}

#ifdef SHIBA_WLAN_COMPARE
#include "compare.h"
#endif

#ifdef SHIBA_WLAN_JOINED
#ifndef SHIBA_WLAN_INTERLEAVE
#error "Join completion requires the interleaved RAM station"
#endif

/* The supplicant and UDP path can be ready while firmware is completing
 * SET_SSID. Let its callback run before asking the driver to disconnect.
 * Stay within the original station deadline and never reload the watchdog.
 */
static long station_join_wait(long end)
{
	long start = now_ms();
	char state[3];

	if (start < 0)
		return -1;
	if (end > start + 1000)
		end = start + 1000;
	while (station_left(end, 1)) {
		if (!station_attr("/sys/kernel/shiba_wifi_joined", state, sizeof(state)) ||
		    state[1] || (state[0] != '0' && state[0] != '1'))
			return -1;
		if (state[0] == '1') {
			long now = now_ms();

			return now >= start && now <= end ? now - start : -1;
		}
		usleep(10000);
	}
	return -1;
}
#endif

static bool wlan_station(unsigned int cycle)
{
	char *link[] = { "/bin/ip", "link", "set", "dev", "wlan0", "up", NULL };
	char *address[] = { "/bin/ip", "addr", "add", STATION_IP, "dev", "wlan0", NULL };
	char *supplicant[] = { "/bin/wpa_supplicant", "-qq", "-Dnl80211", "-i", "wlan0",
			       "-c", "/station.conf", NULL };
	const char *stage = "link";
	long start = now_ms(), end = start + 23000;
	pid_t child = -1;
	bool assigned = false, ok = false;
#ifdef SHIBA_WLAN_JOINED
	long waited = -1;
#endif

	if (start < 0 || !station_run(link, end))
		goto cleanup;
	stage = "country";
	if (!station_country(now_ms() + 5000))
		goto cleanup;
	stage = "initial-carrier";
	if (!station_carrier('0'))
		goto cleanup;
	stage = "associate";
	child = station_spawn(supplicant, -1);
	if (child <= 0)
		goto cleanup;
	while (!station_carrier('1') || !station_control(STATION_ONLINE, end)) {
		if (!station_left(end, 1))
			goto cleanup;
		usleep(150000);
	}
	stage = "address";
	if (!station_run(address, end))
		goto cleanup;
	assigned = true;
	stage = "echo";
	if (!station_echo(end))
		goto cleanup;
#ifdef SHIBA_WLAN_JOINED
	stage = "firmware-join";
	waited = station_join_wait(end);
	if (waited < 0)
		goto cleanup;
#endif
#ifdef SHIBA_WLAN_COMPARE
	/* Keep the original 23 s join/echo budget. Allow at most 17 s more
	 * for both local workloads and the two directions of TCP traffic.
	 */
	stage = "unix";
	if (!station_left(end, 1) || !compare_sockets(cycle))
		goto cleanup;
	end += 17000;
	stage = "tcp";
	if (!compare_tcp(cycle, end))
		goto cleanup;
#endif
	stage = "disconnect-command";
	if (!station_control(STATION_DISCONNECT, end))
		goto cleanup;
	stage = "disconnect-status";
	while (!station_control(STATION_OFFLINE, end)) {
		if (!station_left(end, 1))
			goto cleanup;
		usleep(50000);
	}
	stage = "disconnect-carrier";
	while (!station_carrier('0')) {
		if (!station_left(end, 1))
			goto cleanup;
		usleep(50000);
	}
	stage = "cleanup";
	ok = true;
cleanup:
	/* Keep teardown time separate from the association and traffic limit. */
	end = now_ms() + 7500;
	address[2] = "del";
	if (assigned && !station_run(address, end))
		ok = false;
	if (child > 0 && (kill(child, SIGTERM) ||
	    !station_reap(child, now_ms() + station_left(end, 2200))))
		ok = false;
	link[5] = "down";
	if (!station_run(link, end))
		ok = false;
#ifdef SHIBA_WLAN_JOINED
	if (ok)
		dprintf(logfd, "<5>shiba-ram-init: joined cycle=%u wait_ms=%ld\n", cycle, waited);
#endif
	if (!ok)
		dprintf(logfd, "<5>shiba-ram-init: station failed cycle=%u stage=%s\n", cycle, stage);
	return ok;
}
