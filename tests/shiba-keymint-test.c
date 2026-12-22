// SPDX-License-Identifier: GPL-2.0-only
/* Synthetic protocol messages only. No Trusty device or cryptographic key. */
#define main client_main
#define REPLY_TIMEOUT_MS 200
#include "../tools/shiba-keymint-test.c"
#undef main
#include <assert.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <sys/wait.h>

#ifdef FILTER_TEST
typedef uint8_t u8;
#define CONFIG_SHIBA_STORAGE_FOLLOW_TEST 1
#include "shiba-keymint-test.h"
#include "shiba-keymint-generate.h"
static struct {
	enum { FIRST_IDLE, FIRST_FOLLOWUP, FIRST_DONE } phase;
	bool ready_sent, keymint_claimed;
} first;
static bool first_lock;
#define mutex_lock(p) do { assert(!*(p)); *(p) = true; } while (0)
#define mutex_unlock(p) do { assert(*(p)); *(p) = false; } while (0)
#include "claim.h"
#include "shiba-storage-crypt.h"
static struct shiba_km_test filter;
#endif

static void reply(struct packet *m, int op)
{
	m->n = 0;
	assert(octet(m, 0) && octet(m, 0x82) && octet(m, 0));
	assert(octet(m, 0x81) && octet(m, 0x82) && integer(m, op) && octet(m, 0x81));
}

static void creation(struct packet *m, const struct envelope *e)
{
	reply(m, GENERATE);
	assert(octet(m, 0x83) && bytes(m, e->blob, e->size));
	assert(octet(m, 0x81) && octet(m, 0x82) && octet(m, 1) && octet(m, 0x8a));
	assert(param(m, PURPOSE, 0) && param(m, PURPOSE, 1) && param(m, ALGORITHM, 32));
	assert(param(m, KEY_SIZE, 256) && param(m, BLOCK_MODE, 32) && param(m, PADDING, 1));
	assert(param(m, MIN_MAC, 128) && param(m, ORIGIN, 0) && param(m, BOOT_PATCH, 1));
	assert(tag(m, NO_AUTH) && octet(m, 0xf5) && octet(m, 0x80));
}

static void begin_reply(struct packet *m, const struct envelope *e, bool encrypt, int64_t handle)
{
	reply(m, BEGIN);
	assert(octet(m, 0x83) && integer(m, INT64_MIN) && octet(m, encrypt ? 0x81 : 0x80));
	if (encrypt)
		assert(tag(m, IV) && bytes(m, e->nonce, NONCE));
	assert(integer(m, handle));
}

static void exchange_mock(int fd, const struct packet *request, const struct packet *answer)
{
	byte actual[4096];
	assert(read(fd, actual, sizeof(actual)) == (ssize_t)request->n);
	assert(!memcmp(actual, request->data, request->n));
#ifdef FILTER_TEST
	assert(shiba_storage_crypt_allow(&filter, actual, request->n));
	km_test_reply(&filter, answer->data, answer->n);
#endif
	assert(write(fd, answer->data, answer->n) == (ssize_t)answer->n);
}

static void simulate(int fd, struct envelope e, bool ram)
{
	struct packet request, answer;
	byte input[TEXT];
	memcpy(input, message, TEXT);
#ifdef FILTER_TEST
	first = (typeof(first)){ .phase = FIRST_FOLLOWUP, .ready_sent = true };
#endif
	assert(generate_request(&request));
	creation(&answer, &e);
	exchange_mock(fd, &request, &answer);
	for (int i = 0; i < 3; i++) {
		bool encrypt = i == 0;
		int64_t handle = i == 0 ? INT64_MIN : i == 1 ? INT64_MAX : -12;
		assert(begin_request(&request, &e, encrypt));
		begin_reply(&answer, &e, encrypt, handle);
		exchange_mock(fd, &request, &answer);
		if (i == 2)
			e.ciphertext[TEXT + TAG - 1] ^= 1;
		if (ram && encrypt) {
			byte peek[4096];
			ssize_t n = recv(fd, peek, sizeof(peek), MSG_PEEK);
			assert(n > TEXT + 4);
			memcpy(input, peek + n - 4 - TEXT, TEXT);
			assert(memcmp(input, message, TEXT));
		}
		assert(finish_request(&request, &e, encrypt, handle, input));
		reply(&answer, FINISH);
		if (i == 2) {
			answer.n = 0;
			assert(put(&answer, "\x00\x82\x38\x1d\x80", 5));
		} else if (encrypt) {
			assert(bytes(&answer, e.ciphertext, TEXT + TAG));
		} else {
			assert(bytes(&answer, input, TEXT));
		}
		exchange_mock(fd, &request, &answer);
	}
	/* Stay connected until the client consumes the final response. An
	 * early close can race poll() and deliver POLLHUP with POLLIN.
	 */
	byte extra;
	assert(read(fd, &extra, 1) == 0);
}

