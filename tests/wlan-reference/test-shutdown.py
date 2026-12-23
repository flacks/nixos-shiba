# SPDX-License-Identifier: GPL-2.0-only
"""Compile the shutdown overlay against a fake PMU and validate the serial parser."""
from pathlib import Path
import subprocess
import sys
import tempfile

from shutdown_overlay import instrument
from shutdown_trace import RESTART, read_events

here = Path(__file__).parent
source = (here / "shutdown-observer.c").read_text()
assert not any(op in source for op in ("writel", "writeb", "regmap_write", "regmap_update_bits"))
body = "\n".join(line for line in source.splitlines() if not line.startswith("#include"))
core = r"""
static void power(unsigned state)
{
    printf("[dhd][wlan]wifi_platform_set_power = %u, delay: 10 msec\n", state);
    printf("[dhd][wlan]wifi_platform_set_power = %u, sleep done: 10 msec\n", state);
}
#define blocking_notifier_call_chain(list, mode, arg) do { power(0); word = 0x4c1; } while (0)
void kernel_restart_prepare(char *cmd)
{
	blocking_notifier_call_chain(&reboot_notifier_list, SYS_RESTART, cmd);
        word = 0x4c0;
}
#define do_kernel_restart_prepare() assert(word == 0x4c0)
#define syscore_shutdown() do { word = 0xc0; } while (0)
void kernel_restart(char *cmd)
{
	kernel_restart_prepare(cmd);
	do_kernel_restart_prepare();
	syscore_shutdown();
	if (!cmd)
                return;
        printf("reboot: Restarting system with command '%s'\n", cmd);
}
"""
cases = r"""
int main(void)
{
    for (fail = 1; fail <= 11; fail++) {
        assert(shiba_off_init() == -ENODEV);
        shiba_off_sample("bootloader", "enter");
        assert(!mapped && !reads && !node.refs && !pmu.refs);
    }
    fail = 0;
    word = 0xc0;
    assert(!shiba_off_init() && mapped == 1 && !node.refs && !pmu.refs);
    shiba_off_sample(NULL, "enter");
    shiba_off_sample("recovery", "enter");
    assert(reads == 1);
    power(1);
    word = 0x401;
    kernel_restart("bootloader");
    assert(reads == 5);
}
"""
for bad in (core + core, core.replace("syscore_shutdown();", "")):
    try:
        instrument(bad)
    except ValueError:
        continue
    raise AssertionError("Ambiguous or missing hook accepted")
result = subprocess.run([sys.executable, "-B", here / "shutdown_overlay.py"],
                        input=core.encode(), capture_output=True)
assert result.returncode != 0 and not result.stdout and b"Expected kernel/reboot.c" in result.stderr
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "shutdown"
    code = instrument(core).replace('#include "shutdown-observer.h"', '')
    subprocess.run(["cc", "-Wall", "-Werror", "-O2", "-x", "c", "-", "-o", exe],
                   input=(here / "pmu-model.h").read_text() + (here / "shutdown-observer.h").read_text()
                   + body + code + cases, text=True, check=True)
    rows = subprocess.check_output([exe]).splitlines()

assert read_events([RESTART, b"unrelated"] + [b"[   1.0] " + row + b"\r\n" for row in rows]) == [
    0xc0, 0x401, 0x4c1, 0x4c0, 0xc0]
invalid = [rows[:i] + rows[i + 1:] for i in range(len(rows))]
invalid.extend([rows * 2, rows[:3] + rows[4:6] + rows[3:4] + rows[6:],
                [b"shiba-off init ffffffff"] + rows[1:], rows[:-1] + [b"reboot: Restarting system"]])
for bad in invalid:
    try:
        read_events(bad)
    except ValueError:
        continue
    raise AssertionError("Malformed shutdown trace accepted")
print("WLAN shutdown passed 11 setup failures, five reads, restart filters and power ordering.")

# Use an invalid value for every other register in the synthetic debugfs file.
reader = (here.parents[1] / "tools/shiba-wlan-pmu.pl").read_text().replace("'/sys/", "'sys/")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "sys"
    dt = root / "firmware/devicetree/base"
    port = dt / "pcie@13120000"
    port.mkdir(parents=True)
    (dt / "compatible").write_bytes(b"google,ZUMA SHIBA\0google,ZUMA\0")
    (port / "compatible").write_bytes(b"samsung,exynos-pcie-rc\0")
    (port / "pmu-offset").write_bytes(bytes.fromhex("00003ec8"))
    pmu = root / "kernel/debug/regmap/15460000.system-controller-pmu_regs"
    pmu.mkdir(parents=True)
    offsets = "810 1220 1244 1520 1544 2a84 3b44 3eb0 3ec0 3ec8".split()
    layout = "".join(f"{v}-{v}\n" for v in offsets)
    (pmu / "range").write_text(layout)
    regs = pmu / "registers"
    prefix = "xxxx: XXXXXXXX\n" * 9

    def probe(line, mode=0o400, valid=False):
        regs.unlink(missing_ok=True)
        regs.write_text(prefix + line)
        regs.chmod(mode)
        result = subprocess.run(["perl", "-"], input=reader, text=True, cwd=tmp, capture_output=True)
        assert (result.returncode == 0) == valid, result.stderr
        assert result.stdout == (line * 2 if valid else "")

    good = "3ec8: 000004c0\n"
    probe(good, valid=True)
    probe(good, mode=0o600)
    for line in ("3ec8: ffffffff\n", "3ec8: XXXXXXXX\n", "3ec0: 000000c0\n", good[:-1]):
        probe(line)
    (pmu / "range").write_text(layout.replace("3ec0-3ec0\n", ""))
    probe(good)
    (pmu / "range").write_text(layout)
    (port / "pmu-offset").write_bytes(bytes.fromhex("00003ecc"))
    probe(good)
print("WLAN PMU reader passed the exact layout and seven rejection cases.")
