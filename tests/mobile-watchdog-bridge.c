#include <assert.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include "bridge-core.h"
#ifdef NDEBUG
#error "Watchdog model requires active assertions"
#endif

int main(void)
{
    struct shiba_lease lease;
    assert(shiba_lease_start(&lease, 1000));
    assert(shiba_lease_step(&lease, 1000, SHIBA_NO_COMMAND, false) == SHIBA_PING);
    assert(shiba_lease_step(&lease, 5999, SHIBA_NO_COMMAND, false) == SHIBA_NONE);
    assert(shiba_lease_step(&lease, 6000, SHIBA_NO_COMMAND, false) == SHIBA_PING);
    assert(shiba_lease_step(&lease, 301000, SHIBA_NO_COMMAND, false) == SHIBA_FAIL_STOP);
    assert(shiba_lease_step(&lease, 302000, SHIBA_NO_COMMAND, false) == SHIBA_NONE);

    assert(shiba_lease_start(&lease, 1000));
    assert(shiba_lease_step(&lease, 1001, SHIBA_COMMAND_RELEASE, false) == SHIBA_REJECT);
    assert(lease.state == SHIBA_ACTIVE && lease.deadline_ms == 301000);
    assert(shiba_lease_step(&lease, 1002, SHIBA_COMMAND_RELEASE, true) == SHIBA_RELEASE);
    assert(shiba_lease_step(&lease, 6000, SHIBA_NO_COMMAND, false) == SHIBA_NONE);
    enum shiba_command command = SHIBA_NO_COMMAND;
    uint64_t tick = 0;
    assert(shiba_parse_request("release 123\n", 12, &command, &tick));
    assert(command == SHIBA_COMMAND_RELEASE && tick == 123);
    const char *bad[] = { "", "release\n", "release 01\n", "release -1\n",
        "release 1\nmore", "release 18446744073709551616\n", "release 1" };
    for (size_t i = 0; i < sizeof(bad) / sizeof(bad[0]); i++)
        assert(!shiba_parse_request(bad[i], strlen(bad[i]), &command, &tick));
    assert(shiba_parse_request("abort 7\n", 8, &command, &tick));
    assert(command == SHIBA_COMMAND_ABORT && tick == 7);
    assert(shiba_lease_start(&lease, 1000));
    assert(shiba_lease_step(&lease, 1001, command, true) == SHIBA_ABORT);
    assert(shiba_lease_step(&lease, 1002, SHIBA_COMMAND_RELEASE, true) == SHIBA_NONE);
    char record[512];
    int used = snprintf(record, sizeof(record), "44 (name with ) spaces) S 1");
    for (int field = 5; field <= 21; field++)
        used += snprintf(record + used, sizeof(record) - (size_t)used, " 0");
    used += snprintf(record + used, sizeof(record) - (size_t)used, " 777 0\n");
    struct shiba_proc proc;
    assert(shiba_parse_proc(record, (size_t)used, &proc));
    assert(proc.pid == 44 && proc.ppid == 1 && proc.start_tick == 777);
    assert(shiba_peer_allowed(0, 44, &proc, 777));
    assert(!shiba_peer_allowed(1000, 44, &proc, 777));
    assert(!shiba_peer_allowed(0, 45, &proc, 777));
    assert(!shiba_peer_allowed(0, 44, &proc, 778));
    return 0;
}
