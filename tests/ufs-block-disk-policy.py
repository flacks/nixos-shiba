"""Run the actual sd write-protect function with modeled OF and MODE SENSE I/O."""
import ctypes
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
header = (root / "include/linux/soc/samsung/shiba-ufs.h").read_text()
names = ("shiba_ufs_data_guard_active", "shiba_ufs_controller_matches", "shiba_ufs_block_lun_writable")
functions = []
for name in names:
    m = re.search(r"static inline bool " + name + r"\(.*?\n\}", header, re.S)
    assert m, "Missing policy binding: " + name
    functions.append(m.group())
sd = (root / "drivers/scsi/sd.c").read_text()
wp = re.search(r"static void\nsd_read_write_protect_flag\(.*?\n\}", sd, re.S)
assert wp
source = """#include <stdbool.h>
#include <stdint.h>
#include <string.h>
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
struct device_node { const char *path, *compatible; };
struct device { struct device_node *of_node; };
static const char *machine;
static bool root_armed;
bool shiba_ufs_root_write_enabled(void) { return root_armed; }
static bool of_machine_is_compatible(const char *name) { return !strcmp(machine, name); }
static bool of_device_is_compatible(const struct device_node *node, const char *name)
{ return node && !strcmp(node->compatible, name); }
static const char *of_node_full_name(const struct device_node *node) { return node->path; }
""" + "\n".join(functions) + """
struct Scsi_Host { struct device *dma_dev; };
struct scsi_device {
    struct Scsi_Host *host;
    u64 lun;
    unsigned int sector_size;
    bool skip_ms_page_3f, use_192_bytes_for_3f;
};
struct disk { int ro; };
struct scsi_disk {
    struct scsi_device *device;
    struct disk *disk;
    int write_prot, first_scan;
};
struct scsi_mode_data { unsigned char device_specific; };
static int physical_wp, sense_calls;
#define KERN_NOTICE ""
#define KERN_WARNING ""
#define KERN_DEBUG ""
#define sd_first_printk(...) do {} while (0)
#define sd_printk(...) do {} while (0)
static void set_disk_ro(struct disk *d, int ro) { d->ro = ro; }
static int sd_do_mode_sense(struct scsi_disk *s, int a, int b, unsigned char *p,
                           int n, struct scsi_mode_data *d, void *e)
{
    (void)s; (void)a; (void)b; (void)p; (void)n; (void)e;
    sense_calls++;
    d->device_specific = physical_wp ? 0x80 : 0;
    return 0;
}
""" + wp.group() + """
int check(const char *root, const char *path, const char *compatible,
          uint64_t lun, unsigned int lbs, int device_kind, int wp, int armed)
{
    struct device_node node = { path, compatible };
    struct device dev = { device_kind == 1 ? NULL : &node };
    struct Scsi_Host host = { device_kind == 2 ? NULL : &dev };
    struct scsi_device sdp = { .host=&host, .lun=lun, .sector_size=lbs };
    struct disk disk = { 0 };
    struct scsi_disk sdkp = { .device=&sdp, .disk=&disk, .first_scan=1 };
    unsigned char buffer[256] = { 0 };
    machine = root; physical_wp = wp; sense_calls = 0; root_armed = armed;
    sd_read_write_protect_flag(&sdkp, buffer);
    return disk.ro | (sdkp.write_prot << 1) | (sense_calls << 2);
}
"""
cases = 0
with tempfile.TemporaryDirectory(prefix="shiba-block-disk-") as tmp:
    p = Path(tmp)
    (p / "disk.c").write_text(source)
    for handoff, block, filesystem, root_mode, armed in (
            (0, 0, 0, 0, 0), (1, 0, 0, 0, 0), (1, 1, 0, 0, 0),
            (1, 0, 1, 0, 0), (1, 0, 0, 1, 0), (1, 0, 0, 1, 1)):
        out = p / f"disk-{handoff}-{block}-{filesystem}-{root_mode}-{armed}.so"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-fsanitize=undefined", f"-DCONFIG_SHIBA_UFS_HANDOFF={handoff}",
                        f"-DCONFIG_SHIBA_UFS_BLOCK_WRITE_TEST={block}",
                        f"-DCONFIG_SHIBA_UFS_FILESYSTEM_TEST={filesystem}", str(p / "disk.c"),
                        f"-DCONFIG_SHIBA_UFS_ROOT_WRITE={root_mode}",
                        "-o", str(out)], check=True)
        lib = ctypes.CDLL(str(out))
        lib.check.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                              ctypes.c_uint64, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        for machine in ("google,ZUMA SHIBA", "google,ZUMA HUSKY", "google,shiba"):
            for path in ("/shiba-ufs-handoff/ufs@13200000", "/ufs@13200000", "/shiba-ufs-handoff/ufs@13300000"):
                for compatible in ("google,zumapro-ufs", "samsung,exynos7-ufs"):
                    for lun in (0, 1, 3, 0xc4, 2**64 - 1):
                        for lbs in (512, 4096, 8192):
                            for kind in (0, 1, 2):
                                for physical in (0, 1):
                                    guard = handoff and machine == "google,ZUMA SHIBA"
                                    exempt = ((block or filesystem or (root_mode and armed)) and not kind and lun == 0 and lbs == 4096 and
                                              path == "/shiba-ufs-handoff/ufs@13200000" and
                                              compatible == "google,zumapro-ufs")
                                    forced = guard and not exempt
                                    expected = 3 if forced else 4 | (3 if physical else 0)
                                    result = lib.check(machine.encode(), path.encode(), compatible.encode(),
                                                       lun, lbs, kind, physical, armed)
                                    assert result == expected, (handoff, block, filesystem, machine, path, compatible,
                                                                lun, lbs, kind, physical, result, expected)
                                    cases += 1

core = (root / "drivers/ufs/core/ufshcd.c").read_text()
for name in ("prefix", "block", "extent"):
    wrapper = re.search(r"static bool ufshcd_shiba_" + name + r"_write_allowed\(.*?\n\}", core, re.S)
    assert wrapper and "controller = shiba_ufs_controller_matches(hba->dev);" in wrapper.group()
# scsi_add_host() binds dma_dev to hba->dev, establishing sd's same-controller check.
assert "scsi_add_host(hba->host, hba->dev)" in core
hosts = (root / "include/scsi/scsi_host.h").read_text()
assert "scsi_add_host_with_dma(host, dev, dev)" in hosts
print(json.dumps({"cases": cases, "actual_sd_write_protect_function": True,
                  "actual_controller_and_lun_predicates": True, "physical_wp_preserved": True,
                  "scope": "host UBSan with modeled OF/MODE SENSE; no phone cache or write proof"}))
