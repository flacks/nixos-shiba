/* Actual kernel policy body; only CDB and kernel object boundaries are modeled. */
#include "under-test.h"

static unsigned checks, cases;
#define CHECK(value) do { checks++; if (!(value)) { \
    fprintf(stderr, "check failed at line %u: %s\n", __LINE__, #value); exit(1); \
} } while (0)

static void write_cdb(unsigned char cdb[16], u64 lba)
{
    memset(cdb, 0, 16);
    cdb[0] = WRITE_16;
    cdb[13] = 1;
    for (unsigned i = 0; i < 8; i++) cdb[9 - i] = lba >> (i * 8);
}

static bool write_block(struct shiba_ufs_gpt_repair_state *state, u64 lba)
{
    unsigned char cdb[16];
    write_cdb(cdb, lba);
    return shiba_ufs_gpt_repair_command_allowed(state, cdb, 16, DMA_TO_DEVICE,
                                              0, 4096, 4096, true, true);
}

static bool flush(struct shiba_ufs_gpt_repair_state *state)
{
    unsigned char cdb[10] = { SYNCHRONIZE_CACHE };
    return shiba_ufs_gpt_repair_command_allowed(state, cdb, 10, DMA_NONE,
                                              0, 4096, 0, true, true);
}

int main(void)
{
    struct shiba_ufs_gpt_repair_state state, before;
    bool narrowed = IS_ENABLED(CONFIG_SHIBA_UFS_GPT_ROLLBACK_TEST);
    unsigned steps = narrowed ? 2 : 5;
    bool active = IS_ENABLED(CONFIG_ROLLBACK_EXPECT_ACTIVE);
    CHECK(shiba_ufs_gpt_repair_profile_active() == active);
    CHECK(shiba_ufs_gpt_rollback_profile_active() == (active && narrowed));
    if (!active) {
        memset(&state, 0, sizeof(state)); before = state;
        CHECK(!shiba_ufs_gpt_repair_arm_state(&state, SHIBA_UFS_GPT_REPAIR_PRIMARY));
        CHECK(!memcmp(&state, &before, sizeof(state)));
        CHECK(!write_block(&state, 3) && !flush(&state));
        puts("{\"inactive\":true,\"device_actions\":0}");
        return 0;
    }
    for (unsigned role = 1; role <= 2; role++) {
        const u64 rollback_primary[] = { 3, 1 }, rollback_backup[] = { 62436348, 62436351 };
        const u64 legacy_primary[] = { 2, 3, 4, 5, 1 };
        const u64 legacy_backup[] = { 62436347, 62436348, 62436349, 62436350, 62436351 };
        const u64 *blocks = narrowed ? (role == 1 ? rollback_primary : rollback_backup) :
                                     (role == 1 ? legacy_primary : legacy_backup);
        memset(&state, 0, sizeof(state));
        CHECK(shiba_ufs_gpt_repair_arm_state(&state, role));
        CHECK(!shiba_ufs_gpt_repair_arm_state(&state, 3 - role));
        CHECK(!flush(&state));
        for (unsigned i = 0; i < steps; i++) {
            if (i + 1 < steps) CHECK(!write_block(&state, blocks[i + 1]));
            for (unsigned retry = 0; retry < 4; retry++) CHECK(write_block(&state, blocks[i]));
            CHECK(!write_block(&state, blocks[i]));
            for (unsigned retry = 0; retry < 4; retry++) CHECK(flush(&state));
            CHECK(!flush(&state));
            CHECK(!write_block(&state, blocks[i]));
            CHECK(state.writes[i] == 4 && state.flushes[i] == 4);
            cases++;
        }
        before = state;
        shiba_ufs_gpt_repair_close_state(&state);
        CHECK(state.used && !state.armed && state.role == (enum shiba_ufs_gpt_repair_role)role);
        CHECK(!memcmp(state.writes, before.writes, sizeof(state.writes)) &&
              !memcmp(state.flushes, before.flushes, sizeof(state.flushes)));
        CHECK(!shiba_ufs_gpt_repair_arm_state(&state, 3 - role));
        CHECK(!write_block(&state, blocks[steps - 1]) && !flush(&state));
        for (unsigned bad = 0; bad < 33; bad++) {
            unsigned char cdb[16];
            int direction = DMA_TO_DEVICE;
            unsigned length = 16, lbs = 4096, payload = 4096;
            u64 lun = 0;
            bool controller = true, passthrough = true;
            memset(&state, 0, sizeof(state));
            CHECK(shiba_ufs_gpt_repair_arm_state(&state, role));
            write_cdb(cdb, blocks[0]);
            if (bad < 16) cdb[bad] ^= 1;
            else switch (bad) {
            case 16: length = 10; break;
            case 17: length = 15; break;
            case 18: direction = DMA_NONE; break;
            case 19: lun = 1; break;
            case 20: lun = 7; break;
            case 21: lbs = 512; break;
            case 22: payload = 0; break;
            case 23: payload = 8192; break;
            case 24: controller = false; break;
            case 25: passthrough = false; break;
            case 26: write_cdb(cdb, 0); break;
            case 27: write_cdb(cdb, role == 1 ? 62436348 : 3); break;
            case 28: write_cdb(cdb, 2449894); break;
            case 29: state.step = steps; break;
            case 30: state.armed = false; break;
            case 31: state.used = false; break;
            case 32: state.role = SHIBA_UFS_GPT_REPAIR_NONE; break;
            }
            before = state;
            CHECK(!shiba_ufs_gpt_repair_command_allowed(&state, cdb, length, direction, lun,
                                                       lbs, payload, controller, passthrough));
            CHECK(!memcmp(&state, &before, sizeof(state)));
            cases++;
        }
        for (unsigned byte = 1; byte < 10; byte++) {
            unsigned char cdb[10] = { SYNCHRONIZE_CACHE };
            memset(&state, 0, sizeof(state));
            CHECK(shiba_ufs_gpt_repair_arm_state(&state, role));
            CHECK(write_block(&state, blocks[0]));
            cdb[byte] = 1; before = state;
            CHECK(!shiba_ufs_gpt_repair_command_allowed(&state, cdb, 10, DMA_NONE, 0, 4096, 0, true, true));
            CHECK(!memcmp(&state, &before, sizeof(state)));
            CHECK(!write_block(&state, blocks[1]));
            cases++;
        }
    }
    printf("{\"checks\":%u,\"cases\":%u,\"steps\":%u,\"rollback\":%s}\n", checks, cases, steps,
           narrowed ? "true" : "false");
    return 0;
}
