/* Actual predicates, public CDBs and state in process RAM only. */
#include "under-test.h"

static unsigned checks;
#define CHECK(value) do { checks++; assert(value); } while (0)

static void write_cdb(unsigned char cdb[16], u64 lba)
{
    memset(cdb, 0, 16);
    cdb[0] = WRITE_16;
    for (unsigned i = 0; i < 8; i++) cdb[9 - i] = (unsigned char)(lba >> (8 * i));
    cdb[13] = 1;
}

static void legacy_regression(void)
{
    static const u64 blocks[] = {62436348, 62436351, 3, 1};
    struct shiba_ufs_gpt_state state = {0};
    unsigned char cdb[16], flush[10] = {SYNCHRONIZE_CACHE};
    if (!IS_ENABLED(CONFIG_SHIBA_UFS_GPT_TEST)) {
        CHECK(!shiba_ufs_gpt_arm_state(&state));
        return;
    }
    CHECK(shiba_ufs_gpt_arm_state(&state));
    for (unsigned i = 0; i < 4; i++) {
        write_cdb(cdb, blocks[i]);
        for (unsigned retry = 0; retry < 4; retry++)
            CHECK(shiba_ufs_gpt_command_allowed(&state, cdb, 16, DMA_TO_DEVICE,
                                               0, 4096, 4096, true, true));
        CHECK(!shiba_ufs_gpt_command_allowed(&state, cdb, 16, DMA_TO_DEVICE,
                                            0, 4096, 4096, true, true));
        for (unsigned retry = 0; retry < 4; retry++)
            CHECK(shiba_ufs_gpt_command_allowed(&state, flush, 10, DMA_NONE,
                                               0, 4096, 0, true, true));
        CHECK(!shiba_ufs_gpt_command_allowed(&state, flush, 10, DMA_NONE,
                                            0, 4096, 0, true, true));
    }
    shiba_ufs_gpt_close_state(&state);
    CHECK(!shiba_ufs_gpt_arm_state(&state));
}

#if HAVE_REPAIR
static const u64 blocks[2][5] = {
    {2, 3, 4, 5, 1},
    {62436347, 62436348, 62436349, 62436350, 62436351},
};

static int allow(struct shiba_ufs_gpt_repair_state *state, const unsigned char *cdb,
                 unsigned length, int direction, u64 lun, unsigned lbs,
                 unsigned bytes, bool controller, bool passthrough)
{
    return shiba_ufs_gpt_repair_command_allowed(state, cdb, length, direction,
                                               lun, lbs, bytes, controller, passthrough);
}

static void denied(struct shiba_ufs_gpt_repair_state *state, const unsigned char *cdb,
                   unsigned length, int direction, u64 lun, unsigned lbs,
                   unsigned bytes, bool controller, bool passthrough)
{
    unsigned char before[sizeof(*state)];
    memcpy(before, state, sizeof(before));
    CHECK(!allow(state, cdb, length, direction, lun, lbs, bytes, controller, passthrough));
    CHECK(!memcmp(before, state, sizeof(before)));
}

static void routing_denials(struct shiba_ufs_gpt_repair_state *state,
                           const unsigned char *cdb, unsigned length, int direction,
                           unsigned bytes)
{
    denied(state, cdb, length, direction, 1, 4096, bytes, true, true);
    denied(state, cdb, length, direction, UINT64_MAX, 4096, bytes, true, true);
    denied(state, cdb, length, direction, 0, 512, bytes, true, true);
    denied(state, cdb, length, direction, 0, 8192, bytes, true, true);
    denied(state, cdb, length, direction, 0, 4096, bytes, false, true);
    denied(state, cdb, length, direction, 0, 4096, bytes, true, false);
}

