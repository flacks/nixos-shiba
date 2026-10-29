/* Execute the production transaction against a disposable in-memory transport. */
#define SHIBA_UFS_PREFIX_TEST
#include "../tools/shiba-ufs-prefix.c"
#include <assert.h>

struct model {
	unsigned char disk[65536];
	unsigned int reads, writes, flushes, calls;
	unsigned int fail_call, corrupt_read_call, interrupt_call;
	int fail_before_apply;
};

static int model_submit(void *opaque, const char *phase,
			const unsigned char *cdb, unsigned int cdb_len,
			int direction, void *buffer, unsigned int bytes)
{
	struct model *m = opaque;
	static const unsigned char extent[14] = {
		0, 0, 0, 0, 0, 0, 0, 2, 0x57, 0x86, 0, 0, 0, 16
	};
	(void)phase;
	m->calls++;
	if (m->interrupt_call == m->calls) abort_requested = 1;
	if (m->fail_call == m->calls && m->fail_before_apply) return -1;
	if (cdb[0] == 0x35) {
		unsigned int i;
		assert(cdb_len == 10 && direction == SG_DXFER_NONE && bytes == 0);
		for (i = 1; i < 10; i++) assert(cdb[i] == 0);
		m->flushes++;
		return m->fail_call == m->calls ? -1 : 0;
	}
	assert(cdb_len == 16 && bytes == 65536 && cdb[14] == 0 && cdb[15] == 0);
	assert(memcmp(cdb + 1, extent + 1, 13) == 0);
	if (cdb[0] == 0x88) {
		assert(direction == SG_DXFER_FROM_DEV);
		memcpy(buffer, m->disk, bytes);
		if (m->corrupt_read_call == m->calls) ((unsigned char *)buffer)[0] ^= 1;
		m->reads++;
	} else {
		assert(cdb[0] == 0x8a && direction == SG_DXFER_TO_DEV);
		memcpy(m->disk, buffer, bytes);
		m->writes++;
	}
	return m->fail_call == m->calls ? -1 : 0;
}

static int deny_begin(void *opaque)
{
	(void)opaque;
	return 0;
}

static int interrupted_gate(void *opaque)
{
	(void)opaque;
	abort_requested = 1;
	return 1;
}

int main(void)
{
	unsigned char original[65536];
	struct model m = {0};
	struct prefix_result result;
	struct prefix_transport t = { .submit = model_submit, .context = &m };
	unsigned int i;
	sg_io_hdr_t completion = {0};
	unsigned char cdb[16] = {0x8a}, sense[96];
	prefix_prepare_io(&completion, cdb, 16, SG_DXFER_TO_DEV, original,
			  sizeof(original), sense, sizeof(sense));
	assert(completion.interface_id == 'S' && completion.cmdp == cdb);
	assert(completion.cmd_len == 16 && completion.dxferp == original);
	assert(completion.dxfer_len == sizeof(original) && completion.dxfer_direction == SG_DXFER_TO_DEV);
	assert(completion.flags == 0 && completion.iovec_count == 0 && completion.timeout == 10000);
	assert(completion.sbp == sense && completion.mx_sb_len == sizeof(sense));
	assert(completion.pack_id == 0 && completion.usr_ptr == NULL);
	assert(prefix_completion_ok(0, &completion));
	assert(!prefix_completion_ok(-1, &completion));
	completion.status = 2; assert(!prefix_completion_ok(0, &completion)); completion.status = 0;
	completion.masked_status = 1; assert(!prefix_completion_ok(0, &completion)); completion.masked_status = 0;
	completion.msg_status = 1; assert(!prefix_completion_ok(0, &completion)); completion.msg_status = 0;
	completion.host_status = 1; assert(!prefix_completion_ok(0, &completion)); completion.host_status = 0;
	completion.driver_status = 8; assert(!prefix_completion_ok(0, &completion)); completion.driver_status = 0;
	completion.info = SG_INFO_CHECK; assert(!prefix_completion_ok(0, &completion)); completion.info = 0;
	completion.resid = 1; assert(!prefix_completion_ok(0, &completion));
	completion.resid = -1; assert(!prefix_completion_ok(0, &completion)); completion.resid = 0;
	completion.sb_len_wr = 1; assert(!prefix_completion_ok(0, &completion)); completion.sb_len_wr = 0;
	for (i = 0; i < sizeof(original); i++) original[i] = (unsigned char)i;
	memcpy(m.disk, original, sizeof(original));
	prefix_transaction(&t, original, &result);
	assert(result.accepted && result.restore_matches && result.pattern_matches);
	assert(m.reads == 3 && m.writes == 2 && m.flushes == 2 && m.calls == 7);
	assert(memcmp(m.disk, original, sizeof(original)) == 0);
	memset(&m, 0, sizeof(m)); memcpy(m.disk, original, sizeof(original));
	t.can_begin = deny_begin;
	prefix_transaction(&t, original, &result);
	assert(!result.accepted && !result.write_attempted && m.calls == 1);
	t.can_begin = NULL;
	memset(&m, 0, sizeof(m)); memcpy(m.disk, original, sizeof(original));
	t.can_begin = interrupted_gate;
	prefix_transaction(&t, original, &result);
	assert(!result.write_attempted && result.interrupted && m.writes == 0);
	t.can_begin = NULL;
	abort_requested = 0;
	/* A stale original or an interruption before mutation sends no writes. */
	memset(&m, 0, sizeof(m));
	prefix_transaction(&t, original, &result);
	assert(!result.accepted && !result.write_attempted && m.calls == 1);
	assert(m.writes == 0 && m.flushes == 0);
	for (i = 0; i <= 7; i++) {
		memset(&m, 0, sizeof(m)); memcpy(m.disk, original, sizeof(original));
		abort_requested = i == 0;
		m.interrupt_call = i;
		prefix_transaction(&t, original, &result);
		assert(!result.accepted && result.interrupted);
		if (i < 2) assert(m.writes == 0 && m.flushes == 0);
		else assert(m.writes == 2 && m.flushes == 2 && result.restore_matches);
		assert(memcmp(m.disk, original, sizeof(original)) == 0);
	}
	abort_requested = 0;
	/* A failed command can already have changed media. Restore after return,
	 * preserve the earlier failure, and do not issue any user-space retry. */
	for (i = 1; i <= 7; i++) {
		unsigned int before;
		for (before = 0; before <= 1; before++) {
			memset(&m, 0, sizeof(m)); memcpy(m.disk, original, sizeof(original));
			m.fail_call = i; m.fail_before_apply = (int)before;
			prefix_transaction(&t, original, &result);
			assert(!result.accepted && m.calls <= 7 && m.writes <= 2);
			if (i == 1) assert(!result.write_attempted && m.flushes == 0);
			else if (!(i == 5 && before)) assert(memcmp(m.disk, original, sizeof(original)) == 0);
			else assert(!result.restore_matches);
		}
	}
	memset(&m, 0, sizeof(m)); memcpy(m.disk, original, sizeof(original));
	m.corrupt_read_call = 4;
	prefix_transaction(&t, original, &result);
	assert(!result.accepted && !result.pattern_matches && result.restore_matches);
	puts("prefix transaction: actual production core restored the disposable extent");
	return 0;
}
