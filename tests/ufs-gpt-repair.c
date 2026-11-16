/* Actual C transactions; only the two small public edge spans exist in RAM. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../tools/shiba-ufs-gpt-core.h"
#if !defined(GPT_REPAIR_OLD_ONLY) && __has_include("../tools/shiba-ufs-gpt-repair-core.h")
static void *payload_copy(void *, const void *, size_t);
#define memcpy payload_copy
#include "../tools/shiba-ufs-gpt-repair-core.h"
#undef memcpy
#define HAVE_REPAIR 1
#endif
#include "repair-fixtures.h"

struct model {
    unsigned char ap[24576], ab[20480], p[24576], b[20480], survivor[24576];
    unsigned role, calls, writes, flushes, arms, closes, legacy, preflights;
    unsigned stop_checks, copies;
    unsigned fail_call, corrupt_read, cancel_call, cancel_check, cancel_copy;
    unsigned fail_preflight, cancel_preflight;
    int partial_write, arm_error, close_error, cancel_arm, cancel_close;
    int change_victim, cancelled, failed, active;
};

static void check_survivor(const struct model *m)
{
    assert(!memcmp(m->role == 1 ? m->b : m->p, m->survivor,
                   m->role == 1 ? 20480 : 24576));
}

static int stopped(void *ctx)
{
    struct model *m = ctx;
    check_survivor(m);
    if (++m->stop_checks == m->cancel_check) m->cancelled = 1;
    return m->cancelled;
}

static int ready(void *ctx)
{
    struct model *m = ctx;
    check_survivor(m);
    assert(!m->cancelled && !m->failed);
    m->preflights++;
    if (m->preflights == m->cancel_preflight) m->cancelled = 1;
    return m->preflights != m->fail_preflight;
}

static int legacy(void *ctx, int on)
{
    ((struct model *)ctx)->legacy++;
    (void)on;
    return 0;
}

#ifdef HAVE_REPAIR
/* Interpose only the new core's memcpy. The five post-arm copies are actual
 * payload copies, so cancellation here exercises the post-copy stop boundary. */
static struct model *copy_model;

static void *payload_copy(void *destination, const void *source, size_t bytes)
{
    void *result = memcpy(destination, source, bytes);
    struct model *m = copy_model;
    if (m && m->arms && !m->closes && bytes == 4096) {
        assert(m->calls == 4 + 4 * m->copies);
        if (++m->copies == m->cancel_copy) m->cancelled = 1;
    }
    return result;
}

static int grant(void *ctx, enum gpt_repair_role role, int on)
{
    struct model *m = ctx;
    check_survivor(m);
    assert((unsigned)role == m->role);
    if (on) {
        assert(!m->cancelled && !m->failed && !m->arms && !m->closes);
        assert(m->preflights == 2 && m->calls == 4);
        m->arms++;
        /* An error may mean the arm took effect but acknowledgement failed. */
        m->active = 1;
        if (m->cancel_arm) m->cancelled = 1;
        return m->arm_error ? -1 : 0;
    }
    assert(m->arms == 1 && !m->closes);
    m->closes++;
    if (!m->close_error) m->active = 0;
    if (m->cancel_close) m->cancelled = 1;
    return m->close_error ? -1 : 0;
}
#endif

static uint64_t victim_lba(const struct model *m, unsigned step)
{
    assert(step < 5);
    if (m->role == 1) return step < 4 ? 2 + step : 1;
    return step < 4 ? 62436347 + step : 62436351;
}

