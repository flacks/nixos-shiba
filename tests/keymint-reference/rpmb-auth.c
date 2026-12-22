// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the pinned Trusty response predicate with authenticated frames. */
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <openssl/evp.h>
#include <openssl/hmac.h>
#include "frames.h"

#define rpmb_dprint_u16(...) ((void)0)
static unsigned int mac_errors, counter_errors, address_errors;
static void error_report_rpmb_mac_mismatch(void) { mac_errors++; }
static void error_report_rpmb_counter_mismatch(void) { counter_errors++; }
static void error_report_rpmb_addr_mismatch(void) { address_errors++; }
/* Keep the exhaustive negative cases out of the suite log. */
static int quiet_fprintf(FILE *stream, const char *format, ...)
{
	(void)stream;
	(void)format;
	return 0;
}
#define fprintf quiet_fprintf
#include "rpmb-auth.h"
#undef fprintf

static struct rpmb_key calculate(const struct rpmb_key *key,
				 const struct rpmb_packet *packet, size_t count)
{
	struct rpmb_key mac;
	uint8_t authenticated[2 * 284];
	unsigned int bytes = 0;
	size_t packet_bytes = sizeof(*packet) - offsetof(struct rpmb_packet, data);

	assert(count && count <= 2 && packet_bytes == 284);
	for (size_t i = 0; i < count; i++)
		memcpy(authenticated + i * packet_bytes, packet[i].data, packet_bytes);
	assert(HMAC(EVP_sha256(), key->byte, sizeof(key->byte), authenticated,
		    count * packet_bytes,
		    mac.byte, &bytes));
	assert(bytes == sizeof(mac.byte));
	return mac;
}

#ifdef SHIBA_ADAPTER_AUTH
#include "adapter-test.h"

static struct rpmb_key fixture_mac(struct rpmb_packet *packet, size_t count)
{
	struct rpmb_key key;

	memset(&key, 0x19, sizeof(key));
	return calculate(&key, packet, count);
}

void test_seal_frames(void *frames, size_t count)
{
	struct rpmb_packet packet[2];

	assert(count == 1 || count == 2);
	memcpy(packet, frames, count * sizeof(*packet));
	if (rpmb_get_u16(packet[0].result) != RPMB_RES_OK)
		return;
	packet[count - 1].key_mac = fixture_mac(packet, count);
	memcpy(frames, packet, count * sizeof(*packet));
}

int test_verify_frames(const void *frames, size_t count, uint16_t type,
		       const void *nonce, uint16_t address)
{
	struct rpmb_packet packet[2];
	struct rpmb_nonce expected;

	assert(count == 1 || count == 2);
	memcpy(packet, frames, count * sizeof(*packet));
	memcpy(&expected, nonce, sizeof(expected));
	struct rpmb_key mac = fixture_mac(packet, count);

	return rpmb_check_response("synthetic UFS", type, packet, count, &mac, &expected,
				   type == RPMB_RESP_GET_COUNTER ? NULL : &address, 0);
}
#else
int main(void)
{
	struct rpmb_key key, mac, trial_mac;
	struct rpmb_nonce nonce, stale_nonce;
	struct rpmb_packet good, changed, pair[2];
	uint16_t address = 37;
	unsigned int indistinguishable = 0;

	memset(&key, 0x19, sizeof(key));
	memset(&nonce, 0x2a, sizeof(nonce));
	memset(&stale_nonce, 0x3b, sizeof(stale_nonce));
	memset(&good, 0x4c, sizeof(good));
	good.nonce = nonce;
	good.address = rpmb_u16(address);
	good.block_count = rpmb_u16(1);
	good.result = rpmb_u16(RPMB_RES_OK);
	good.req_resp = rpmb_u16(RPMB_RESP_DATA_READ);
	mac = calculate(&key, &good, 1);
	good.key_mac = mac;
	assert(!rpmb_check_response("read", RPMB_RESP_DATA_READ, &good, 1,
				    &mac, &nonce, &address, 0));
	/* Capacity discovery consumes an address failure before the MAC check. */
	changed = good;
	memset(changed.data, 0, sizeof(changed.data));
	changed.result = rpmb_u16(RPMB_RES_ADDR_FAILURE);
	assert(rpmb_check_response("read", RPMB_RESP_DATA_READ, &changed, 1,
				   &mac, &nonce, &address, 0) == -ENOENT);
	assert(!mac_errors);

	for (size_t cut = 0; cut < sizeof(good); cut++) {
		memset(&changed, 0, sizeof(changed));
		memcpy(&changed, &good, cut);
		trial_mac = calculate(&key, &changed, 1);
		if (!memcmp(&changed, &good, sizeof(good))) {
			assert(!rpmb_check_response("read", RPMB_RESP_DATA_READ, &changed, 1,
						    &trial_mac, &nonce, &address, 0));
			indistinguishable++;
		} else {
			assert(rpmb_check_response("read", RPMB_RESP_DATA_READ, &changed, 1,
						   &trial_mac, &nonce, &address, 0));
		}
	}
	assert(indistinguishable == 1);
	for (size_t i = offsetof(struct rpmb_packet, key_mac); i < sizeof(good); i++) {
		changed = good;
		((uint8_t *)&changed)[i] ^= 1;
		trial_mac = calculate(&key, &changed, 1);
		assert(rpmb_check_response("read", RPMB_RESP_DATA_READ, &changed, 1,
					   &trial_mac, &nonce, &address, 0));
	}
	for (size_t i = 0; i < offsetof(struct rpmb_packet, key_mac); i++) {
		changed = good;
		((uint8_t *)&changed)[i] ^= 1;
		assert(!rpmb_check_response("read", RPMB_RESP_DATA_READ, &changed, 1,
					    &mac, &nonce, &address, 0));
	}

	changed = good;
	changed.nonce = stale_nonce;
	mac = calculate(&key, &changed, 1);
	changed.key_mac = mac;
	assert(rpmb_check_response("read", RPMB_RESP_DATA_READ, &changed, 1,
				   &mac, &nonce, &address, 0));
	changed = good;
	changed.address = rpmb_u16(address + 1);
	mac = calculate(&key, &changed, 1);
	changed.key_mac = mac;
	assert(rpmb_check_response("read", RPMB_RESP_DATA_READ, &changed, 1,
				   &mac, &nonce, &address, 0));
	pair[0] = pair[1] = good;
	memset(pair[1].data, 0x5d, sizeof(pair[1].data));
	mac = calculate(&key, pair, 2);
	pair[1].key_mac = mac;
	assert(!rpmb_check_response("read", RPMB_RESP_DATA_READ, pair, 2,
				    &mac, &nonce, &address, 0));
	pair[0].data[0] ^= 1;
	trial_mac = calculate(&key, pair, 2);
	assert(rpmb_check_response("read", RPMB_RESP_DATA_READ, pair, 2,
				   &trial_mac, &nonce, &address, 0));
	assert(mac_errors && !counter_errors && address_errors);
	puts("Trusty RPMB rejected 511 distinct short prefixes and 316 protected changes");
	puts("Trusty RPMB rejected stale replies");
	puts("Trusty RPMB accepted the byte-identical zero-padded 511-byte prefix");
	puts("Trusty RPMB authenticated both frames in a two-block reply");
	return 0;
}
#endif
