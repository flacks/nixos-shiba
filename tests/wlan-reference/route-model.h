// SPDX-License-Identifier: GPL-2.0-only
/* Read-only local link and viewport checks. No endpoint is mapped. */
enum route_case {
    ROUTE_OK, ROUTE_GEN1, ROUTE_GEN2, ROUTE_BAD_READ, ROUTE_DRIFT,
    ROUTE_PMU, ROUTE_SPEED,
#ifdef HOST_WINDOWS
    WINDOW_IO, WINDOW_DRIFT, WINDOW_ENABLED,
#endif
    ROUTE_END
};
static enum route_case route_case;
static unsigned route_guards, route_reads, route_waits, route_gaps;

#ifdef HOST_ID
#include "id-model.h"
#else
static unsigned route_cases(void)
{
    switch (route_case) {
    case ROUTE_BAD_READ: return 60;
    case ROUTE_DRIFT: return 8;
    case ROUTE_PMU: return 4;
    case ROUTE_SPEED: return 4;
#ifdef HOST_WINDOWS
    case WINDOW_IO: return 108;
    case WINDOW_DRIFT: return 90;
    case WINDOW_ENABLED: return 12;
#endif
    default: return 1;
    }
}

#endif

#ifdef HOST_WINDOWS
/* Reuse the guard, training and ATU0 model around each 18-word sample. */
static unsigned window_reads;
static bool in_window;
static u32 window_read(void *p)
{
    static const u32 words[] = {
        0x60406000, 0x60516051, 1, 2,
        0, 0, 0x60000000, 3, 0x601fffff, 0x20000000, 4,
        4, 0, 0x60200000, 5, 0x602fffff, 0x30000000, 6
    };
    unsigned pass = window_reads / 18, i = window_reads % 18;
    assert(pass < 6 && mapped == 7 && claims == 6 && !id_mapping && !stop_count);
    assert(reset_high == (pass >= 2) && enabled == (pass >= 4));
    assert(idle_reads == (pass < 4 ? pass + 1 : 4) && bridge_count == idle_reads * 7);
    assert(route_reads == (pass < 4 ? 0 : 19 + (pass - 4) * 30));
    assert(route_guards == (pass < 4 ? 0 : 1 + (pass - 4) * 2));
    if (i < 4) assert(p == bridge_page + 8 + i);
    else assert(p == outbound_page + (i < 11 ? 128 + i-4 : 256 + i-11));
    window_reads++;
    in_window = false;
    if (route_case == WINDOW_IO && window_reads == position) return ~0U;
    if (route_case == WINDOW_DRIFT && window_reads == position + 18) return words[i] ^ 1;
    if (route_case == WINDOW_ENABLED && window_reads == (position-1)/2 * 18 + (position%2 ? 6 : 13))
        return BIT(31);
    in_window = i != 17;
    return words[i];
}
#endif

static u32 route_read(void *p)
{
    /* Two passes of eleven guards, eight samples, eleven guards. */
    static const u32 bad_link[] = {0x00100000, 0x00140000, 0x00230000, 0x08130000};
    void *guard_addr[] = {apb + 0x54, apb + 0x2e8, apb + 0x2c8, apb + 0x74,
                          bridge_page + 1, bridge_page + 3, bridge_page + 6, bridge_page + 15,
                          outbound_page + 1, outbound_page + 129, outbound_page + 257};
    static const u32 guard[] = {1, 0, 0x11, 1, 0x00100000, 0x10000, 0, 0x1ff, 0, 0, 0};
    static const u32 atu[] = {0, 0, 0x60000000, 0, 0x60001fff, 0x1000000, 0};
    unsigned i = route_reads++ % 30;
    u32 value;
    assert(route_waits == 1 && poll_count == 6 && route_reads <= 60);
    assert(route_guards == 1U + 2 * (route_reads > 30) + (i >= 19));
    assert(route_gaps == (route_reads > 30));
    if (i < 11 || i >= 19) {
        unsigned j = i < 11 ? i : i - 19;
        assert(p == guard_addr[j]);
        value = guard[j];
    } else if (i == 11) {
        assert(p == bridge_page + 0x80/4);
        value = route_case == ROUTE_GEN1 ? 0x10110000 :
                route_case == ROUTE_GEN2 ? 0x10120000 : 0x10130000;
#ifdef HOST_ID
        value = id_case == ID_WRONG_LINK ? 0x30120000 : 0x30110000;
#endif
        if (route_case == ROUTE_SPEED) value = bad_link[position-1];
    } else {
        assert(p == outbound_page + (i-12));
        value = atu[i-12];
#ifdef HOST_ID
        value = id_fields[i-12];
        if (id_case == ID_WRONG_ATU && i-12 == (position == 1 ? 0 : position))
            value ^= 4;
#endif
    }
    if (route_case == ROUTE_BAD_READ && route_reads == position) return ~0U;
    if (route_case == ROUTE_DRIFT && route_reads == 41 + position) return value ^ 1;
    return value;
}
