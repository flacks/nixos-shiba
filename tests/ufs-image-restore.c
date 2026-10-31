#include <assert.h>
#include <stdlib.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "../tools/shiba-ufs-image-core.h"

#define TEST_BYTES 67108864U
#define TEST_CHUNK 65536U
#define TEST_CHUNKS 1024U
struct fixture {
    unsigned char *media;
    void *io_buffer;
    unsigned before, writes, flushes, after, gates;
    int stop, stop_phase, stop_gate, fail_gate, fault_phase, drop_write, corrupt;
    unsigned stop_index, fault_index;
};
extern void policy_reset(void);
extern int policy_accept(const unsigned char *, unsigned, int, unsigned);
static int stopping(void *context) { return ((struct fixture *)context)->stop; }
static void reset(struct fixture *f)
{
    unsigned char *media = f->media;
    memset(f, 0, sizeof(*f));
    f->media = media;
    memset(media, 0x5a, TEST_BYTES);
    policy_reset();
}
static const unsigned char original_sha[32] = {
    0x1c,0x53,0x86,0x00,0x5b,0x9c,0xc6,0x38,0x33,0xa7,0xca,0xc9,0xee,0x92,0x80,0x40,
    0xd0,0x5d,0x41,0x28,0xb8,0x17,0x15,0xd8,0x93,0xf2,0xe2,0xfb,0x2a,0x33,0x91,0xb7
};
static const unsigned char cipher_sha[32] = {
    0x10,0x3f,0x23,0xa1,0x54,0x01,0xa7,0x01,0xb7,0x35,0x87,0x90,0x2f,0x16,0xe3,0xb5,
    0xb3,0xbf,0x38,0xa0,0x39,0xd5,0xc9,0x4b,0x67,0x5a,0x9a,0x8e,0x84,0xdb,0xd5,0xb5
};
static int ready(void *context)
{
    struct fixture *f = context;
    f->gates++;
    if (f->stop_gate == (int)f->gates) f->stop = 1;
    return f->fail_gate != (int)f->gates;
}
static int submit(void *context, const char *phase, const unsigned char *cdb,
                  unsigned n, int direction, void *buffer, unsigned bytes)
{
    struct fixture *f = context;
    unsigned long long lba = 0;
    unsigned count = 0, index;
    assert(!cdb[1]);
    if (!strcmp(phase, "restore-flush")) {
        assert(n == 10 && cdb[0] == 0x35 && direction == SG_DXFER_NONE && !bytes && !buffer);
        for (unsigned i = 1; i < n; i++) assert(!cdb[i]);
        assert(f->writes == TEST_CHUNKS && !f->after && !f->flushes);
        assert(policy_accept(cdb, n, direction, bytes));
        f->flushes++;
        return f->fault_phase == 3 ? -1 : 0;
    }
    assert(n == 16 && bytes == TEST_CHUNK && !cdb[14] && !cdb[15]);
    assert(((uintptr_t)buffer & 4095) == 0);
    if (!f->io_buffer) f->io_buffer = buffer;
    assert(f->io_buffer == buffer);
    for (unsigned i = 2; i < 10; i++) lba = (lba << 8) | cdb[i];
    for (unsigned i = 10; i < 14; i++) count = (count << 8) | cdb[i];
    assert(count == 16 && lba >= 153478 && lba + count <= 169862 && (lba - 153478) % count == 0);
    index = (unsigned)((lba - 153478) / 16);
    if (!strcmp(phase, "restore-write")) {
        assert(cdb[0] == 0x8a && direction == SG_DXFER_TO_DEV && f->gates == 2);
        assert(f->before == (f->fault_phase == 1 ? f->fault_index + 1 : TEST_CHUNKS));
        assert(f->writes == index && !f->flushes && !f->after);
        assert(policy_accept(cdb, n, direction, bytes));
        f->writes++;
        if (!(f->fault_phase == 2 && f->fault_index == index && f->drop_write))
            memcpy(f->media + index * TEST_CHUNK, buffer, bytes);
        if (f->corrupt && index == (TEST_CHUNKS - 1)) f->media[0] ^= 1;
        if (f->stop_phase == 2 && f->stop_index == index) f->stop = 1;
        if (f->fault_phase == 2 && f->fault_index == index) return -1;
    } else {
        assert(cdb[0] == 0x88 && direction == SG_DXFER_FROM_DEV);
        if (!strcmp(phase, "before-read")) {
            assert(f->before == index && !f->writes && f->gates == 1);
            f->before++;
            if (f->stop_phase == 1 && f->stop_index == index) f->stop = 1;
        } else {
            assert(!strcmp(phase, "after-read") && f->after == index && f->flushes == 1);
            f->after++;
        }
        memcpy(buffer, f->media + index * TEST_CHUNK, bytes);
        if ((f->fault_phase == 1 && !strcmp(phase, "before-read")) ||
            (f->fault_phase == 4 && !strcmp(phase, "after-read")))
            if (f->fault_index == index) return -1;
    }
    return 0;
}
int main(void)
{
    unsigned char *original = aligned_alloc(4096, TEST_BYTES);
    struct fixture f = { .media = malloc(TEST_BYTES) };
    struct image_restore_result r;
    struct image_restore_transport t = { .submit = submit, .can_begin = ready,
        .stop_requested = stopping, .context = &f };
    assert(original && f.media);
    memset(original, 0xa5, TEST_BYTES);
    reset(&f);
    image_restore_transaction(&t, original, original_sha, cipher_sha, &r);
    assert(r.accepted && r.original_verified && r.persistence_proven && r.restored);
    assert(r.before_read_ok && r.before_matches && r.after_read_ok && r.after_matches && r.flush_ok);
    assert(r.write_commands == TEST_CHUNKS && r.write_successes == TEST_CHUNKS && !r.interrupted);
    assert(f.before == TEST_CHUNKS && f.writes == TEST_CHUNKS && f.flushes == 1 && f.after == TEST_CHUNKS && f.gates == 2);
    assert(!memcmp(r.before_sha, cipher_sha, 32) && !memcmp(r.after_sha, original_sha, 32));
    assert(!memcmp(f.media, original, TEST_BYTES));

    /* Lost persistence evidence must not suppress original-image restoration. */
    reset(&f);
    image_restore_transaction(&t, original, original_sha, NULL, &r);
    assert(!r.accepted && !r.persistence_proven && r.restored);
    reset(&f);
    image_restore_transaction(&t, original, original_sha, original_sha, &r);
    assert(!r.accepted && !r.before_matches && r.before_read_ok && r.restored);

    for (int phase = 1; phase <= 4; phase++) {
        for (unsigned edge = 0; edge < 2; edge++) {
            reset(&f); f.fault_phase = phase; f.fault_index = edge ? (TEST_CHUNKS - 1) : 0;
            image_restore_transaction(&t, original, original_sha, cipher_sha, &r);
            assert(!r.accepted && f.writes == TEST_CHUNKS && f.flushes == 1);
            if (phase == 1) assert(r.restored && !r.before_read_ok && !r.persistence_proven);
            if (phase == 2) assert(r.write_successes == (TEST_CHUNKS - 1) && r.after_matches && !r.restored);
            if (phase == 3) assert(!r.flush_ok && r.after_matches && !r.restored);
            if (phase == 4) assert(!r.after_read_ok && !r.restored);
        }
    }
    reset(&f); f.fault_phase = 2; f.fault_index = 31; f.drop_write = 1;
    image_restore_transaction(&t, original, original_sha, cipher_sha, &r);
    assert(!r.accepted && !r.after_matches && r.write_successes == (TEST_CHUNKS - 1) && f.writes == TEST_CHUNKS);
    reset(&f); f.corrupt = 1;
    image_restore_transaction(&t, original, original_sha, cipher_sha, &r);
    assert(!r.accepted && !r.after_matches && r.write_successes == TEST_CHUNKS);

    for (int gate = 1; gate <= 2; gate++) {
        reset(&f); f.fail_gate = gate;
        image_restore_transaction(&t, original, original_sha, cipher_sha, &r);
        assert(!r.accepted && !r.write_commands && f.gates == (unsigned)gate);
    }
    reset(&f); original[0] ^= 1;
    image_restore_transaction(&t, original, original_sha, cipher_sha, &r);
    assert(!r.accepted && !r.original_verified && !f.gates && !f.before && !f.writes);
    original[0] ^= 1;

    reset(&f); f.stop_gate = 2;
    image_restore_transaction(&t, original, original_sha, cipher_sha, &r);
    assert(r.interrupted && !r.accepted && !r.write_commands && f.before == TEST_CHUNKS && f.gates == 2);

    reset(&f); f.stop = 1;
    image_restore_transaction(&t, original, original_sha, cipher_sha, &r);
    assert(r.interrupted && !r.accepted && !r.write_commands && !f.before && !f.gates);

    reset(&f); f.stop_phase = 1; f.stop_index = 0;
    image_restore_transaction(&t, original, original_sha, cipher_sha, &r);
    assert(r.interrupted && !r.accepted && !r.write_commands && f.before == 1);

    reset(&f); f.stop_phase = 2; f.stop_index = 0;
    image_restore_transaction(&t, original, original_sha, cipher_sha, &r);
    assert(r.interrupted && !r.accepted && r.restored && r.write_commands == TEST_CHUNKS);
    assert(f.writes == TEST_CHUNKS && f.flushes == 1 && f.after == TEST_CHUNKS);
    assert(!memcmp(f.media, original, TEST_BYTES));
    free(original); free(f.media);
#ifdef IMAGE_NATIVE_MODEL
    puts("whole-image RAM transaction: success/cancellation/retired-error cases passed; no kernel admission model");
#else
    puts("whole-image RAM transaction: success/cancellation/retired-error cases passed against actual kernel policy");
#endif
    return 0;
}