static int submit(void *ctx, const char *phase, const unsigned char *cdb, unsigned n,
                  int direction, void *data, unsigned bytes)
{
    struct model *m = ctx;
    uint64_t lba = 0;
    unsigned count = 0, offset;
    unsigned char *media;
    (void)phase;
    check_survivor(m);
    assert(!m->failed && !m->cancelled);
    assert(++m->calls <= 26);
    if (cdb[0] == 0x35) {
        assert(n == 10 && direction == SG_DXFER_NONE && !data && !bytes);
        for (unsigned i = 1; i < n; i++) assert(!cdb[i]);
        assert(m->active && m->calls >= 6 && (m->calls - 6) % 4 == 0);
        assert(m->writes == m->flushes + 1);
        m->flushes++;
    } else {
        assert(n == 16 && data && !cdb[1] && !cdb[14] && !cdb[15]);
        assert((uintptr_t)data % 4096 == 0);
        for (unsigned i = 2; i < 10; i++) lba = (lba << 8) | cdb[i];
        for (unsigned i = 10; i < 14; i++) count = (count << 8) | cdb[i];
        assert(count && bytes == count * 4096);
        if (lba < 6) {
            assert(lba + count <= 6);
            media = m->p;
            offset = (unsigned)lba * 4096;
        } else {
            assert(lba >= 62436347 && lba + count <= 62436352);
            media = m->b;
            offset = (unsigned)(lba - 62436347) * 4096;
        }
        if (cdb[0] == 0x88) {
            assert(direction == SG_DXFER_FROM_DEV);
            if (m->calls <= 4 || m->calls >= 25) {
                assert(lba == (m->calls % 2 ? 0 : 62436347));
                assert(bytes == (m->calls % 2 ? 24576 : 20480));
            } else if ((m->calls - 7) % 4 == 0) {
                assert(lba == victim_lba(m, (m->calls - 7) / 4) && bytes == 4096);
            } else {
                assert((m->calls - 8) % 4 == 0);
                assert(lba == (m->role == 1 ? 62436347 : 0));
                assert(bytes == (m->role == 1 ? 20480 : 24576));
            }
            if (m->fail_call != m->calls) {
                memcpy(data, media + offset, bytes);
                if (m->corrupt_read == m->calls) ((unsigned char *)data)[0] ^= 1;
            }
        } else {
            assert(cdb[0] == 0x8a && direction == SG_DXFER_TO_DEV && bytes == 4096);
            assert(m->active && m->calls >= 5 && (m->calls - 5) % 4 == 0);
            assert(lba && lba == victim_lba(m, m->writes));
            assert((m->role == 1 && lba < 6) || (m->role == 2 && lba >= 62436347));
            assert(!memcmp(data, (m->role == 1 ? m->ap : m->ab) + offset, 4096));
            m->writes++;
            if (m->fail_call != m->calls) memcpy(media + offset, data, bytes);
            else if (m->partial_write) memcpy(media + offset, data, bytes / 2);
        }
    }
    if (m->change_victim && m->calls == 2) {
        /* Two individually repairable samples still must be byte-stable. */
        (m->role == 1 ? m->p + 4096 : m->b + 16384)[17] ^= 1;
    }
    if (m->cancel_call == m->calls) m->cancelled = 1;
    check_survivor(m);
    if (m->fail_call == m->calls) {
        m->failed = 1;
        return -1;
    }
    return 0;
}

static void reset(struct model *m, const struct repair_fixture *f)
{
    memset(m, 0, sizeof(*m));
    m->role = f->role;
    memcpy(m->ap, base_primary, 24576);
    memcpy(m->ab, base_backup, 20480);
    memcpy(m->p, base_primary, 24576);
    memcpy(m->b, base_backup, 20480);
    unsigned char *spans[] = {m->ap, m->ab, m->p, m->b};
    const unsigned lengths[] = {24576, 20480, 24576, 20480};
    for (unsigned i = 0; i < f->count; i++) {
        const struct repair_patch *x = &f->patches[i];
        assert(x->area < 4 && x->offset < lengths[x->area] && x->value <= 255);
        spans[x->area][x->offset] = (unsigned char)x->value;
    }
    memcpy(m->survivor, m->role == 1 ? m->b : m->p, m->role == 1 ? 20480 : 24576);
}

static struct gpt_transport transport(struct model *m)
{
    return (struct gpt_transport){.submit = submit, .can_begin = ready,
        .set_grant = legacy, .stop_requested = stopped, .context = m};
}

#ifdef HAVE_REPAIR
static struct gpt_repair_archive archive(struct model *m, const struct repair_fixture *f)
{
    struct gpt_repair_archive a = {.primary = m->ap, .primary_bytes = 24576,
        .backup = m->ab, .backup_bytes = 20480};
    memcpy(a.primary_sha256, f->psha, 32);
    memcpy(a.backup_sha256, f->bsha, 32);
    return a;
}

static void check_result(struct model *m, const struct gpt_repair_result *r, int accepted)
{
    check_survivor(m);
    assert(r->io.accepted == accepted);
    assert(r->io.needs_recovery == !accepted && r->quarantine_required == !accepted);
    assert(!m->legacy && m->closes == m->arms);
    assert(r->io.grant_attempted == (int)m->arms);
    if (m->arms) assert(r->io.grant_closed == !m->close_error);
    if (accepted) {
        assert(m->calls == 26 && m->writes == 5 && m->flushes == 5);
        assert(m->arms == 1 && m->closes == 1 && m->copies == 5 && !m->active);
        assert(r->io.read_calls == 16 && r->io.completed_steps == 5);
        assert(!memcmp(m->p, m->ap, 24576) && !memcmp(m->b, m->ab, 20480));
    }
}

