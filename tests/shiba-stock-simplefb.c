// SPDX-License-Identifier: GPL-2.0-only
/* Included by the two-sample display handoff harness. */
#define __initdata
#define PLATFORM_DEVID_NONE -1
#define FDT_ERR_NOTFOUND 1
#define DEFINE_RES_MEM(base, size) {base, base + size - 1, IORESOURCE_MEM}
#define PTR_ERR_OR_ZERO(p) ((p) == NULL ? -EBUSY : 0)
#define PAGE_ALIGN(n) (((n) + 4095UL) & ~4095UL)
typedef unsigned long phys_addr_t;
struct simplefb_platform_data {
    u32 width, height, stride;
    const char *format;
};
static struct platform_device { int id; } panel;
static unsigned int registered;
static void *initial_boot_params = &panel;
static unsigned long of_get_flat_dt_root(void) { return 7; }
static int of_flat_dt_is_compatible(unsigned long root, const char *match) {
    assert(root == 7 && !strcmp(match, "google,ZUMA SHIBA"));
    return fault != 14;
}
static const char *of_flat_dt_get_machine_name(void) {
    return fault == 15 ? "other board" : "ZUMA SHIBA MP based on ZUMA";
}
static int fdt_path_offset(void *tree, const char *path) {
    assert(tree == &panel);
    if (!strcmp(path, "/chosen/framebuffer"))
        return fault == 16 ? 37 : -FDT_ERR_NOTFOUND;
    assert(!strcmp(path, "/reserved-memory/splash@fac00000"));
    return fault == 17 ? 42 : -FDT_ERR_NOTFOUND;
}
static bool memblock_is_region_memory(phys_addr_t base, phys_addr_t size) {
    assert(base == 0xfac00000 && size == 0x9e4000);
    return fault != 18;
}
static bool memblock_is_map_memory(phys_addr_t base) {
    assert(base == 0xfac00000);
    return fault != 19;
}
static bool memblock_is_region_reserved(phys_addr_t base, phys_addr_t size) {
    assert(base == 0xfac00000 && size == 0x9e4000);
    return fault == 20;
}
static int memblock_mark_nomap(phys_addr_t base, phys_addr_t size) {
    assert(base == 0xfac00000 && size == 0x9e4000);
    assert(fault < 13 || fault >= 21);
    return fault == 21 ? -ENOMEM : 0;
}
static struct platform_device *platform_device_register_resndata(
        void *parent, const char *name, int id, const struct resource *res,
        unsigned int count, const void *data, size_t len) {
    const struct simplefb_platform_data *pd = data;
    assert(!parent && !strcmp(name, "simple-framebuffer") && id == -1);
    assert(count == 1 && res->start == 0xfac00000 && res->end == 0xfb5e33ff);
    assert(len == sizeof(*pd) && pd->width == 1080 && pd->height == 2400);
    assert(pd->stride == 4320 && !strcmp(pd->format, "a8r8g8b8"));
    assert(write_count == 1 && registered == 0);
    registered++;
    return fault == 24 ? NULL : &panel;
}
