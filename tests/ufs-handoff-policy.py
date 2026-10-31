"""Check that UFS topology and mandatory data filtering share an internal switch."""
import ctypes
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import kconfiglib

root = Path(sys.argv[1])
header = (root / "include/linux/soc/samsung/shiba-ufs.h").read_text()
match = re.search(r"static inline bool shiba_ufs_data_guard_active\(.*?\n\}", header, re.S)
assert match, "Handoff must activate the data guard independently of the legacy RO option"
cases = 0
with tempfile.TemporaryDirectory(prefix="shiba-ufs-handoff-") as tmp:
    p = Path(tmp)
    source = p / "guard.c"
    source.write_text("""#include <stdbool.h>
#include <string.h>
#define IS_ENABLED(x) (x)
static const char *machine;
static bool of_machine_is_compatible(const char *name) { return !strcmp(machine, name); }
""" + match.group() + """
int active(const char *name) { machine = name; return shiba_ufs_data_guard_active(); }
""")
    for handoff in (0, 1):
        out = p / ("guard" + str(handoff) + ".so")
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-fsanitize=undefined", "-DCONFIG_SHIBA_UFS_HANDOFF=" + str(handoff),
                        str(source), "-o", str(out)], check=True)
        lib = ctypes.CDLL(str(out))
        lib.active.argtypes = [ctypes.c_char_p]
        for machine in (b"google,ZUMA SHIBA", b"google,shiba", b"google,ZUMA HUSKY", b""):
            assert bool(lib.active(machine)) == bool(handoff and machine == b"google,ZUMA SHIBA")
            cases += 1

    # Parse the actual Shiba storage Kconfig, with only its external prerequisites
    # modeled here. Full-kernel/native normalization remains a separate boundary.
    text = (root / "drivers/soc/samsung/Kconfig").read_text()
    start = text.index("config SHIBA_UFS_TEST_SUPPORTED\n")
    end = text.index("# There is no need to enable these drivers for ARMv8", start)
    block = text[start:end]
    external = {
        "ARM64": "bool", "ARCH_EXYNOS": "bool", "OF": "bool", "DEBUG_KERNEL": "bool",
        "PM_SLEEP": "bool", "SHIBA_USB_HANDOFF": "bool", "SHIBA_BOOT_WDT_HANDOFF": "bool",
        "SCSI_UFS_EXYNOS": "tristate", "PHY_SAMSUNG_UFS": "tristate", "BLK_DEV_SD": "tristate",
        "PINCTRL_EXYNOS": "tristate", "PINCTRL_ZUMA": "bool", "REGULATOR_FIXED_VOLTAGE": "tristate",
        "SCSI_UFS_CRYPTO": "bool", "SCSI_UFS_BSG": "bool", "BLK_DEV_BSG": "bool",
        "CHR_DEV_SG": "tristate", "SCSI_UFSHCD": "tristate", "OF_DYNAMIC": "bool",
    }
    disabled = {"PM_SLEEP", "SCSI_UFS_CRYPTO", "SCSI_UFS_BSG", "BLK_DEV_BSG", "CHR_DEV_SG", "OF_DYNAMIC"}
    stub = "mainmenu \"Shiba storage policy contract\"\n"
    stub += "config MODULES\n\tbool\n\toption modules\n\tdefault y\n"
    stub += "config SHIBA_WDT_CORE_HANDOFF\n\tbool \"core watchdog\"\n\tdefault n\n"
    for name, kind in external.items():
        stub += f"config {name}\n\t{kind} \"{name}\"\n\tdefault {'n' if name in disabled else 'y'}\n"
    config = p / "Kconfig"
    config.write_text(stub + block)

    def kconf():
        return kconfiglib.Kconfig(str(config), warn_to_stderr=False)

    k = kconf()
    assert k.syms["SHIBA_UFS_TEST_SUPPORTED"].str_value == "y"
    assert k.syms["SHIBA_UFS_HANDOFF"].str_value == "n"
    # Hidden topology cannot be turned on without an explicit access policy.
    k.syms["SHIBA_UFS_HANDOFF"].set_value("y")
    assert k.syms["SHIBA_UFS_HANDOFF"].str_value == "n"
    k.syms["SHIBA_UFS_READ_ONLY"].set_value("y")
    assert k.syms["SHIBA_UFS_HANDOFF"].str_value == "y"
    assert k.syms["OF_DYNAMIC"].str_value == "y"
    assert k.syms["SHIBA_UFS_PREFIX_WRITE_TEST"].str_value == "n"
    cases += 6
    for name in external:
        if name == "OF_DYNAMIC":
            continue
        k = kconf()
        k.syms["SHIBA_UFS_READ_ONLY"].set_value("y")
        k.syms[name].set_value("y" if name in disabled else "n")
        # SCSI_UFSHCD was historically required only by the raw-write option;
        # the full kernel derives it from the built-in host dependency.
        if name == "SCSI_UFSHCD":
            continue
        assert k.syms["SHIBA_UFS_READ_ONLY"].str_value == "n", name
        assert k.syms["SHIBA_UFS_HANDOFF"].str_value == "n", name
        cases += 2

    # New profiles are independent, default-off, and cannot combine with a
    # legacy write protocol. Parse all requested mixes in both assignment orders.
    policies = ("SHIBA_UFS_READ_ONLY", "SHIBA_UFS_PREFIX_WRITE_TEST",
                "SHIBA_UFS_BLOCK_WRITE_TEST", "SHIBA_UFS_FILESYSTEM_TEST",
                "SHIBA_UFS_IMAGE_RESTORE_TEST")
    for name in policies:
        assert kconf().syms[name].str_value == "n", name
    for mask in range(1 << len(policies)):
        for order in (policies, tuple(reversed(policies))):
            k = kconf()
            for name in order:
                k.syms[name].set_value("y" if mask & (1 << policies.index(name)) else "n")
            active = {name for name in policies if k.syms[name].str_value == "y"}
            assert len(active - {"SHIBA_UFS_READ_ONLY"}) <= 1, active
            if "SHIBA_UFS_PREFIX_WRITE_TEST" in active or "SHIBA_UFS_IMAGE_RESTORE_TEST" in active:
                assert "SHIBA_UFS_READ_ONLY" in active
            if "SHIBA_UFS_FILESYSTEM_TEST" in active or "SHIBA_UFS_BLOCK_WRITE_TEST" in active:
                assert "SHIBA_UFS_READ_ONLY" not in active
            assert (k.syms["SHIBA_UFS_HANDOFF"].str_value == "y") == bool(active)
            cases += 1
    for policy in ("SHIBA_UFS_FILESYSTEM_TEST", "SHIBA_UFS_IMAGE_RESTORE_TEST"):
        for prerequisite in external:
            if prerequisite == "OF_DYNAMIC":
                continue
            k = kconf()
            if policy == "SHIBA_UFS_IMAGE_RESTORE_TEST":
                k.syms["SHIBA_UFS_READ_ONLY"].set_value("y")
            k.syms[policy].set_value("y")
            assert k.syms[policy].str_value == "y"
            k.syms[prerequisite].set_value("y" if prerequisite in disabled else "n")
            assert k.syms[policy].str_value == "n", (policy, prerequisite)
            cases += 1
        for prerequisite in ("SCSI_UFSHCD", "SCSI_UFS_EXYNOS", "PHY_SAMSUNG_UFS", "BLK_DEV_SD",
                             "PINCTRL_EXYNOS", "REGULATOR_FIXED_VOLTAGE"):
            k = kconf()
            if policy == "SHIBA_UFS_IMAGE_RESTORE_TEST":
                k.syms["SHIBA_UFS_READ_ONLY"].set_value("y")
            k.syms[policy].set_value("y")
            k.syms[prerequisite].set_value("m")
            assert k.syms[policy].str_value == "n", (policy, prerequisite)
            cases += 1

    k = kconf()
    assert k.syms["SHIBA_UFS_BLOCK_WRITE_TEST"].str_value == "n"
    k.syms["SHIBA_UFS_BLOCK_WRITE_TEST"].set_value("y")
    assert k.syms["SHIBA_UFS_BLOCK_WRITE_TEST"].str_value == "y"
    assert k.syms["SHIBA_UFS_HANDOFF"].str_value == "y"
    assert k.syms["SHIBA_UFS_READ_ONLY"].str_value == "n"
    assert k.syms["SHIBA_UFS_PREFIX_WRITE_TEST"].str_value == "n"
    k.syms["SHIBA_UFS_READ_ONLY"].set_value("y")
    assert k.syms["SHIBA_UFS_BLOCK_WRITE_TEST"].str_value == "n"
    assert k.syms["SHIBA_UFS_READ_ONLY"].str_value == "y"
    cases += 7
    for name in external:
        if name == "OF_DYNAMIC":
            continue
        k = kconf()
        k.syms["SHIBA_UFS_BLOCK_WRITE_TEST"].set_value("y")
        k.syms[name].set_value("y" if name in disabled else "n")
        assert k.syms["SHIBA_UFS_BLOCK_WRITE_TEST"].str_value == "n", name
        assert k.syms["SHIBA_UFS_HANDOFF"].str_value == "n", name
        cases += 2
    for name in ("SCSI_UFSHCD", "SCSI_UFS_EXYNOS", "PHY_SAMSUNG_UFS", "BLK_DEV_SD",
                 "PINCTRL_EXYNOS", "REGULATOR_FIXED_VOLTAGE"):
        k = kconf()
        k.syms["SHIBA_UFS_BLOCK_WRITE_TEST"].set_value("y")
        k.syms[name].set_value("m")
        assert k.syms["SHIBA_UFS_BLOCK_WRITE_TEST"].str_value == "n", name
        assert k.syms["SHIBA_UFS_HANDOFF"].str_value == "n", name
        cases += 2

makefile = (root / "drivers/soc/samsung/Makefile").read_text()
assert "obj-$(CONFIG_SHIBA_UFS_HANDOFF) += shiba-ufs-handoff.o" in makefile
assert "obj-$(CONFIG_SHIBA_UFS_READ_ONLY) += shiba-ufs-handoff.o" not in makefile
for file in ("drivers/scsi/sd.c", "drivers/ufs/core/ufshcd.c"):
    assert "shiba_ufs_data_guard_active()" in (root / file).read_text(), file
print(json.dumps({"cases": cases, "actual_C_guard": True, "actual_storage_Kconfig": True,
                  "scope": "host UBSan and parsed storage Kconfig with modeled prerequisites; no hardware"}))
