/* Execute real receive/publication against synthetic private tmpfs files. */
#define _GNU_SOURCE
#include <stdio.h>
static int gpt_test_rename(int, const char *, int, const char *, unsigned);
#define renameat2 gpt_test_rename
#define main gpt_receiver_entry
#include "../tools/shiba-gpt-receive.c"
#undef main
#undef renameat2
#include <assert.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/wait.h>

static int rename_fault;

static int gpt_test_rename(int from, const char *source, int to, const char *target, unsigned flags)
{
	if (rename_fault == 1) {
		int fd = openat(to, target, O_WRONLY | O_CREAT | O_EXCL, 0600);
		assert(fd >= 0 && write(fd, "keep", 4) == 4 && close(fd) == 0);
	}
	if (rename_fault == 2) { errno = EIO; return -1; }
	int rc = renameat2(from, source, to, target, flags);
	if (rename_fault == 3 && !rc) { errno = EIO; return -1; }
	return rc;
}

static void digest(const unsigned char *raw, size_t size, unsigned char out[32])
{
	unsigned n = 0;
	assert(EVP_Digest(raw, size, out, &n, EVP_sha256(), NULL) == 1 && n == 32);
}

static void require(int condition, const char *scenario, const char *message)
{
	if (!condition) { fprintf(stderr, "%s: %s\n", scenario, message); exit(1); }
}

