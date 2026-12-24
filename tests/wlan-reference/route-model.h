// SPDX-License-Identifier: GPL-2.0-only
/* Read-only local link and viewport checks. No endpoint is mapped. */
enum route_case {
    ROUTE_OK, ROUTE_GEN1, ROUTE_GEN2, ROUTE_BAD_READ, ROUTE_DRIFT,
    ROUTE_PMU, ROUTE_SPEED, ROUTE_END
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
    default: return 1;
    }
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