static void check_ram_client(struct envelope sample)
{
	struct envelope e = {};
	int pair[2], status;
	byte original[TEXT], recovered[TEXT] = {};
	assert(!socketpair(AF_UNIX, SOCK_SEQPACKET, 0, pair));
	pid_t child = fork();
	assert(child >= 0);
	if (!child) {
		close(pair[0]);
		simulate(pair[1], sample, true);
		_exit(0);
	}
	close(pair[1]);
	assert(ram_exchange(pair[0], &e, original, true));
	assert(ram_exchange(pair[0], &e, recovered, false));
	assert(!memcmp(original, recovered, TEXT));
	e.ciphertext[TEXT + TAG - 1] ^= 1;
	memset(recovered, 0, TEXT);
	assert(!ram_exchange(pair[0], &e, recovered, false));
	assert(!memcmp(recovered, (byte[TEXT]){}, TEXT));
	close(pair[0]);
	assert(waitpid(child, &status, 0) == child && !status);
	child = fork();
	assert(child >= 0);
	if (!child) {
		original[0] = 0;
		original[TEXT - 1] = '\n';
		assert(ram_stdin(original));
		assert(read(0, recovered, TEXT) == TEXT && !memcmp(original, recovered, TEXT));
		assert(!read(0, recovered, 1));
		_exit(0);
	}
	assert(waitpid(child, &status, 0) == child && !status);
	puts("Simulated RAM key delivery, rejected tag and binary stdin passed");
}