static struct gpt_repair_result run(struct model *m, const struct repair_fixture *f)
{
    struct gpt_repair_archive a = archive(m, f);
    struct gpt_repair_transport t = {.io = transport(m), .set_repair_grant = grant};
    struct gpt_repair_result r;
    copy_model = m;
    gpt_repair_transaction(&t, (enum gpt_repair_role)m->role, &a, &r);
    copy_model = NULL;
    return r;
}

static unsigned faults(const struct repair_fixture *f)
{
    struct model m;
    struct gpt_repair_result r;
    unsigned controls = 0, stop_checks;
    reset(&m, f);
    r = run(&m, f);
    check_result(&m, &r, 1);
    stop_checks = m.stop_checks;
    for (unsigned call = 1; call <= 26; call++) {
        reset(&m, f);
        m.fail_call = call;
        r = run(&m, f);
        check_result(&m, &r, 0);
        assert(m.calls == call && m.failed);
        controls++;
        if (call >= 5 && call <= 21 && (call - 5) % 4 == 0) {
            unsigned char before[24576];
            reset(&m, f);
            memcpy(before, m.role == 1 ? m.p : m.b, m.role == 1 ? 24576 : 20480);
            m.fail_call = call;
            m.partial_write = 1;
            r = run(&m, f);
            check_result(&m, &r, 0);
            assert(m.calls == call && m.failed);
            if (call == 5 || call == 21)
                assert(memcmp(before, m.role == 1 ? m.p : m.b, m.role == 1 ? 24576 : 20480));
            /* The failed header write can already finish the restoration.
             * Uncertain completion must still retain quarantine. */
            if (call == 21)
                assert(!memcmp(m.p, m.ap, 24576) && !memcmp(m.b, m.ab, 20480));
            controls++;
        }
        if (call <= 4 || call >= 25 || (call >= 7 && (call - 7) % 4 == 0) ||
            (call >= 8 && (call - 8) % 4 == 0)) {
            reset(&m, f);
            m.corrupt_read = call;
            r = run(&m, f);
            check_result(&m, &r, 0);
            assert(m.calls == (call <= 2 ? call + 2 : call));
            controls++;
        }
        reset(&m, f);
        m.cancel_call = call;
        r = run(&m, f);
        check_result(&m, &r, 0);
        assert(m.calls == call && r.io.interrupted);
        controls++;
    }
    /* Every actual stop boundary, including the final check after grant close. */
    for (unsigned check = 1; check <= stop_checks; check++) {
        reset(&m, f);
        m.cancel_check = check;
        r = run(&m, f);
        check_result(&m, &r, 0);
        assert(r.io.interrupted && m.stop_checks >= check);
        controls++;
    }
    for (unsigned copy = 1; copy <= 5; copy++) {
        reset(&m, f);
        m.cancel_copy = copy;
        r = run(&m, f);
        check_result(&m, &r, 0);
        assert(m.calls == 4 + 4 * (copy - 1) && r.io.interrupted);
        controls++;
    }
    for (unsigned preflight = 1; preflight <= 2; preflight++) {
        reset(&m, f);
        m.fail_preflight = preflight;
        r = run(&m, f);
        check_result(&m, &r, 0);
        assert(!m.arms && m.calls == (preflight == 1 ? 0 : 4));
        controls++;
        reset(&m, f);
        m.cancel_preflight = preflight;
        r = run(&m, f);
        check_result(&m, &r, 0);
        assert(!m.arms && m.calls == (preflight == 1 ? 0 : 4) && r.io.interrupted);
        controls++;
    }
    for (unsigned event = 0; event < 4; event++) {
        reset(&m, f);
        if (event == 0) m.arm_error = 1;
        if (event == 1) m.close_error = 1;
        if (event == 2) m.cancel_arm = 1;
        if (event == 3) m.cancel_close = 1;
        r = run(&m, f);
        check_result(&m, &r, 0);
        assert(m.arms == 1 && m.closes == 1);
        assert(m.calls == (event == 0 || event == 2 ? 4 : 26));
        assert(m.active == (event == 1));
        controls++;
    }
    reset(&m, f);
    m.change_victim = 1;
    r = run(&m, f);
    check_result(&m, &r, 0);
    assert(!m.arms && !m.writes && !r.stable_pair);
    return controls + 1;
}

