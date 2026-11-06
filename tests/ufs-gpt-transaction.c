/* Actual synchronous transaction with RAM media and actual CDB admission. */
#include <stddef.h>
#include <string.h>
static int stop_on_payload_copy;
static int *copy_stop_target;
static void *observed_copy(void *,const void *,size_t);
#define memcpy observed_copy
#include "../tools/shiba-ufs-gpt-core.h"
#undef memcpy
#include <assert.h>
#include <stdio.h>

void policy_reset(void);
int policy_grant(int enabled);
int policy_accept(const unsigned char *,unsigned,int,unsigned);

static void *observed_copy(void *destination,const void *source,size_t bytes)
{
	void *result=memcpy(destination,source,bytes);
	if (stop_on_payload_copy && bytes==4096) *copy_stop_target=1;
	return result;
}

struct model {
	unsigned char primary[24576], backup[20480];
	unsigned calls, can_calls, arms, closes, writes, flushes;
	unsigned fail_at, corrupt_at, corrupted_reads, stop_at, reject_can;
	int stopped, fail_arm, fail_close;
};
static unsigned char original_primary[24576], original_backup[20480];
static unsigned char primary_sha[32], backup_sha[32];

static int stopped(void *context) { return ((struct model *)context)->stopped; }
static int ready(void *context)
{
	struct model *m=context;
	return ++m->can_calls != m->reject_can;
}
static int grant(void *context,int enabled)
{
	struct model *m=context;
	if (enabled) {
		m->arms++;
		if (m->fail_arm) return -1;
	} else {
		m->closes++;
		if (m->fail_close) return -1;
	}
	return policy_grant(enabled);
}

static int submit(void *context,const char *phase,const unsigned char *cdb,
		  unsigned n,int direction,void *buffer,unsigned bytes)
{
	struct model *m=context;
	uint64_t lba=0;
	unsigned count=0, offset;
	unsigned char *media=NULL;
	(void)phase;
	m->calls++;
	assert(m->calls<=22);
	if (cdb[0]==0x35) {
		assert(direction==SG_DXFER_NONE && !buffer && !bytes && n==10);
		assert(policy_accept(cdb,n,direction,bytes));
		m->flushes++;
	} else {
		assert(n==16 && (cdb[0]==0x88 || cdb[0]==0x8a));
		assert(!cdb[1] && !cdb[14] && !cdb[15]);
		for (unsigned i=2;i<10;i++) lba=(lba<<8)|cdb[i];
		for (unsigned i=10;i<14;i++) count=(count<<8)|cdb[i];
		assert(bytes==count*4096 && buffer);
		if (lba<6) {
			assert(lba+count<=6); media=m->primary; offset=(unsigned)lba*4096;
		} else {
			assert(lba>=62436347 && lba+count<=62436352);
			media=m->backup; offset=(unsigned)(lba-62436347)*4096;
		}
		if (cdb[0]==0x88) {
			assert(direction==SG_DXFER_FROM_DEV);
			memcpy(buffer,media+offset,bytes);
			if (m->corrupt_at==m->calls) {
				((unsigned char *)buffer)[0]^=0x80;
				m->corrupted_reads++;
			}
		} else {
			assert(direction==SG_DXFER_TO_DEV && bytes==4096);
			assert(policy_accept(cdb,n,direction,bytes));
			m->writes++;
			memcpy(media+offset,buffer,bytes);
			/* A failing submission may already have changed media. */
			if (m->fail_at==m->calls) media[offset]^=0x40;
		}
	}
	if (m->stop_at==m->calls) m->stopped=1;
	return m->fail_at==m->calls ? -1 : 0;
}

static void reset(struct model *m)
{
	memset(m,0,sizeof(*m));
	memcpy(m->primary,original_primary,sizeof(m->primary));
	memcpy(m->backup,original_backup,sizeof(m->backup));
	policy_reset();
}
static void run(struct model *m,struct gpt_result *r)
{
	struct gpt_transport t={.submit=submit,.can_begin=ready,.set_grant=grant,
		.stop_requested=stopped,.context=m};
	gpt_transaction(&t,original_primary,original_backup,primary_sha,backup_sha,r);
}

int main(void)
{
	struct model m;
	struct gpt_result r;
	unsigned digest_bytes=0, success=0;
	for (unsigned i=0;i<sizeof(original_primary);i++) original_primary[i]=(unsigned char)(i*17+i/4096);
	for (unsigned i=0;i<sizeof(original_backup);i++) original_backup[i]=(unsigned char)(i*31+i/4096);
	assert(EVP_Digest(original_primary,sizeof(original_primary),primary_sha,&digest_bytes,EVP_sha256(),NULL)==1 && digest_bytes==32);
	assert(EVP_Digest(original_backup,sizeof(original_backup),backup_sha,&digest_bytes,EVP_sha256(),NULL)==1 && digest_bytes==32);
	reset(&m); run(&m,&r);
	assert(r.accepted && !r.needs_recovery && r.original_verified && r.before_matches && r.final_matches);
	assert(r.grant_attempted && r.granted && r.grant_closed && r.completed_steps==4);
	assert(m.calls==22 && m.writes==4 && m.flushes==4 && m.arms==1 && m.closes==1);
	assert(!memcmp(m.primary,original_primary,sizeof(m.primary)) && !memcmp(m.backup,original_backup,sizeof(m.backup)));
	success=m.calls;
	for (unsigned failure=1;failure<=success;failure++) {
		reset(&m); m.fail_at=failure; run(&m,&r);
		assert(!r.accepted && m.calls==failure && m.writes<=4 && m.flushes<=4);
		assert(m.closes==m.arms && r.needs_recovery==(m.writes>0));
	}
	for (unsigned corruption=1;corruption<=success;corruption++) {
		reset(&m); m.corrupt_at=corruption; run(&m,&r);
		if (!m.corrupted_reads) { assert(r.accepted); continue; } /* Non-read command. */
		assert(!r.accepted && m.calls==corruption && m.closes==m.arms);
	}
	for (unsigned cancellation=1;cancellation<=success;cancellation++) {
		reset(&m); m.stop_at=cancellation; run(&m,&r);
		assert(!r.accepted && r.interrupted && m.calls==cancellation && m.closes==m.arms);
	}
	reset(&m); m.stopped=1; run(&m,&r);
	assert(!r.accepted && !m.calls && !m.arms && !m.closes);
	for (unsigned can=1;can<=2;can++) {
		reset(&m); m.reject_can=can; run(&m,&r);
		assert(!r.accepted && !m.writes && !m.arms && !m.closes);
		assert(m.calls==(can==1 ? 0:4));
	}
	reset(&m); m.fail_arm=1; run(&m,&r);
	assert(!r.accepted && m.calls==4 && m.arms==1 && m.closes==1 && r.grant_closed);
	reset(&m); m.fail_close=1; run(&m,&r);
	assert(!r.accepted && r.final_matches && r.needs_recovery && !r.grant_closed);
	primary_sha[0]^=1; reset(&m); run(&m,&r);
	assert(!r.accepted && !r.original_verified && !m.calls && !m.arms);
	primary_sha[0]^=1;
	reset(&m); stop_on_payload_copy=1; copy_stop_target=&m.stopped; run(&m,&r);
	assert(!r.accepted && r.interrupted && !m.writes && !m.flushes && m.calls==4);
	assert(m.arms==1 && m.closes==1 && r.grant_closed && !r.needs_recovery);
	stop_on_payload_copy=0;
	puts("GPT core: actual transaction/predicate, 22-command success, completion/corruption/cancellation controls passed; RAM media only.");
	return 0;
}