int main(int argc, char **argv)
{
	static const char *cases[] = {"success", "short", "long", "empty", "primary corruption",
		"backup corruption", "used receiver", "used worker", "existing original", "symlink original",
		"existing partial", "public directory", "wrong owner", "interrupted", "no input",
		"missing EOF", "publication race", "rename failure", "uncertain rename", "directory changed"};
	unsigned char raw[45057], expected[2][32], check[45056];
	char path[1024];
	assert(argc == 4);
	for (unsigned copy = 0; copy < 2; copy++) {
		const char *hex = "0123456789abcdef";
		assert(strlen(argv[copy + 2]) == 64);
		for (unsigned n = 0; n < 32; n++) {
			const char *a = strchr(hex, argv[copy + 2][n * 2]);
			const char *b = strchr(hex, argv[copy + 2][n * 2 + 1]);
			assert(a && b && gpt_receive_expected[copy][n] == (unsigned char)((a - hex) * 16 + b - hex));
		}
	}
	umask(077);
	for (unsigned scenario = 0; scenario < sizeof(cases)/sizeof(cases[0]); scenario++) {
		const char *name = cases[scenario];
		struct gpt_receive_result result = {0};
		struct stat s;
		int directory, input, asset, peer = -1, flags, accepted, child_status = 0;
		pid_t child = -1;
		size_t bytes = 45056;
		uid_t owner = geteuid();
		for (unsigned i = 0; i < sizeof(raw); i++) raw[i] = (unsigned char)(i * 23 + i / 128);
		digest(raw, 24576, expected[0]); digest(raw + 24576, 20480, expected[1]);
		if (!strcmp(name, "short")) bytes--;
		if (!strcmp(name, "long")) bytes++;
		if (!strcmp(name, "empty")) bytes = 0;
		if (!strcmp(name, "primary corruption")) raw[99] ^= 1;
		if (!strcmp(name, "backup corruption")) raw[30000] ^= 1;
		assert(snprintf(path, sizeof(path), "%s/case-XXXXXX", argv[1]) < (int)sizeof(path));
		assert(mkdtemp(path));
		directory = open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC); assert(directory >= 0);
		input = memfd_create("synthetic GPT pair", MFD_CLOEXEC); assert(input >= 0);
		assert(write(input, raw, bytes) == (ssize_t)bytes && lseek(input, 0, SEEK_SET) == 0);
		if (!strcmp(name, "public directory")) assert(fchmod(directory, 0755) == 0);
		if (!strcmp(name, "wrong owner")) owner++;
		const char *occupied = !strcmp(name, "used receiver") ? "receive-once" :
			!strcmp(name, "used worker") ? "worker-once" :
			!strcmp(name, "existing original") ? "originals.bin" :
			!strcmp(name, "existing partial") ? "originals.partial" : NULL;
		if (occupied) { asset = openat(directory, occupied, O_CREAT | O_EXCL | O_WRONLY, 0400); assert(asset >= 0 && close(asset) == 0); }
		if (!strcmp(name, "symlink original")) assert(symlinkat("/unrelated-absent-target", directory, "originals.bin") == 0);
		gpt_receive_abort = !strcmp(name, "interrupted");
		if (!strcmp(name, "no input") || !strcmp(name, "missing EOF")) {
			int pair[2]; assert(socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, pair) == 0);
			assert(close(input) == 0); input = pair[0]; peer = pair[1];
			if (!strcmp(name, "missing EOF")) assert(write(peer, raw, 45056) == 45056);
		}
		if (!strcmp(name, "directory changed")) {
			int pair[2]; assert(pipe2(pair, O_CLOEXEC) == 0);
			assert(close(input) == 0); input = pair[0];
			child = fork(); assert(child >= 0);
			if (!child) {
				assert(close(input) == 0);
				for (unsigned wait = 0; wait < 1000 && fstatat(directory, "receive-once", &s, 0); wait++) usleep(1000);
				assert(fstatat(directory, "receive-once", &s, 0) == 0 && fchmod(directory, 0755) == 0);
				size_t sent = 0;
				while (sent < 45056) { ssize_t n = write(pair[1], raw + sent, 45056 - sent); assert(n > 0); sent += (size_t)n; }
				assert(close(pair[1]) == 0); _exit(0);
			}
			assert(close(pair[1]) == 0);
		}
		rename_fault = !strcmp(name, "publication race") ? 1 : !strcmp(name, "rename failure") ? 2 : !strcmp(name, "uncertain rename") ? 3 : 0;
		flags = fcntl(input, F_GETFL); assert(flags >= 0);
		accepted = gpt_receive_at(directory, input, owner, expected, peer >= 0 ? 15 : 30000, &result);
		if (child > 0) assert(waitpid(child, &child_status, 0) == child && child_status == 0);
		require(accepted == !strcmp(name, "success"), name, "unexpected acceptance");
		require(fcntl(input, F_GETFL) == flags, name, "stdin flags were not restored");
		if (accepted || rename_fault == 3) {
			asset = openat(directory, "originals.bin", O_RDONLY | O_NOFOLLOW | O_CLOEXEC); assert(asset >= 0);
			assert(fstat(asset, &s) == 0 && S_ISREG(s.st_mode) && (s.st_mode & 07777) == 0400);
			assert(s.st_uid == geteuid() && s.st_nlink == 1 && s.st_size == 45056);
			assert(read(asset, check, sizeof(check)) == sizeof(check) && !memcmp(raw, check, sizeof(check)));
			assert(read(asset, check, 1) == 0 && close(asset) == 0);
		} else if (rename_fault == 1) {
			asset = openat(directory, "originals.bin", O_RDONLY); assert(asset >= 0);
			assert(read(asset, check, 5) == 4 && !memcmp(check, "keep", 4) && close(asset) == 0);
		} else if (!occupied && strcmp(name, "symlink original")) {
			require(fstatat(directory, "originals.bin", &s, AT_SYMLINK_NOFOLLOW) < 0 && errno == ENOENT, name, "failed input published an asset");
		}
		if (rename_fault) assert(result.publication_attempted == 1 && result.published == 0);
		assert(close(input) == 0); if (peer >= 0) assert(close(peer) == 0);
		assert(fchmod(directory, 0700) == 0);
		for (unsigned i = 0; i < 4; i++) {
			const char *file[] = {"originals.bin", "receive-once", "originals.partial", "worker-once"};
			assert(!unlinkat(directory, file[i], 0) || errno == ENOENT);
		}
		assert(close(directory) == 0 && rmdir(path) == 0);
	}
	puts("Actual GPT receiver: 20 private RAM, stream, deadline, publication and ambiguity controls passed.");
	return 0;
}