static unsigned admission(const struct repair_fixture *f)
{
    struct model m;
    unsigned controls = 0;
    for (unsigned bad = 0; bad < 15; bad++) {
        reset(&m, f);
        struct gpt_repair_archive a = archive(&m, f);
        struct gpt_repair_transport t = {.io = transport(&m), .set_repair_grant = grant};
        struct gpt_repair_result r;
        const struct gpt_repair_archive *ap = &a;
        const struct gpt_repair_transport *tp = &t;
        switch (bad) {
        case 0: a.primary_sha256[0] ^= 1; break;
        case 1: a.backup_sha256[0] ^= 1; break;
        case 2: a.primary_bytes--; break;
        case 3: a.primary_bytes++; break;
        case 4: a.backup_bytes--; break;
        case 5: a.backup_bytes++; break;
        case 6: a.primary = NULL; break;
        case 7: a.backup = NULL; break;
        case 8: ap = NULL; break;
        case 9: tp = NULL; break;
        case 10: t.io.submit = NULL; break;
        case 11: t.io.can_begin = NULL; break;
        case 12: t.io.stop_requested = NULL; break;
        case 13: t.set_repair_grant = NULL; break;
        case 14: a.primary_bytes = a.backup_bytes = 0; break;
        }
        copy_model = &m;
        gpt_repair_transaction(tp, (enum gpt_repair_role)m.role, ap, &r);
        copy_model = NULL;
        check_result(&m, &r, 0);
        assert(!m.calls && !m.preflights && !m.arms && !r.io.original_verified);
        if (bad < 2) assert(!strcmp(r.io.gate, "archive authentication"));
        controls++;
    }
    /* The old undirected grant may be absent: it is never a repair fallback. */
    reset(&m, f);
    struct gpt_repair_archive a = archive(&m, f);
    struct gpt_repair_transport t = {.io = transport(&m), .set_repair_grant = grant};
    struct gpt_repair_result r;
    t.io.set_grant = NULL;
    copy_model = &m;
    gpt_repair_transaction(&t, (enum gpt_repair_role)m.role, &a, &r);
    copy_model = NULL;
    check_result(&m, &r, 1);
    return controls + 1;
}
#endif

int main(void)
{
    struct model m;
    struct gpt_result old;
    const struct repair_fixture *first = &fixtures[0];
    reset(&m, first);
    struct gpt_transport io = transport(&m);
    gpt_transaction(&io, m.ap, m.ab, first->psha, first->bsha, &old);
    assert(!old.accepted && !m.writes && !m.legacy && !strcmp(old.gate, "fresh original pair"));
    puts("{\"legacy_actual_transaction\":\"refused damaged primary\",\"writes\":0}");
    fflush(stdout);
    unsigned controls = 0;
    for (unsigned i = 0; i < sizeof(fixtures) / sizeof(fixtures[0]); i++) {
        const struct repair_fixture *f = &fixtures[i];
        reset(&m, f);
#ifdef HAVE_REPAIR
        struct gpt_repair_result r = run(&m, f);
        if (r.io.accepted != (int)f->accepted)
            fprintf(stderr, "fixture %s accepted=%d expected=%u gate=%s\n",
                    f->name, r.io.accepted, f->accepted, r.io.gate);
        check_result(&m, &r, (int)f->accepted);
        if (!strncmp(f->name, "archive-", 8)) {
            /* A semantic-negative test must stop at semantic validation, not
             * incidentally refuse later because both live copies are intact. */
            assert(r.io.original_verified && !r.archives_valid);
            assert(!m.calls && !m.preflights && !m.arms && !r.io.read_calls);
        }
        if (!f->accepted) assert(!m.writes && !m.arms);
#else
        gpt_transaction(&io, m.ap, m.ab, f->psha, f->bsha, &old);
        assert(old.accepted && "new surviving-copy repair feature is absent");
#endif
        controls++;
    }
#ifdef HAVE_REPAIR
    unsigned fault_roles = 0;
    for (unsigned i = 0; i < sizeof(fixtures) / sizeof(fixtures[0]); i++) {
        if (!strcmp(fixtures[i].name, "primary-table-and-header-crc-damage") ||
            !strcmp(fixtures[i].name, "backup-table-and-header-crc-damage")) {
            controls += faults(&fixtures[i]);
            controls += admission(&fixtures[i]);
            fault_roles++;
        }
    }
    assert(fault_roles == 2);
#endif
    printf("{\"repair_model\":\"passed\",\"controls\":%u,\"device_actions\":0}\n", controls);
    return 0;
}