static void shape_denials(unsigned role)
{
    struct shiba_ufs_gpt_repair_state state = {0};
    unsigned char cdb[32], bad[32], flush[32] = {SYNCHRONIZE_CACHE};
    CHECK(shiba_ufs_gpt_repair_arm_state(&state, role));
    write_cdb(cdb, blocks[role - 1][0]);
    routing_denials(&state, cdb, 16, DMA_TO_DEVICE, 4096);
    for (unsigned direction = 0; direction < 4; direction++)
        if (direction != DMA_TO_DEVICE)
            denied(&state, cdb, 16, direction, 0, 4096, 4096, true, true);
    const unsigned sizes[] = {0, 1, 4095, 8192, UINT32_MAX};
    for (unsigned i = 0; i < sizeof(sizes) / sizeof(sizes[0]); i++)
        denied(&state, cdb, 16, DMA_TO_DEVICE, 0, 4096, sizes[i], true, true);
    for (unsigned length = 0; length <= 32; length++)
        if (length != 16)
            denied(&state, cdb, length, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
    for (unsigned opcode = 0; opcode < 256; opcode++) {
        if (opcode == WRITE_16) continue;
        memcpy(bad, cdb, 16);
        bad[0] = opcode;
        denied(&state, bad, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
    }
    const unsigned fields[] = {1, 10, 11, 12, 13, 14, 15};
    for (unsigned i = 0; i < sizeof(fields) / sizeof(fields[0]); i++)
        for (unsigned value = 0; value < 256; value++) {
            if (value == (fields[i] == 13 ? 1U : 0U)) continue;
            memcpy(bad, cdb, 16);
            bad[fields[i]] = value;
            denied(&state, bad, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
        }
    const u64 offsets[] = {0, 1, 2, 3, 4, 5, 6, 62436346, 62436347,
                           62436348, 62436349, 62436350, 62436351, 62436352, UINT64_MAX};
    for (unsigned i = 0; i < sizeof(offsets) / sizeof(offsets[0]); i++) {
        if (offsets[i] == blocks[role - 1][0]) continue;
        write_cdb(bad, offsets[i]);
        denied(&state, bad, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
    }
    denied(&state, flush, 10, DMA_NONE, 0, 4096, 0, true, true);
    CHECK(allow(&state, cdb, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true));
    routing_denials(&state, flush, 10, DMA_NONE, 0);
    for (unsigned field = 1; field < 10; field++)
        for (unsigned value = 1; value < 256; value++) {
            memcpy(bad, flush, 10);
            bad[field] = value;
            denied(&state, bad, 10, DMA_NONE, 0, 4096, 0, true, true);
        }
    for (unsigned length = 0; length <= 32; length++)
        if (length != 10)
            denied(&state, flush, length, DMA_NONE, 0, 4096, 0, true, true);
    for (unsigned opcode = 0; opcode < 256; opcode++) {
        if (opcode == SYNCHRONIZE_CACHE) continue;
        memcpy(bad, flush, 10);
        bad[0] = opcode;
        denied(&state, bad, 10, DMA_NONE, 0, 4096, 0, true, true);
    }
    for (unsigned direction = 0; direction < 4; direction++)
        if (direction != DMA_NONE)
            denied(&state, flush, 10, direction, 0, 4096, 0, true, true);
    denied(&state, flush, 10, DMA_NONE, 0, 4096, 1, true, true);
}

static void sequence(unsigned role, unsigned admissions)
{
    struct shiba_ufs_gpt_repair_state state = {0}, latched;
    unsigned char cdb[16], flush[10] = {SYNCHRONIZE_CACHE};
    write_cdb(cdb, blocks[role - 1][0]);
    denied(&state, cdb, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
    CHECK(shiba_ufs_gpt_repair_arm_state(&state, role));
    CHECK(!shiba_ufs_gpt_repair_arm_state(&state, role));
    CHECK(!shiba_ufs_gpt_repair_arm_state(&state, role == 1 ? 2 : 1));
    for (unsigned step = 0; step < 5; step++) {
        for (unsigned other = 0; other < 5; other++) {
            if (other == step) continue;
            write_cdb(cdb, blocks[role - 1][other]);
            denied(&state, cdb, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
        }
        write_cdb(cdb, blocks[role - 1][step]);
        for (unsigned retry = 0; retry < admissions; retry++)
            CHECK(allow(&state, cdb, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true));
        if (admissions == 4)
            denied(&state, cdb, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
        for (unsigned retry = 0; retry < admissions; retry++)
            CHECK(allow(&state, flush, 10, DMA_NONE, 0, 4096, 0, true, true));
        if (admissions == 4)
            denied(&state, flush, 10, DMA_NONE, 0, 4096, 0, true, true);
        denied(&state, cdb, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
        CHECK(state.role == (enum shiba_ufs_gpt_repair_role)role);
    }
    latched = state;
    shiba_ufs_gpt_repair_close_state(&state);
    CHECK(state.used && !state.armed && state.role == latched.role && state.step == latched.step);
    CHECK(!memcmp(state.writes, latched.writes, sizeof(state.writes)));
    CHECK(!memcmp(state.flushes, latched.flushes, sizeof(state.flushes)));
    CHECK(!shiba_ufs_gpt_repair_arm_state(&state, SHIBA_UFS_GPT_REPAIR_PRIMARY));
    CHECK(!shiba_ufs_gpt_repair_arm_state(&state, SHIBA_UFS_GPT_REPAIR_BACKUP));
    denied(&state, cdb, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
    denied(&state, flush, 10, DMA_NONE, 0, 4096, 0, true, true);
}

static void arm_denials(void)
{
    for (unsigned dirty = 0; dirty < 16; dirty++) {
        struct shiba_ufs_gpt_repair_state state = {0};
        unsigned role = SHIBA_UFS_GPT_REPAIR_PRIMARY;
        if (dirty == 0) role = SHIBA_UFS_GPT_REPAIR_NONE;
        if (dirty == 1) role = 3;
        if (dirty == 2) role = UINT32_MAX;
        if (dirty == 3) state.used = true;
        if (dirty == 4) state.armed = true;
        if (dirty == 5) state.role = SHIBA_UFS_GPT_REPAIR_BACKUP;
        if (dirty >= 6) {
            if (dirty < 11) state.writes[dirty - 6] = 1;
            else state.flushes[dirty - 11] = 1;
        }
        CHECK(!shiba_ufs_gpt_repair_arm_state(&state, role));
    }
    struct shiba_ufs_gpt_repair_state state = {.step = 1};
    CHECK(!shiba_ufs_gpt_repair_arm_state(&state, SHIBA_UFS_GPT_REPAIR_PRIMARY));
    memset(&state, 0, sizeof(state));
    shiba_ufs_gpt_repair_close_state(&state);
    CHECK(state.used && !state.armed && state.role == SHIBA_UFS_GPT_REPAIR_NONE);
    CHECK(!shiba_ufs_gpt_repair_arm_state(&state, SHIBA_UFS_GPT_REPAIR_PRIMARY));
    CHECK(!shiba_ufs_gpt_repair_arm_state(&state, SHIBA_UFS_GPT_REPAIR_BACKUP));
}

static void state_denials(unsigned role)
{
    for (unsigned bad = 0; bad < 6; bad++) {
        struct shiba_ufs_gpt_repair_state state = {0};
        unsigned char cdb[16];
        CHECK(shiba_ufs_gpt_repair_arm_state(&state, role));
        if (bad == 0) state.used = false;
        if (bad == 1) state.armed = false;
        if (bad == 2) state.role = SHIBA_UFS_GPT_REPAIR_NONE;
        if (bad == 3) state.role = 3;
        if (bad == 4) state.step = 5;
        if (bad == 5) state.step = UINT32_MAX;
        write_cdb(cdb, blocks[role - 1][0]);
        denied(&state, cdb, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
    }
}
#endif

int main(void)
{
    legacy_regression();
#if HAVE_REPAIR
    CHECK(!!shiba_ufs_gpt_repair_profile_active() == IS_ENABLED(CONFIG_REPAIR_EXPECT_ACTIVE));
    if (!shiba_ufs_gpt_repair_profile_active()) {
        struct shiba_ufs_gpt_repair_state state = {0};
        unsigned char cdb[16];
        CHECK(!shiba_ufs_gpt_repair_arm_state(&state, SHIBA_UFS_GPT_REPAIR_PRIMARY));
        CHECK(!shiba_ufs_gpt_repair_arm_state(&state, SHIBA_UFS_GPT_REPAIR_BACKUP));
        state.used = state.armed = true;
        state.role = SHIBA_UFS_GPT_REPAIR_PRIMARY;
        write_cdb(cdb, 2);
        denied(&state, cdb, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true);
    } else {
        for (unsigned role = 1; role <= 2; role++) {
            sequence(role, 1);
            sequence(role, 4);
            shape_denials(role);
            state_denials(role);
        }
        arm_denials();
    }
    printf("{\"repair_policy\":\"passed\",\"checks\":%u,\"device_actions\":0}\n", checks);
#else
    struct shiba_ufs_gpt_state state = {0};
    unsigned char cdb[16];
    CHECK(shiba_ufs_gpt_arm_state(&state));
    write_cdb(cdb, 2);
    int allowed = shiba_ufs_gpt_command_allowed(&state, cdb, 16, DMA_TO_DEVICE,
                                               0, 4096, 4096, true, true);
    printf("{\"actual_old_policy_first_primary_lba2_allowed\":%d,\"writes\":0}\n", allowed);
    fflush(stdout);
    CHECK(allowed && "role-directed primary repair is absent");
#endif
    return 0;
}