#ifdef FILTER_TEST
static void check_window(const struct envelope *e)
{
	struct packet gen, enc, dec, finish, reply;
	struct shiba_km_test owner = {}, other = {};

	assert(generate_request(&gen) && begin_request(&enc, e, true));
	assert(begin_request(&dec, e, false) && finish_request(&finish, e, false, -400, NULL));
	begin_reply(&reply, e, false, -400);
	first = (typeof(first)){};
	assert(!shiba_storage_crypt_allow(&owner, dec.data, dec.n));
	first.phase = FIRST_FOLLOWUP;
	assert(!shiba_storage_crypt_allow(&owner, dec.data, dec.n));
	first.ready_sent = true;
	assert(!shiba_storage_crypt_allow(&owner, enc.data, enc.n));
	for (size_t n = 0; n < dec.n; ++n)
		assert(!shiba_storage_crypt_allow(&owner, dec.data, n));
	assert(!owner.step && !first.keymint_claimed);
	for (int pass = 0; pass < 2; pass++) {
		assert(shiba_storage_crypt_allow(&owner, dec.data, dec.n));
		assert(!shiba_storage_crypt_allow(&owner, dec.data, dec.n));
		assert(!shiba_storage_crypt_allow(&owner, gen.data, gen.n));
		assert(!shiba_storage_crypt_allow(&other, gen.data, gen.n));
		assert(!shiba_storage_crypt_allow(&other, dec.data, dec.n));
		assert(!shiba_storage_crypt_allow(&owner, finish.data, finish.n));
		km_test_reply(&owner, reply.data, reply.n);
		assert(!shiba_storage_crypt_allow(&other, finish.data, finish.n));
		assert(!shiba_storage_crypt_allow(&owner, enc.data, enc.n));
		assert(shiba_storage_crypt_allow(&owner, finish.data, finish.n));
		assert(!shiba_storage_crypt_allow(&owner, finish.data, finish.n));
	}
	assert(!shiba_storage_crypt_allow(&owner, dec.data, dec.n));
	assert(!shiba_storage_crypt_allow(&other, gen.data, gen.n));
	first.keymint_claimed = false;
	assert(shiba_storage_crypt_allow(&other, gen.data, gen.n));
	assert(!shiba_storage_crypt_allow(&other, dec.data, dec.n));
	first.phase = FIRST_DONE;
	assert(!shiba_storage_crypt_allow(&other, enc.data, enc.n));
	first.phase = FIRST_FOLLOWUP;
	assert(shiba_storage_crypt_allow(&other, enc.data, enc.n));
	begin_reply(&reply, e, true, -400);
	km_test_reply(&other, reply.data, reply.n);
	byte test[TEXT] = { 0xa5 };
	assert(finish_request(&finish, e, true, -400, test));
	assert(!km_test_allow(&other, finish.data, finish.n));
	for (size_t n = 0; n < finish.n; n++)
		assert(!shiba_storage_crypt_allow(&other, finish.data, n));
	assert(!shiba_storage_crypt_allow(&other, finish.data, finish.n + 1));
	assert(shiba_storage_crypt_allow(&other, finish.data, finish.n));
	assert(!shiba_storage_crypt_allow(&other, finish.data, finish.n));
	assert(!first_lock);
	puts("Disposable storage window passed cold reopen, channel ownership, order and closure");
}

static void inspect(struct envelope *e)
{
	struct packet m, result;
	assert(generate_request(&m));
	for (size_t n = 0; n < m.n; n++) {
		assert(!shiba_generate_matches(m.data, n));
		assert(!km_test_allow(&filter, m.data, n));
		m.data[n] ^= 1;
		assert(!shiba_generate_matches(m.data, m.n));
		assert(!km_test_allow(&filter, m.data, m.n));
		m.data[n] ^= 1;
	}
	assert(km_test_allow(&filter, m.data, m.n));
	assert(shiba_generate_matches(m.data, m.n));
	assert(!shiba_generate_matches(m.data, m.n + 1));
	size_t sizes[] = { MIN_BLOB, 255, 256, MAX_BLOB };
	for (size_t i = 0; i < sizeof(sizes) / sizeof(*sizes); i++) {
		e->size = sizes[i];
		for (int enc = 0; enc < 2; enc++) {
			assert(begin_request(&m, e, enc));
			assert(!shiba_generate_matches(m.data, m.n));
			assert(m.n <= KM_TEST_MAX && km_test_allow(&filter, m.data, m.n));
			for (size_t n = 0; n < m.n; n++)
				assert(!km_test_allow(&filter, m.data, n));
			byte *id = memmem(m.data, m.n, application, sizeof(application) - 1);
			assert(id);
			*id ^= 1;
			assert(!km_test_allow(&filter, m.data, m.n));
			assert(finish_request(&m, e, enc, -400, message));
			assert(!shiba_generate_matches(m.data, m.n));
			assert(!km_test_allow(&filter, m.data, m.n));
			begin_reply(&result, e, enc, -400);
			km_test_reply(&filter, result.data, result.n);
			for (size_t n = 0; n < m.n; n++)
				assert(!km_test_allow(&filter, m.data, n));
			m.data[6] ^= 1;
			assert(!km_test_allow(&filter, m.data, m.n));
			m.data[6] ^= 1;
			if (enc) {
				m.data[m.n - 5] ^= 1;
				assert(!km_test_allow(&filter, m.data, m.n));
				m.data[m.n - 5] ^= 1;
			}
			assert(km_test_allow(&filter, m.data, m.n));
			assert(!km_test_allow(&filter, m.data, m.n));
		}
	}
}
#endif

static void failed_generation(const byte *data, size_t len)
{
	int pair[2];
	struct packet expected;
	byte request[256];

	assert(!socketpair(AF_UNIX, SOCK_SEQPACKET, 0, pair));
	if (data)
		assert(write(pair[1], data, len) == (ssize_t)len);
	assert(!generate_discard(pair[0]));
	assert(generate_request(&expected));
	assert(read(pair[1], request, sizeof(request)) == (ssize_t)expected.n);
	assert(!memcmp(request, expected.data, expected.n));
	assert(recv(pair[1], request, sizeof(request), MSG_DONTWAIT) == -1 && errno == EAGAIN);
	close(pair[0]);
	close(pair[1]);
}

int main(void)
{
	alarm(10);
	struct envelope sample = { .size = 300, .blob = { 0x42 },
		.nonce = { 1, 2, 3 }, .ciphertext = { 4, 5, 6 } };
	check_ram_client(sample);
	struct envelope e = { 0 };
	struct packet m;
	/* Generation-only sends exactly one request and returns no envelope. */
	int generation_pair[2];
	byte generation_bytes[4096];
	struct packet generation_request;
	assert(!socketpair(AF_UNIX, SOCK_SEQPACKET, 0, generation_pair));
	creation(&m, &sample);
	assert(write(generation_pair[1], m.data, m.n) == (ssize_t)m.n);
	assert(generate_discard(generation_pair[0]));
	assert(generate_request(&generation_request));
	assert(recv(generation_pair[1], generation_bytes, sizeof(generation_bytes), 0) == (ssize_t)generation_request.n);
	assert(!memcmp(generation_bytes, generation_request.data, generation_request.n));
	assert(recv(generation_pair[1], generation_bytes, sizeof(generation_bytes), MSG_DONTWAIT) == -1 && errno == EAGAIN);
	close(generation_pair[0]);
	close(generation_pair[1]);
	static const byte unavailable[] = { 0, 0x82, 0x38, 0x54, 0x80 };
	failed_generation(NULL, 0);
	failed_generation(unavailable, sizeof(unavailable));
	failed_generation(unavailable, sizeof(unavailable) - 1);
	creation(&m, &sample);
	m.data[m.n - 1] = 0x81;
	failed_generation(m.data, m.n);
	creation(&m, &sample);
	for (size_t i = 0; i < m.n; ++i) {
		struct cursor c = { m.data, i };
		int status;
		unsigned int versions;
		assert(!response(&c, GENERATE, &status) || !generated(&c, &e, &versions));
	}
	int pair[2], status;
	assert(!socketpair(AF_UNIX, SOCK_SEQPACKET, 0, pair));
	pid_t child = fork();
	assert(child >= 0);
	if (!child) {
		close(pair[0]);
		simulate(pair[1], sample, false);
		_exit(0);
	}
	close(pair[1]);
	assert(create(pair[0], &e));
	assert(crypt_test(pair[0], &e, true, false));
	assert(verify(pair[0], &e));
	close(pair[0]);
	assert(waitpid(child, &status, 0) == child && !status);
	char dir[] = "./km-test.XXXXXX";
	assert(mkdtemp(dir) && !chdir(dir));
	assert(store("envelope", &e) && !store("envelope", &e));
	memset(&e, 0, sizeof(e));
	assert(load("envelope", &e));
	assert(e.size == sample.size && !memcmp(e.blob, sample.blob, sample.size));
	assert(!memcmp(e.nonce, sample.nonce, NONCE));
	assert(!memcmp(e.ciphertext, sample.ciphertext, TEXT + TAG));
	assert(!chmod("envelope", 0644) && !load("envelope", &e));
	assert(!chmod("envelope", 0600) && !truncate("envelope", 12) && !load("envelope", &e));
	assert(!unlink("envelope") && !chdir("..") && !rmdir(dir));
#ifdef FILTER_TEST
	check_window(&sample);
	inspect(&sample);
#endif
	puts("Disposable KeyMint protocol and private file checks passed (simulated)");
	return 0;
}
