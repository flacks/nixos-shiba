#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the v2 or embedded v4 packer without attaching a phone."""
import hashlib
import json
import lzma
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

tick_pair = ("--phosh-wifi-tickless", "--phosh-wifi-periodic")
gpu_meter_trial = "--phosh-wifi-gpu-meter"
main_meter_trial = "--phosh-wifi-main-meter"
rates_trial = "--phosh-wifi-rates"
wfi_trial = "--phosh-wifi-wfi"
domain_trials = ("--phosh-wifi-domains", gpu_meter_trial, main_meter_trial, rates_trial, wfi_trial)
tick_trials = (*tick_pair, *domain_trials)
long_trials = ("--phosh-wifi-meter-long", *tick_trials)
meter_trials = ("--phosh-wifi-meter", *long_trials)
wifi_trials = ("--phosh-wifi-resume", "--phosh-wifi-cycles", "--phosh-wifi-endurance", "--phosh-wifi-unplugged",
               "--phosh-wifi-callbacks", "--phosh-wifi-callbacks-unplugged", *meter_trials)
profiles = ("--v4", "--maintenance", "--keymint", "--keymint-test", "--reconnect", "--auto-reconnect", "--wlan-keys",
            "--phosh-freezer", "--phosh-scsi", "--phosh-prepare", "--phosh-devpm", "--phosh-late", "--phosh-noirq",
            "--phosh-callbacks", "--phosh-irq-timer", "--phosh-idle-loop", "--phosh-callbacks-idle",
            "--phosh-power-wake", "--phosh-idle-cycles",
            "--phosh-thaw-pcie", "--phosh-thaw-wifi", *wifi_trials,
            "--ufs-ready", "--ufs-geometry", "--storage-probe", "--storage-first", "--storage-counter", "--storage-third", "--storage-last", "--storage-pair", "--storage-walk", "--storage-open", "--storage-missing", "--storage-fallback", "--storage-ready", "--storage-generate", "--storage-follow", "--keymint-stage", "--development-root", "--gauge", "--side-keys", "--wlan-phy-test", "--wlan-retain-test", "--wlan-release-test", "--wlan-pci-test", "--wlan-host", "--wlan-transport", "--wlan-msi-preflight", "--wlan-attach", "--wlan-client", "--wlan-awake", "--wlan-freezer", "--wlan-slab")
mode = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in profiles else None
profile_name = mode
stage = mode == "--keymint-stage"
pci_test = mode == "--wlan-pci-test"
vector = mode == "--wlan-msi-preflight"
transport = mode == "--wlan-transport" or vector
attach = mode == "--wlan-attach"
slab = mode == "--wlan-slab"
phosh_thaw_wifi = mode == "--phosh-thaw-wifi"
phosh_thaw_pcie = mode == "--phosh-thaw-pcie" or phosh_thaw_wifi
phosh_wifi_endurance = mode == "--phosh-wifi-endurance"
phosh_wifi_meter = mode in meter_trials
phosh_wifi_meter_long = mode in long_trials
phosh_wifi_tick = mode in tick_trials
phosh_wifi_domains = mode in domain_trials
phosh_wifi_gpu_meter = mode == gpu_meter_trial
phosh_wifi_main_meter = mode == main_meter_trial
phosh_wifi_rates = mode == rates_trial
phosh_wifi_wfi = mode == wfi_trial
phosh_wifi_unplugged = mode in ("--phosh-wifi-unplugged", "--phosh-wifi-callbacks-unplugged") or phosh_wifi_meter
extended_log = phosh_wifi_endurance or phosh_wifi_unplugged
phosh_wifi_cycles = mode in ("--phosh-wifi-cycles", "--phosh-wifi-callbacks") or extended_log
phosh_wifi_resume = mode == "--phosh-wifi-resume" or phosh_wifi_cycles
phosh_idle_cycles = mode == "--phosh-idle-cycles" or phosh_thaw_pcie or phosh_wifi_resume
phosh_power_wake = mode == "--phosh-power-wake" or phosh_idle_cycles
phosh_idle_loop = mode in ("--phosh-idle-loop", "--phosh-callbacks-idle") or phosh_power_wake
phosh_irq_timer = mode == "--phosh-irq-timer" or phosh_idle_loop
phosh_callbacks = mode in ("--phosh-callbacks", "--phosh-callbacks-idle", "--phosh-wifi-callbacks",
                           "--phosh-wifi-callbacks-unplugged") or phosh_wifi_meter
phosh_noirq = mode == "--phosh-noirq" or phosh_callbacks or phosh_irq_timer
phosh_late = mode == "--phosh-late" or phosh_noirq
phosh_devpm = mode == "--phosh-devpm" or phosh_late
phosh_prepare = mode == "--phosh-prepare" or phosh_devpm
phosh_scsi = mode == "--phosh-scsi" or phosh_prepare
phosh_freezer = mode == "--phosh-freezer" or phosh_scsi
wlan_freezer = mode == "--wlan-freezer" or slab
freezer = wlan_freezer or phosh_freezer
awake = mode == "--wlan-awake" or wlan_freezer or phosh_wifi_resume
wlan_keys = mode == "--wlan-keys" or phosh_freezer
client = mode == "--wlan-client" or wlan_keys or attach or awake
host = mode == "--wlan-host" or transport or client
release = mode == "--wlan-release-test" or pci_test
retain = mode == "--wlan-retain-test" or release
phy = mode == "--wlan-phy-test" or retain
side_keys = mode == "--side-keys" or wlan_keys
auto_gauge = mode == "--development-root" or phosh_wifi_meter
gauge = mode == "--gauge" or auto_gauge
development = mode == "--development-root" or side_keys or gauge or phy or host
if stage or development:
    mode = "--storage-follow"  # Same kernel settings, different stage 1 and marker.
v4 = mode is not None
if len(sys.argv) != (7 if v4 else 6):
    sys.exit(f"usage: {sys.argv[0]} [{'|'.join(profiles)}] KERNEL INITRD DTB_OR_AUDIT REVIEWED_LAYOUT PUBLIC_KEY")

kernel, ramdisk, board, layout, key = map(Path, sys.argv[-5:])
packer = Path(__file__).resolve().parents[1] / "tools/shiba-handheld.py"


def pack(dest, expected=None, *, profile=profile_name, defer_wifi=None, boot_wifi=False, extra=(), **inputs):
    parts = dict(kernel=kernel, ramdisk=ramdisk, layout=layout, public_key=key,
                 output=dest)
    parts["v4_audit" if v4 else "dtb"] = board
    parts.update(inputs)
    cmd = [sys.executable, "-B", str(packer)]
    if profile and profile != "--v4":
        cmd.append(profile)
    if defer_wifi is None:
        defer_wifi = profile in ("--wlan-keys", "--phosh-freezer", "--phosh-scsi", "--phosh-prepare",
                                 "--phosh-devpm", "--phosh-late", "--phosh-noirq", "--phosh-callbacks", "--phosh-irq-timer",
                                 "--phosh-idle-loop", "--phosh-callbacks-idle", "--phosh-power-wake", "--phosh-idle-cycles",
                                 "--phosh-thaw-pcie", "--phosh-thaw-wifi", *wifi_trials)
    if defer_wifi:
        cmd.append("--defer-wifi")
    if boot_wifi:
        cmd.append("--boot-wifi")
    cmd.extend(extra)
    for name, path in parts.items():
        cmd.extend(["--" + name.replace("_", "-"), str(path)])
    result = subprocess.run(cmd, text=True, capture_output=True)
    if expected is None:
        if result.returncode:
            sys.exit(result.stderr)
    elif not result.returncode or expected not in result.stderr:
        sys.exit(f"Expected rejection for {expected!r}, got {result.stderr}")
    elif expected != "FileExistsError" and dest.exists():
        sys.exit("Rejected input produced an image")


with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    bad = work / "invalid"
    dest = work / "boot.img"
    bad.write_text("0" * 64 + "\n")
    pack(dest, "Physical-root policy mismatch", layout=bad)
    pack(dest, "SSH public key mismatch", public_key=bad)
    if v4:
        pack(dest, "--defer-wifi requires --wlan-client", profile="--wlan-awake", defer_wifi=True)
        pack(dest, "--wlan-keys requires --defer-wifi", profile="--wlan-keys", defer_wifi=False)
        pack(dest, "unrecognized arguments: --b", profile="--wlan-keys", defer_wifi=False, extra=("--b",))
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--wlan-client", boot_wifi=True)
        pack(dest, "not allowed with argument", profile="--wlan-keys", defer_wifi=True, boot_wifi=True)
        pack(dest, "--phosh-freezer requires --defer-wifi", profile="--phosh-freezer", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-freezer", defer_wifi=False, boot_wifi=True)
        pack(dest, "not allowed with argument", profile="--phosh-freezer", extra=("--wlan-keys",))
        pack(dest, "--phosh-scsi requires --defer-wifi", profile="--phosh-scsi", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-scsi", defer_wifi=False, boot_wifi=True)
        pack(dest, "not allowed with argument", profile="--phosh-scsi", extra=("--phosh-freezer",))
        pack(dest, "--phosh-prepare requires --defer-wifi", profile="--phosh-prepare", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-prepare", defer_wifi=False, boot_wifi=True)
        for other in ("--phosh-scsi", "--phosh-freezer", "--wlan-keys"):
            pack(dest, "not allowed with argument", profile="--phosh-prepare", extra=(other,))
        pack(dest, "--phosh-devpm requires --defer-wifi", profile="--phosh-devpm", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-devpm", defer_wifi=False, boot_wifi=True)
        for other in ("--phosh-prepare", "--phosh-scsi", "--phosh-freezer", "--wlan-keys"):
            pack(dest, "not allowed with argument", profile="--phosh-devpm", extra=(other,))
        pack(dest, "--phosh-late requires --defer-wifi", profile="--phosh-late", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-late", defer_wifi=False, boot_wifi=True)
        for other in ("--phosh-devpm", "--phosh-prepare", "--phosh-scsi", "--phosh-freezer", "--wlan-keys"):
            pack(dest, "not allowed with argument", profile="--phosh-late", extra=(other,))
        pack(dest, "--phosh-noirq requires --defer-wifi", profile="--phosh-noirq", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-noirq", defer_wifi=False, boot_wifi=True)
        for other in ("--phosh-late", "--phosh-devpm", "--phosh-prepare", "--phosh-scsi", "--phosh-freezer", "--wlan-keys"):
            pack(dest, "not allowed with argument", profile="--phosh-noirq", extra=(other,))
        for trial in ("--phosh-callbacks", "--phosh-callbacks-idle"):
            pack(dest, f"{trial} requires --defer-wifi", profile=trial, defer_wifi=False)
            pack(dest, "--boot-wifi requires --wlan-keys", profile=trial, defer_wifi=False, boot_wifi=True)
            for other in ("--phosh-noirq", "--phosh-irq-timer", "--phosh-idle-loop", "--phosh-power-wake",
                          "--phosh-idle-cycles", "--phosh-thaw-pcie", "--phosh-thaw-wifi", "--wlan-keys", *wifi_trials):
                pack(dest, "not allowed with argument", profile=trial, extra=(other,))
        pack(dest, "not allowed with argument", profile="--phosh-callbacks-idle", extra=("--phosh-callbacks",))
        pack(dest, "--phosh-irq-timer requires --defer-wifi", profile="--phosh-irq-timer", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-irq-timer", defer_wifi=False, boot_wifi=True)
        for other in ("--phosh-noirq", "--phosh-late", "--phosh-devpm", "--phosh-prepare", "--phosh-scsi",
                      "--phosh-freezer", "--wlan-keys"):
            pack(dest, "not allowed with argument", profile="--phosh-irq-timer", extra=(other,))
        pack(dest, "--phosh-idle-loop requires --defer-wifi", profile="--phosh-idle-loop", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-idle-loop", defer_wifi=False, boot_wifi=True)
        for other in ("--phosh-irq-timer", "--phosh-noirq", "--phosh-late", "--phosh-devpm", "--phosh-prepare",
                      "--phosh-scsi", "--phosh-freezer", "--wlan-keys"):
            pack(dest, "not allowed with argument", profile="--phosh-idle-loop", extra=(other,))
        pack(dest, "--phosh-power-wake requires --defer-wifi", profile="--phosh-power-wake", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-power-wake", defer_wifi=False, boot_wifi=True)
        for other in ("--phosh-idle-loop", "--phosh-irq-timer", "--phosh-noirq", "--phosh-late", "--phosh-devpm",
                      "--phosh-prepare", "--phosh-scsi", "--phosh-freezer", "--wlan-keys"):
            pack(dest, "not allowed with argument", profile="--phosh-power-wake", extra=(other,))
        pack(dest, "--phosh-idle-cycles requires --defer-wifi", profile="--phosh-idle-cycles", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-idle-cycles", defer_wifi=False, boot_wifi=True)
        for other in ("--phosh-power-wake", "--phosh-idle-loop", "--phosh-irq-timer", "--phosh-noirq",
                      "--phosh-late", "--phosh-devpm", "--phosh-prepare", "--phosh-scsi", "--phosh-freezer",
                      "--wlan-keys"):
            pack(dest, "not allowed with argument", profile="--phosh-idle-cycles", extra=(other,))
        pack(dest, "--phosh-thaw-pcie requires --defer-wifi", profile="--phosh-thaw-pcie", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-thaw-pcie", defer_wifi=False, boot_wifi=True)
        for other in ("--phosh-idle-cycles", "--phosh-power-wake", "--phosh-idle-loop", "--phosh-irq-timer",
                      "--phosh-noirq", "--phosh-late", "--phosh-devpm", "--phosh-prepare", "--phosh-scsi",
                      "--phosh-freezer", "--wlan-keys", "--wlan-host", "--wlan-awake"):
            pack(dest, "not allowed with argument", profile="--phosh-thaw-pcie", extra=(other,))
        pack(dest, "--phosh-thaw-wifi requires --defer-wifi", profile="--phosh-thaw-wifi", defer_wifi=False)
        pack(dest, "--boot-wifi requires --wlan-keys", profile="--phosh-thaw-wifi", defer_wifi=False, boot_wifi=True)
        for other in ("--phosh-thaw-pcie", "--phosh-idle-cycles", "--phosh-power-wake", "--phosh-idle-loop",
                      "--phosh-irq-timer", "--phosh-noirq", "--phosh-late", "--phosh-devpm", "--phosh-prepare",
                      "--phosh-scsi", "--phosh-freezer", "--wlan-keys", "--wlan-client", "--wlan-awake"):
            pack(dest, "not allowed with argument", profile="--phosh-thaw-wifi", extra=(other,))
        for index, restart in enumerate(wifi_trials):
            pack(dest, f"{restart} requires --defer-wifi", profile=restart, defer_wifi=False)
            pack(dest, "--boot-wifi requires --wlan-keys", profile=restart, defer_wifi=False, boot_wifi=True)
            for other in ("--phosh-thaw-wifi", "--phosh-thaw-pcie", "--phosh-idle-cycles", "--phosh-power-wake",
                          "--phosh-idle-loop", "--phosh-irq-timer", "--phosh-noirq", "--phosh-late", "--phosh-devpm",
                          "--phosh-prepare", "--phosh-scsi", "--phosh-freezer", "--wlan-keys", "--wlan-client",
                          "--wlan-awake", "--wlan-freezer", *wifi_trials[:index]):
                pack(dest, "not allowed with argument", profile=restart, extra=(other,))
        if phosh_freezer:
            pack(dest, "Unexpected v4 settings", profile="--wlan-keys", defer_wifi=False, boot_wifi=True)
        if wlan_keys:
            pack(dest, "Unexpected v4 settings", profile="--wlan-client", defer_wifi=True)
        elif profile_name == "--wlan-client":
            pack(dest, "Unexpected v4 settings", profile="--wlan-keys", defer_wifi=False, boot_wifi=True)
        for other in profiles:
            if other == profile_name:
                continue
            if ((release and other in ("--wlan-release-test", "--wlan-pci-test")) or
                    (profile_name in tick_pair and other in tick_pair)):
                # Both headers use the same kernel. Compare the payload below.
                pack(work / "alternate.img", profile=other)
            else:
                pack(dest, "Unexpected v4 settings", profile=other)
        for field in ("release", "factory_sha256", "vbmeta", "device_tree"):
            altered = json.loads(board.read_bytes())
            if field == "release":
                altered[field] = "2026121601" if altered[field] == "2026121001" else "2026121001"
            elif field == "factory_sha256":
                altered[field] = "0" * 64
            elif field == "vbmeta":
                altered[field]["sha256"] = "0" * 64
            else:
                altered[field]["overlay_index"] = 0
            bad.write_text(json.dumps(altered))
            pack(dest, "Unexpected v4 factory", v4_audit=bad)
    else:
        pack(dest, "merged Shiba DTB", dtb=bad)
    altered = work / "kernel"
    altered.mkdir()
    shutil.copyfile(kernel / "kernelrelease", altered / "kernelrelease")
    if v4:
        for name in ["base.config", "Image.sha256", "System.map"]:
            shutil.copyfile(kernel / name, altered / name)
        config = (kernel / "config").read_text()
        (altered / "config").write_text(config.replace("CONFIG_INITRAMFS_FORCE=y", ""))
        pack(dest, "Unexpected v4 settings", kernel=altered)
    else:
        shutil.copyfile(bad, altered / "config")
        pack(dest, "Unexpected kernel profile", kernel=altered)
    shutil.copyfile(kernel / "config", altered / "config")
    shutil.copyfile(kernel / "Image", altered / "Image")
    with (altered / "Image").open("ab") as f:
        f.write(b"x")
    pack(dest, "kernel image", kernel=altered)
    if v4:
        shutil.copyfile(kernel / "Image", altered / "Image")
        (altered / "kernelrelease").write_text("unverified-release\n")
        pack(dest, "Unexpected v4 kernel release", kernel=altered)
        shutil.copyfile(kernel / "kernelrelease", altered / "kernelrelease")
        callbacks = b"shiba-callbacks: pmu=1/1 i2c=1/1 usi=2 buses=4/4\n"
        pre_thaw = b"shiba-cl0: pre-thaw left=%u"
        tick = b"shiba-dpm: tickless=%u arch_timer_irqs="
        domains = b"shiba-dpm: domains=%02x,%02x,%02x,%02x,%02x\n"
        gpu_meter = b"shiba-dpm: gpu_meter=%llu,%u,%llu,%llu,%llu\n"
        main_meter = b"shiba-dpm: main_meter=%llu,%u,%llu,%llu,%llu,%llu\n"
        rates = b"shiba_rate_samples\0"
        wfi = b"shiba_wfi_samples\0"

        def reject_substitution(other, other_config, change_callbacks):
            # Replacing the external config, even together with its callback
            # log string, must fail the check against the compiled config.
            (altered / "config").write_text(other_config)
            if (other in meter_trials) != phosh_wifi_meter:
                # The gauge initcall is checked before the callback log.
                pack(dest, "Unexpected automatic battery gauge registration", kernel=altered, profile=other)
                shutil.copyfile(kernel / "config", altered / "config")
                return
            changes = (
                ((other in long_trials) != phosh_wifi_meter_long, pre_thaw, phosh_wifi_meter_long,
                 "Unexpected Phosh pre-thaw watchdog observation"),
                ((other in tick_trials) != phosh_wifi_tick, tick, phosh_wifi_tick, "Unexpected Phosh tick observation"),
                ((other in domain_trials) != phosh_wifi_domains, domains, phosh_wifi_domains,
                 "Unexpected Phosh domain observation"),
                ((other == gpu_meter_trial) != phosh_wifi_gpu_meter, gpu_meter, phosh_wifi_gpu_meter,
                 "Unexpected Phosh GPU meter observation"),
                ((other == main_meter_trial) != phosh_wifi_main_meter, main_meter, phosh_wifi_main_meter,
                 "Unexpected Phosh main meter observation"),
                ((other == rates_trial) != phosh_wifi_rates, rates, phosh_wifi_rates,
                 "Unexpected Phosh rate observation"),
                ((other == wfi_trial) != phosh_wifi_wfi, wfi, phosh_wifi_wfi, "Unexpected Phosh WFI observation"),
                (change_callbacks, callbacks, phosh_callbacks, "Unexpected Phosh noirq callback observation"),
            )
            for changed, marker, present, error in changes:
                if not changed:
                    continue
                pack(dest, error, kernel=altered, profile=other)
                image = (altered / "Image").read_bytes()
                image = image.replace(marker, b"X" * len(marker)) if present else image + marker
                (altered / "Image").write_bytes(image)
                (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
            pack(dest, "Embedded kernel config mismatch", kernel=altered, profile=other)
            if any(change[0] for change in changes):
                for name in ("Image", "Image.sha256"):
                    shutil.copyfile(kernel / name, altered / name)
            shutil.copyfile(kernel / "config", altered / "config")

        if profile_name in ("--phosh-callbacks", "--phosh-noirq", "--phosh-callbacks-idle", "--phosh-idle-loop"):
            setting = "CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y\n"
            assert config.splitlines(keepends=True).count(setting) == int(phosh_callbacks)
            for value in ("n", "m", "y "):
                wrong = config.replace(setting, "") + setting.replace("=y", "=" + value)
                (altered / "config").write_text(wrong)
                pack(dest, "Unexpected v4 settings", kernel=altered)
            if phosh_idle_loop:
                other = "--phosh-idle-loop" if phosh_callbacks else "--phosh-callbacks-idle"
            else:
                other = "--phosh-noirq" if phosh_callbacks else "--phosh-callbacks"
            reject_substitution(other, config.replace(setting, "") if phosh_callbacks else config + setting, True)
        if phosh_wifi_resume:
            settings = ("CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y\n", "CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=y\n",
                        "CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=y\n", "CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y\n")
            meter_settings = ("CONFIG_SHIBA_PHOSH_METER_TEST=y\n", "CONFIG_BATTERY_MAX17042=y\n",
                              "CONFIG_SHIBA_MAX77759_GAUGE=y\n", "CONFIG_SHIBA_MAX77759_AUTO=y\n")
            long_setting = "CONFIG_SHIBA_PHOSH_METER_LONG_TEST=y\n"
            tick_settings = ("CONFIG_SHIBA_PHOSH_TICK_TEST=y\n", "CONFIG_TICK_ONESHOT=y\n",
                             "CONFIG_NO_HZ_COMMON=y\n", "CONFIG_NO_HZ_IDLE=y\n")
            domain_setting = "CONFIG_SHIBA_PHOSH_DOMAIN_TEST=y\n"
            gpu_meter_setting = "CONFIG_SHIBA_PHOSH_GPU_METER_TEST=y\n"
            main_meter_setting = "CONFIG_SHIBA_PHOSH_MAIN_METER_TEST=y\n"
            rates_setting = "CONFIG_SHIBA_PHOSH_RATE_TEST=y\n"
            wfi_setting = "CONFIG_SHIBA_PHOSH_WFI_TEST=y\n"
            periodic = "CONFIG_HZ_PERIODIC=y\n"
            resume_config = config
            required_options = (phosh_wifi_cycles, phosh_wifi_endurance, phosh_wifi_unplugged, phosh_callbacks)
            if phosh_wifi_meter:
                # Keep checking the original embedded bytes, even if all
                # enabled options match after normalization.
                (altered / "config").write_text(config + "\n")
                pack(dest, "Embedded kernel config mismatch", kernel=altered)
                required_options += (True,) * len(meter_settings) + (phosh_wifi_meter_long,)
                settings += meter_settings + (long_setting,)
            if phosh_wifi_tick:
                required_options += (True,) * len(tick_settings)
                required_options += (phosh_wifi_domains, phosh_wifi_gpu_meter, phosh_wifi_main_meter,
                                     phosh_wifi_rates, phosh_wifi_wfi)
                settings += tick_settings + (domain_setting, gpu_meter_setting, main_meter_setting, rates_setting,
                                             wfi_setting)
                if phosh_wifi_rates or phosh_wifi_wfi:
                    setting = rates_setting if phosh_wifi_rates else wfi_setting
                    (altered / "config").write_text(config.replace(setting, ""))
                    pack(dest, "Unexpected v4 settings", kernel=altered)
                hz = "CONFIG_HZ=250\n"
                assert config.count(hz) == 1 and periodic not in config
                for wrong in ("", hz * 2, "CONFIG_HZ=100\n", hz + periodic, hz + "CONFIG_NO_HZ_FULL=y\n"):
                    (altered / "config").write_text(config.replace(hz, wrong))
                    pack(dest, "Unexpected v4 settings", kernel=altered)
            for setting, required in zip(settings, required_options, strict=True):
                assert config.splitlines(keepends=True).count(setting) == int(required)
                resume_config = resume_config.replace(setting, "")
                for value in ("n", "m", "y "):
                    wrong = config.replace(setting, "") + setting.replace("=y", "=" + value)
                    (altered / "config").write_text(wrong)
                    pack(dest, "Unexpected v4 settings", kernel=altered)
            shift = "CONFIG_LOG_BUF_SHIFT=22\n" if extended_log else "CONFIG_LOG_BUF_SHIFT=17\n"
            assert config.count(shift) == 1
            if extended_log:
                for wrong in ("", shift * 2, "CONFIG_LOG_BUF_SHIFT=17\n"):
                    (altered / "config").write_text(config.replace(shift, wrong))
                    pack(dest, "Unexpected v4 settings", kernel=altered)
            unplugged_callbacks = (settings[0], settings[2], settings[3])
            metered = unplugged_callbacks + meter_settings
            long_meter = metered + (long_setting,)
            tick_meter = long_meter + tick_settings
            domain_meter = tick_meter + (domain_setting,)
            alternatives = ((), (settings[0],), settings[:2], (settings[0], settings[2]),
                            (settings[0], settings[3]), unplugged_callbacks, metered, long_meter, tick_meter, tick_meter,
                            domain_meter, domain_meter + (gpu_meter_setting,), domain_meter + (main_meter_setting,),
                            domain_meter + (rates_setting,), domain_meter + (wfi_setting,))
            for options, other in zip(alternatives, wifi_trials, strict=True):
                if other != profile_name and not (profile_name in tick_pair and other in tick_pair):
                    extended = settings[1] in options or settings[2] in options
                    alternate = "CONFIG_LOG_BUF_SHIFT=22\n" if extended else "CONFIG_LOG_BUF_SHIFT=17\n"
                    other_config = resume_config.replace(shift, alternate) + "".join(options)
                    if other in tick_trials:
                        other_config = other_config.replace(periodic, "")
                    elif phosh_wifi_tick:
                        other_config += periodic
                    reject_substitution(other, other_config, phosh_callbacks != (settings[3] in options))
        symbols = (kernel / "System.map").read_text().splitlines()
        base = next(s.split()[0] for s in symbols if s.endswith(" _text"))
        if profile_name == "--wlan-client" or wlan_keys:
            version = (kernel / "kernelrelease").read_text().strip().encode()
            # Alter only the compiled task, keeping the helper and JSON intact.
            sys.path.insert(0, str(packer.parent))
            from shiba_mobile_ramdisk import read_archive
            archive = lzma.decompress(ramdisk.read_bytes())
            files, _ = read_archive(archive)
            task = files[files["init.mrb"].content().decode()[1:]].content()
            assert task.count(version) == 1 and archive.count(task) == 1
            changed = task.replace(version, b"X" * len(version))
            bad.write_bytes(lzma.compress(archive.replace(task, changed), preset=0))
            pack(dest, "Unexpected physical-root task release", ramdisk=bad)
            del files, archive, task
            image = (altered / "Image").read_bytes()
            banner = b"Linux version " + version + b" "
            address = next(s.split()[0] for s in symbols if s.endswith(" linux_banner"))
            offset = int(address, 16) - int(base, 16)
            assert image.startswith(banner, offset)
            changed = bytearray(image)
            changed[offset + len(banner) - 2] ^= 1
            (altered / "Image").write_bytes(changed)
            (altered / "Image.sha256").write_text(hashlib.sha256(changed).hexdigest() + "\n")
            pack(dest, "Unexpected v4 kernel banner", kernel=altered)
            for name in ("Image", "Image.sha256"):
                shutil.copyfile(kernel / name, altered / name)
        if mode in ("--storage-first", "--storage-counter", "--storage-third", "--storage-last", "--storage-pair", "--storage-walk", "--storage-open", "--storage-missing", "--storage-fallback", "--storage-ready", "--storage-generate", "--storage-follow"):
            image = (altered / "Image").read_bytes()
            trigger = (b"development-luks\n\0" if development else b"disposable-luks\n\0" if mode == "--storage-follow"
                       else b"ready-generate\n\0" if mode == "--storage-generate"
                       else b"ready-once\n\0" if mode == "--storage-ready"
                       else b"missing-both\n\0" if mode == "--storage-fallback"
                       else b"missing-once\n\0" if mode == "--storage-missing"
                       else b"inspect-open\n\0" if mode == "--storage-open"
                       else b"read-walk\n\0" if mode == "--storage-walk"
                       else b"read-pair\n\0" if mode == "--storage-pair"
                       else b"read-last\n\0" if mode == "--storage-last"
                       else b"read-third\n\0" if mode == "--storage-third" else b"read-counter\n\0")
            if mode in ("--storage-counter", "--storage-third", "--storage-last", "--storage-pair", "--storage-walk", "--storage-open", "--storage-missing", "--storage-fallback", "--storage-ready", "--storage-generate", "--storage-follow"):
                image = image.replace(trigger, b"X" * len(trigger))
            else:
                image += trigger
            (altered / "Image").write_bytes(image)
            (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
            error = ("Unexpected Trusty follow-up trigger" if mode == "--storage-follow"
                     else "Unexpected Trusty generation trigger" if mode == "--storage-generate"
                     else "Unexpected Trusty ready trigger" if mode == "--storage-ready"
                     else "Unexpected Trusty alternate-file trigger" if mode == "--storage-fallback"
                     else "Unexpected Trusty missing-file trigger" if mode == "--storage-missing"
                     else "Unexpected Trusty file-classifier trigger" if mode == "--storage-open"
                     else "Unexpected Trusty bounded-read trigger" if mode == "--storage-walk"
                     else "Unexpected Trusty two-block trigger" if mode == "--storage-pair"
                     else "Unexpected Trusty final-read trigger" if mode == "--storage-last"
                     else "Unexpected Trusty third-read trigger" if mode == "--storage-third"
                     else "Unexpected Trusty counter trigger")
            pack(dest, error, kernel=altered)
            for name in ("Image", "Image.sha256"):
                shutil.copyfile(kernel / name, altered / name)
        # The path reader is exclusive to the WLAN freezer without SLUB checks.
        paths = profile_name == "--wlan-freezer"
        marker = b"shiba_skb_path\0"
        image = (kernel / "Image").read_bytes()
        image = image.replace(marker, b"X" * len(marker)) if paths else image + marker
        (altered / "Image").write_bytes(image)
        (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
        pack(dest, "Unexpected skb path marker", kernel=altered)
        for name in ("Image", "Image.sha256"):
            shutil.copyfile(kernel / name, altered / name)
        without_reader = [s for s in symbols if not s.endswith(" shiba_path_read")]
        wrong = without_reader if paths else symbols + [f"{base} t shiba_path_read"]
        (altered / "System.map").write_text("\n".join(wrong) + "\n")
        pack(dest, "Unexpected skb path reader", kernel=altered)
        if paths:
            for lines, error in (
                (without_reader + [f"{base} d shiba_path_read"], "Unexpected skb path reader"),
                (symbols + [f"{base} t shiba_path_read"], "Unexpected skb path reader"),
                (without_reader + ["0 t shiba_path_read"], "Bad symbol offset for shiba_path_read"),
            ):
                (altered / "System.map").write_text("\n".join(lines) + "\n")
                pack(dest, error, kernel=altered)
        shutil.copyfile(kernel / "System.map", altered / "System.map")
        auto = "shiba_fg_auto_init"
        wrong = [s for s in symbols if not s.endswith(" " + auto)]
        if not auto_gauge:
            wrong.append(f"{base} t {auto}")
        (altered / "System.map").write_text("\n".join(wrong) + "\n")
        pack(dest, "Unexpected automatic battery gauge registration", kernel=altered)
        shutil.copyfile(kernel / "System.map", altered / "System.map")
        if gauge:
            options = ["BATTERY_MAX17042", "SHIBA_MAX77759_GAUGE"]
            if auto_gauge:
                options.append("SHIBA_MAX77759_AUTO")
            for option in options:
                (altered / "config").write_text(config.replace(f"CONFIG_{option}=y", ""))
                pack(dest, "Unexpected v4 settings", kernel=altered)
            shutil.copyfile(kernel / "config", altered / "config")
            for name in ("shiba_fg_desc", "shiba_fg_regmap", "shiba_fg_readable", "shiba_fg_writeable"):
                missing = [s for s in symbols if not s.endswith(" " + name)]
                (altered / "System.map").write_text("\n".join(missing) + "\n")
                pack(dest, "Unexpected battery gauge driver", kernel=altered)
            shutil.copyfile(kernel / "System.map", altered / "System.map")
            image = (kernel / "Image").read_bytes().replace(b"shiba-max77759-ro", b"X" * 17)
            (altered / "Image").write_bytes(image)
            (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
            pack(dest, "Unexpected battery gauge client", kernel=altered)
            for name in ("Image", "Image.sha256"):
                shutil.copyfile(kernel / name, altered / name)
        for name in ("gpio_keys_probe", "gpio_keys_device_driver"):
            wrong = [s for s in symbols if not s.endswith(" " + name)]
            if not side_keys:
                wrong.append(f"{base} t {name}")
            (altered / "System.map").write_text("\n".join(wrong) + "\n")
            pack(dest, "Unexpected side key driver", kernel=altered)
        shutil.copyfile(kernel / "System.map", altered / "System.map")
        if side_keys:
            for option in ("INPUT_KEYBOARD", "KEYBOARD_GPIO"):
                (altered / "config").write_text(config.replace(f"CONFIG_{option}=y", ""))
                pack(dest, "Unexpected v4 settings", kernel=altered)
                if wlan_keys:
                    (altered / "config").write_text(config + f"CONFIG_{option}=y\n")
                    pack(dest, "Unexpected v4 settings", kernel=altered)
            (altered / "config").write_text(config + "\nCONFIG_KEYBOARD_ATKBD=y\n")
            pack(dest, "Unexpected v4 settings", kernel=altered)
            shutil.copyfile(kernel / "config", altered / "config")
        if development:
            for name in ("setup_show", "phy_set", "pll_set", "state_set", "level_set",
                         "joint_set", "input_set", "gate_set", "source_set", "reset_set",
                         "down_set", "cal_set", "l2_set", "exit_set", "gating_set",
                         "cap_set", "eq_set", "cal_eq_set", "eq_cycle_set",
                         "hold_set", "sequence_set", "power_set", "clkreq_set", "powered_set",
                         "powered_reset_set", "powered_cal_set", "powered_sequence_set", "retain_set",
                         "release_set", "mode_set", "linkdown_set", "pending_set", "qch_set", "mnak_set",
                         "root_port_set", "port_cal_set", "port_timing_set", "link_state_set", "bridge_set", "train_set",
                         "route_set", "id_set", "header_set", "inventory_set", "caps_set", "rom_set", "rom_size_set", "extcfg_set", "extcaps_set", "pcie_ctl_set", "rcb_set", "ep_intx_set", "common_clock_set", "retrain_set", "l1ss_set", "pci_read_set", "pci_ext_set", "pci_vc_set", "root_setup_set", "root_scan_set", "ep_scan_set", "live_scan_set", "claim_set", "match_set", "owned_layout_set", "owned_decode_set", "owned_chipid_set", "live_config_set", "pme_set", "bars_set", "windows_set",
                         "atu_stage_set", "atu_toggle_set", "bridge_mem_set", "bridge_size_set", "bridge_serr_set", "bridge_rrs_set", "bridge_intx_set", "assign_set", "layout_set", "decode_set", "selector_set", "page_set", "chipid_set", "erom_set", "erom2_set", "erom2_cores_set", "oobr_set", "oobr_cores_set", "coreinfo_set", "erom1_set"):
                symbol = f"shiba_wlan_{name}"
                wrong = [s for s in symbols if not s.endswith(" " + symbol)]
                if not {"release_set": release, "mode_set": release, "linkdown_set": release,
                        "pending_set": release, "qch_set": release, "mnak_set": release,
                        "root_port_set": release, "port_cal_set": release, "port_timing_set": release,
                        "link_state_set": release, "bridge_set": release, "train_set": release, "route_set": release, "id_set": release,
                        "header_set": release, "inventory_set": release, "caps_set": release, "rom_set": release, "rom_size_set": release, "extcfg_set": release, "extcaps_set": release, "pcie_ctl_set": release, "rcb_set": release, "ep_intx_set": release, "common_clock_set": release, "retrain_set": release, "l1ss_set": release, "pci_read_set": release, "pci_ext_set": release, "pci_vc_set": release, "root_setup_set": release, "root_scan_set": release, "ep_scan_set": release, "live_scan_set": release, "claim_set": release, "match_set": release, "owned_layout_set": release, "owned_decode_set": release, "owned_chipid_set": release, "live_config_set": release, "pme_set": release, "bars_set": release, "windows_set": release,
                        "atu_stage_set": release, "atu_toggle_set": release, "bridge_mem_set": release, "bridge_size_set": release, "bridge_serr_set": release, "bridge_rrs_set": release, "bridge_intx_set": release, "assign_set": release, "layout_set": release, "decode_set": release, "selector_set": release, "page_set": release, "chipid_set": release, "erom_set": release, "erom2_set": release, "erom2_cores_set": release, "oobr_set": release, "oobr_cores_set": release, "coreinfo_set": release, "erom1_set": release,
                        "retain_set": retain}.get(name, phy):
                    wrong.append(f"{base} t {symbol}")
                (altered / "System.map").write_text("\n".join(wrong) + "\n")
                pack(dest, "Unexpected WLAN PHY test", kernel=altered)
            shutil.copyfile(kernel / "System.map", altered / "System.map")
            for trigger in (b"shiba-wlan-setup\0", b"shiba-wlan-gate\0", b"shiba-wlan-source\0",
                            b"shiba-wlan-reset\0", b"shiba-wlan-pma-down\0", b"shiba-wlan-pma-cal\0",
                            b"shiba-wlan-pma-l2\0", b"shiba-wlan-pma-exit\0",
                            b"shiba-wlan-pma-gating\0", b"shiba-wlan-dbi-cap\0",
                            b"shiba-wlan-dbi-eq\0", b"shiba-wlan-pma-eq\0",
                            b"shiba-wlan-pma-eq-cycle\0", b"shiba-wlan-pma-l2-hold\0",
                            b"shiba-wlan-pma-sequence\0", b"shiba-wlan-power\0",
                            b"shiba-wlan-clkreq\0", b"shiba-wlan-powered-source\0",
                            b"shiba-wlan-powered-reset\0", b"shiba-wlan-powered-cal\0",
                            b"shiba-wlan-powered-sequence\0", b"shiba-wlan-retain\0", b"shiba-wlan-release\0",
                            b"shiba-wlan-mode\0", b"shiba-wlan-linkdown\0", b"shiba-wlan-pending\0",
                            b"shiba-wlan-qch\0", b"shiba-wlan-mnak\0", b"shiba-wlan-root-port\0",
                            b"shiba-wlan-port-cal\0", b"shiba-wlan-port-timing\0",
                            b"shiba-wlan-link-state\0", b"shiba-wlan-bridge\0", b"shiba-wlan-train\0", b"shiba-wlan-route\0", b"shiba-wlan-id\0",
                            b"shiba-wlan-header\0", b"shiba-wlan-inventory\0", b"shiba-wlan-caps\0", b"shiba-wlan-rom\0", b"shiba-wlan-rom-size\0", b"shiba-wlan-extcfg\0", b"shiba-wlan-extcaps\0", b"shiba-wlan-pcie-ctl\0", b"shiba-wlan-rcb\0", b"shiba-wlan-ep-intx\0", b"shiba-wlan-common-clock\0", b"shiba-wlan-retrain\0", b"shiba-wlan-l1ss\0", b"shiba-wlan-pci-read\0", b"shiba-wlan-pci-ext\0", b"shiba-wlan-pci-vc\0", b"shiba-wlan-root-setup\0", b"shiba-wlan-root-scan\0", b"shiba-wlan-ep-scan\0", b"shiba-wlan-live-scan\0", b"shiba-wlan-claim\0", b"shiba-wlan-match\0", b"shiba-wlan-owned-layout\0", b"shiba-wlan-owned-decode\0", b"shiba-wlan-owned-chipid\0", b"shiba-wlan-live-config\0", b"shiba-wlan-pme\0", b"shiba-wlan-bars\0", b"shiba-wlan-windows\0",
                            b"shiba-wlan-atu-stage\0", b"shiba-wlan-atu-toggle\0",
                            b"shiba-wlan-bridge-mem\0", b"shiba-wlan-bridge-size\0", b"shiba-wlan-bridge-serr\0", b"shiba-wlan-bridge-rrs\0", b"shiba-wlan-bridge-intx\0", b"shiba-wlan-assign\0", b"shiba-wlan-layout\0", b"shiba-wlan-decode\0", b"shiba-wlan-selector\0", b"shiba-wlan-page\0", b"shiba-wlan-chipid\0", b"shiba-wlan-erom\0", b"shiba-wlan-erom2\0", b"shiba-wlan-erom2-cores\0", b"shiba-wlan-oobr\0", b"shiba-wlan-oobr-cores\0", b"shiba-wlan-coreinfo\0", b"shiba-wlan-erom1\0"):
                image = (kernel / "Image").read_bytes()
                required = {b"shiba-wlan-retain\0": retain, b"shiba-wlan-release\0": release,
                            b"shiba-wlan-mode\0": release, b"shiba-wlan-linkdown\0": release,
                            b"shiba-wlan-pending\0": release, b"shiba-wlan-qch\0": release,
                            b"shiba-wlan-mnak\0": release, b"shiba-wlan-root-port\0": release,
                            b"shiba-wlan-port-cal\0": release, b"shiba-wlan-port-timing\0": release,
                            b"shiba-wlan-link-state\0": release, b"shiba-wlan-bridge\0": release,
                            b"shiba-wlan-train\0": release, b"shiba-wlan-route\0": release, b"shiba-wlan-id\0": release,
                            b"shiba-wlan-header\0": release, b"shiba-wlan-inventory\0": release,
                            b"shiba-wlan-caps\0": release, b"shiba-wlan-rom\0": release, b"shiba-wlan-rom-size\0": release, b"shiba-wlan-extcfg\0": release, b"shiba-wlan-extcaps\0": release, b"shiba-wlan-pcie-ctl\0": release, b"shiba-wlan-rcb\0": release, b"shiba-wlan-ep-intx\0": release, b"shiba-wlan-common-clock\0": release, b"shiba-wlan-retrain\0": release, b"shiba-wlan-l1ss\0": release, b"shiba-wlan-pci-read\0": release, b"shiba-wlan-pci-ext\0": release, b"shiba-wlan-pci-vc\0": release, b"shiba-wlan-root-setup\0": release, b"shiba-wlan-root-scan\0": release, b"shiba-wlan-ep-scan\0": release, b"shiba-wlan-live-scan\0": release, b"shiba-wlan-claim\0": release or host, b"shiba-wlan-match\0": release, b"shiba-wlan-owned-layout\0": release, b"shiba-wlan-owned-decode\0": release, b"shiba-wlan-owned-chipid\0": release, b"shiba-wlan-live-config\0": release, b"shiba-wlan-pme\0": release,
                            b"shiba-wlan-bars\0": release,
                            b"shiba-wlan-windows\0": release,
                            b"shiba-wlan-atu-stage\0": release,
                            b"shiba-wlan-atu-toggle\0": release,
                            b"shiba-wlan-bridge-mem\0": release, b"shiba-wlan-bridge-size\0": release, b"shiba-wlan-bridge-serr\0": release, b"shiba-wlan-bridge-rrs\0": release, b"shiba-wlan-bridge-intx\0": release,
                            b"shiba-wlan-assign\0": release, b"shiba-wlan-layout\0": release, b"shiba-wlan-decode\0": release, b"shiba-wlan-selector\0": release, b"shiba-wlan-page\0": release, b"shiba-wlan-chipid\0": release, b"shiba-wlan-erom\0": release, b"shiba-wlan-erom2\0": release, b"shiba-wlan-erom2-cores\0": release, b"shiba-wlan-oobr\0": release, b"shiba-wlan-oobr-cores\0": release, b"shiba-wlan-coreinfo\0": release, b"shiba-wlan-erom1\0": release}.get(trigger, phy)
                image = image.replace(trigger, b"X" * len(trigger)) if required else image + trigger
                (altered / "Image").write_bytes(image)
                (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                pack(dest, "Unexpected WLAN PHY test", kernel=altered)
            for name in ("Image", "Image.sha256"):
                shutil.copyfile(kernel / name, altered / name)
            for symbol in ("shiba_wlan_init", "shiba_wlan_clocks_show", "shiba_wlan_elbi_show",
                           "shiba_wlan_perst_set"):
                missing = [s for s in symbols if not s.endswith(" " + symbol)]
                if host:
                    missing.append(f"{base} t {symbol}")
                (altered / "System.map").write_text("\n".join(missing) + "\n")
                pack(dest, "Unexpected WLAN PCIe snapshot", kernel=altered)
            shutil.copyfile(kernel / "System.map", altered / "System.map")
            for name in ("shiba_host_driver", "shiba_host_probe", "shiba_host_shutdown",
                         "shiba_host_read", "shiba_host_write"):
                wrong = [s for s in symbols if not s.endswith(" " + name)]
                if not host:
                    wrong.append(f"{base} t {name}")
                (altered / "System.map").write_text("\n".join(wrong) + "\n")
                pack(dest, "Unexpected WLAN host driver", kernel=altered)
            for name in ("shiba_dma_driver", "shiba_dma_probe", "shiba_wlan_msi_irq",
                         "dw_handle_msi_irq", "dw_pcie_free_msi"):
                wrong = [s for s in symbols if not s.endswith(" " + name)]
                if not (transport or (client and not name.startswith("shiba_dma_"))):
                    wrong.append(f"{base} t {name}")
                (altered / "System.map").write_text("\n".join(wrong) + "\n")
                pack(dest, "Unexpected WLAN transport", kernel=altered)
            if host:
                for option in ("PCIE_DW_HOST", "SHIBA_WLAN_MSI", "SHIBA_WLAN_DMA_PREFLIGHT",
                               "SHIBA_WLAN_MSI_PREFLIGHT", "SHIBA_BCM4398", "SHIBA_WLAN_CLIENT",
                               "SHIBA_WLAN_CLIENT_PREFLIGHT", "SHIBA_WLAN_AWAKE_TEST", "PACKET",
                               "SHIBA_WLAN_FREEZER_TEST", "SHIBA_PHOSH_FREEZER_TEST", "SHIBA_UFS_FREEZER_TEST",
                               "SHIBA_PHOSH_SCSI_TEST", "SHIBA_PHOSH_PREPARE_TEST", "SHIBA_PHOSH_DEVPM_TEST",
                               "SHIBA_PHOSH_LATE_TEST", "SHIBA_PHOSH_NOIRQ_TEST", "SHIBA_PHOSH_CALLBACKS_TEST",
                               "SHIBA_PHOSH_IRQ_TIMER_TEST",
                               "SHIBA_PHOSH_IDLE_LOOP_TEST", "SHIBA_PHOSH_POWER_WAKE_TEST",
                               "SHIBA_PHOSH_IDLE_CYCLES_TEST", "SHIBA_PHOSH_THAW_PCIE_TEST",
                               "SHIBA_PHOSH_THAW_WIFI_TEST", "SHIBA_PHOSH_WIFI_RESUME_TEST",
                               "SHIBA_PHOSH_WIFI_CYCLES_TEST", "SHIBA_PHOSH_WIFI_ENDURANCE_TEST",
                               "SHIBA_PHOSH_WIFI_UNPLUGGED_TEST", "SHIBA_PHOSH_METER_TEST", "SHIBA_PHOSH_METER_LONG_TEST",
                               "SHIBA_PHOSH_TICK_TEST",
                               "SHIBA_RAM_WLAN_RESTART",
                               "FREEZER", "CGROUP_FREEZER", "SUSPEND", "PM_SLEEP",
                               "PM_GENERIC_DOMAINS_SLEEP", "FW_CACHE", "VT_CONSOLE_SLEEP",
                               "HOTPLUG_CPU", "PM_SLEEP_SMP", "HIBERNATION", "HIBERNATE_CALLBACKS",
                               "SLUB_DEBUG", "SLUB_DEBUG_ON"):
                    line = f"CONFIG_{option}=y\n"
                    altered_config = config.replace(line, "") if line in config else config + "\n" + line
                    (altered / "config").write_text(altered_config)
                    pack(dest, "Unexpected v4 settings", kernel=altered)
                if phosh_freezer:
                    options = ["SHIBA_PHOSH_FREEZER_TEST", "SHIBA_UFS_FREEZER_TEST", "FREEZER"]
                    if phosh_scsi:
                        options.append("SHIBA_PHOSH_SCSI_TEST")
                    if phosh_prepare:
                        options.extend(("SHIBA_PHOSH_PREPARE_TEST", "PM_SLEEP", "PM_GENERIC_DOMAINS_SLEEP",
                                        "FW_CACHE", "VT_CONSOLE_SLEEP"))
                    if phosh_devpm:
                        options.append("SHIBA_PHOSH_DEVPM_TEST")
                    if phosh_late:
                        options.append("SHIBA_PHOSH_LATE_TEST")
                    if phosh_noirq:
                        options.append("SHIBA_PHOSH_NOIRQ_TEST")
                    if phosh_callbacks:
                        options.append("SHIBA_PHOSH_CALLBACKS_TEST")
                    if phosh_irq_timer:
                        options.append("SHIBA_PHOSH_IRQ_TIMER_TEST")
                    if phosh_idle_loop:
                        options.append("SHIBA_PHOSH_IDLE_LOOP_TEST")
                    if phosh_power_wake:
                        options.append("SHIBA_PHOSH_POWER_WAKE_TEST")
                    if phosh_idle_cycles:
                        options.append("SHIBA_PHOSH_IDLE_CYCLES_TEST")
                    if phosh_thaw_pcie:
                        options.append("SHIBA_PHOSH_THAW_PCIE_TEST")
                    if phosh_thaw_wifi:
                        options.append("SHIBA_PHOSH_THAW_WIFI_TEST")
                    if phosh_wifi_resume:
                        options.extend(("SHIBA_PHOSH_WIFI_RESUME_TEST", "SHIBA_WLAN_AWAKE_TEST"))
                    if phosh_wifi_cycles:
                        options.append("SHIBA_PHOSH_WIFI_CYCLES_TEST")
                    if phosh_wifi_endurance:
                        options.append("SHIBA_PHOSH_WIFI_ENDURANCE_TEST")
                    if phosh_wifi_unplugged:
                        options.append("SHIBA_PHOSH_WIFI_UNPLUGGED_TEST")
                    if phosh_wifi_meter:
                        options.extend(("SHIBA_PHOSH_METER_TEST", "BATTERY_MAX17042",
                                        "SHIBA_MAX77759_GAUGE", "SHIBA_MAX77759_AUTO"))
                    if phosh_wifi_meter_long:
                        options.append("SHIBA_PHOSH_METER_LONG_TEST")
                    if phosh_wifi_tick:
                        options.extend(("SHIBA_PHOSH_TICK_TEST", "TICK_ONESHOT", "NO_HZ_COMMON", "NO_HZ_IDLE"))
                    if phosh_wifi_domains:
                        # Both duplicate and mixed domain profiles must fail.
                        options.extend(("SHIBA_PHOSH_DOMAIN_TEST", "SHIBA_PHOSH_GPU_METER_TEST",
                                        "SHIBA_PHOSH_MAIN_METER_TEST", "SHIBA_PHOSH_RATE_TEST", "SHIBA_PHOSH_WFI_TEST"))
                    for option in options:
                        (altered / "config").write_text(config + f"CONFIG_{option}=y\n")
                        pack(dest, "Unexpected v4 settings", kernel=altered)
                if slab:
                    for command in ("slab_debug=F", "slab_debug=F,kmalloc-4k"):
                        (altered / "config").write_text(config.replace("slab_debug=F,kmalloc-2k", command))
                        pack(dest, "Unexpected v4 settings", kernel=altered)
                shutil.copyfile(kernel / "config", altered / "config")
                without_scsi = [s for s in symbols if not s.endswith(" shiba_sd_pm_ready")]
                wrong = without_scsi if phosh_scsi else symbols + [f"{base} T shiba_sd_pm_ready"]
                (altered / "System.map").write_text("\n".join(wrong) + "\n")
                pack(dest, "Unexpected Phosh SCSI test", kernel=altered)
                if phosh_scsi:
                    (altered / "System.map").write_text("\n".join(without_scsi + ["0 T shiba_sd_pm_ready"]) + "\n")
                    pack(dest, "Bad symbol offset for shiba_sd_pm_ready", kernel=altered)
                for name, required, phase in (("dpm_prepare", phosh_prepare, "prepare"),
                                              ("dpm_complete", phosh_prepare, "prepare"),
                                              ("shiba_dpm_rehearse", phosh_prepare, "prepare"),
                                              ("shiba_dpm_cycle", phosh_devpm, "device PM"),
                                              ("shiba_dpm_pinctrl", phosh_late, "late PM"),
                                              ("shiba_tcpm_quiesce", phosh_noirq, "noirq"),
                                              ("shiba_dpm_irqs", phosh_noirq, "noirq"),
                                              ("shiba_dpm_idle_wait", phosh_idle_loop, "idle loop"),
                                              ("s2idle_wake", phosh_idle_loop, "idle loop"),
                                              ("shiba_dpm_power_wait", phosh_power_wake, "Power wake")):
                    if name == "s2idle_wake" and not phosh_freezer:
                        continue
                    error = f"Unexpected Phosh {phase} symbol"
                    missing = [s for s in symbols if not s.endswith(" " + name)]
                    wrong = missing if required else symbols + [f"{base} T {name}"]
                    (altered / "System.map").write_text("\n".join(wrong) + "\n")
                    pack(dest, error, kernel=altered)
                    if required:
                        (altered / "System.map").write_text("\n".join(missing + [f"0 T {name}"]) + "\n")
                        pack(dest, f"Bad symbol offset for {name}", kernel=altered)
                    if required and (name.startswith("shiba_") or name == "s2idle_wake"):
                        for wrong in (symbols + [f"{base} T {name}"], missing + [f"{base} d {name}"]):
                            (altered / "System.map").write_text("\n".join(wrong) + "\n")
                            pack(dest, error, kernel=altered)
                if phosh_wifi_resume:
                    for name, error in (("dev_attr_ram_idle", "Missing DHD teardown"),
                                        ("shiba_rx_drain", "Unexpected DHD packet drain")):
                        wrong = [s for s in symbols if not s.endswith(" " + name)]
                        (altered / "System.map").write_text("\n".join(wrong) + "\n")
                        pack(dest, error, kernel=altered)
                elif phosh_freezer:
                    for name in ("dev_attr_ram_idle", "shiba_host_restart"):
                        wrong = symbols + [f"{base} t {name}"]
                        (altered / "System.map").write_text("\n".join(wrong) + "\n")
                        pack(dest, "Unexpected DHD restart", kernel=altered)
                for name in ("dev_attr_freezer_test", "freezer_test_store", "freeze_processes",
                             "freeze_kernel_threads", "thaw_processes", "thaw_kernel_threads",
                             "shiba_ufs_check_freeze"):
                    wrong = [s for s in symbols if not s.endswith(" " + name)]
                    if not freezer:
                        wrong.append(f"{base} t {name}")
                    (altered / "System.map").write_text("\n".join(wrong) + "\n")
                    pack(dest, "Unexpected Phosh freezer test" if phosh_freezer else "Unexpected WLAN freezer test",
                         kernel=altered)
                for name in ("pm_suspend", "suspend_devices_and_enter"):
                    wrong = symbols + [f"{base} t {name}"]
                    (altered / "System.map").write_text("\n".join(wrong) + "\n")
                    pack(dest, "Unexpected device suspend", kernel=altered)
                for name, error in (("shiba_wlan_snapshot", "Unexpected WLAN PCIe snapshot"),
                                    ("shiba_wlan_phy_fops", "Unexpected WLAN PCIe snapshot"),
                                    ("dhdpcie_driver", "Unexpected DHD driver"),
                                    ("dhd_module_init", "Unexpected DHD driver")):
                    if client and error == "Unexpected DHD driver":
                        continue
                    wrong = symbols + [f"{base} t {name}"]
                    (altered / "System.map").write_text("\n".join(wrong) + "\n")
                    pack(dest, error, kernel=altered)
            shutil.copyfile(kernel / "System.map", altered / "System.map")
            if client:
                for name in ("dhd_module_init", "shiba_activate", "dhdpcie_pci_probe",
                             "wl_cfg80211_ops", "nci_scan"):
                    wrong = [s for s in symbols if not s.endswith(" " + name)]
                    (altered / "System.map").write_text("\n".join(wrong) + "\n")
                    pack(dest, "Missing DHD driver", kernel=altered)
                shutil.copyfile(kernel / "System.map", altered / "System.map")
            markers = [(b"shiba-wlan-host\0", "Unexpected WLAN host name")]
            msi_marker = b"MSI preflight virq=%d vectors=1 hwirq=0 masked=1 master=0 freed=1 restored=1"
            markers.append((msi_marker, "Unexpected WLAN MSI preflight"))
            markers.append((b"shiba-wlan-dma\0", "Unexpected WLAN DMA name"))
            if host:
                markers.extend((name, "Unexpected WLAN PCIe snapshot") for name in (
                    b"shiba-wlan-clocks\0", b"shiba-wlan-elbi\0", b"shiba-wlan-perst\0",
                    b"shiba-wlan-pcie: channel 1 resources verified", b"shiba-wlan-pcie: snapshot unavailable"))
                markers.append((b"preflight entering PCI setup", "Unexpected DHD attach preflight"))
                if client:
                    markers.extend((name, "Missing DHD activation") for name in
                                   (b"pcieh\0", b"shiba_wifi_awake\0" if awake else b"shiba_wifi_activate\0"))
                    if awake:
                        markers.append((b"shiba_wifi_activate\0", "Unexpected automatic activation"))
                        markers.append((b"shiba wlan: radio released", "Missing DHD teardown"))
                        markers.append((b"radio cycle=%u irq=1 drained=1 restored=1", "Missing DHD teardown"))
                    else:
                        markers.append((b"shiba_wifi_awake\0", "Unexpected awake activation"))
                    if not attach:
                        markers.append((b"firmware country verified", "Missing DHD regulatory check"))
                else:
                    markers.extend((name, "Unexpected DHD driver") for name in
                                   (b"pcieh\0", b"bcmdhd\0", b"shiba_wifi_activate\0"))
            drain = (b"shiba wlan: packet drain refs=%d packets=%d pool=%u pending=%u "
                     b"maps=%lld unmaps=%lld tx_bytes=%lld bidir_bytes=%lld errors=%d\n")
            markers.append((drain, "Unexpected DHD packet drain"))
            pktid = b"shiba wlan: pktid map=%s posted=%u returned=%u reclaimed=%u errors=%u\n"
            markers.append((pktid, "Unexpected DHD packet IDs"))
            batch = b"shiba wlan: rx batch mapped=%u empty=%u tail=%u\n"
            markers.append((batch, "Unexpected DHD RX batch"))
            slab_marker = b"slab_debug=F,kmalloc-2k"
            markers.append((slab_marker, "Unexpected WLAN slab checks"))
            phosh_markers = (b"phosh freezer begin host idle\n", b"phosh freezer thawed host idle\n")
            markers.extend((marker, "Unexpected Phosh freezer markers") for marker in phosh_markers)
            thaw_markers = (b"phosh PCIe start after thaw\n", b"phosh PCIe stopped after thaw\n")
            markers.extend((marker, "Unexpected Phosh PCIe markers after thaw") for marker in thaw_markers)
            if phosh_thaw_pcie:
                markers.append((b"phosh PCIe unknown\n", "Unexpected Phosh PCIe markers after thaw"))
                for old, duplicate in (thaw_markers, thaw_markers[::-1]):
                    image = (kernel / "Image").read_bytes().replace(old, b"X" * len(old)) + duplicate
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh PCIe markers after thaw", kernel=altered)
            thaw_wifi = b"phosh Wi-Fi client accepted after thaw\n"
            markers.append((thaw_wifi, "Unexpected Phosh Wi-Fi marker after thaw"))
            wifi_resume = b"phosh Wi-Fi restart after thaw\n"
            markers.append((wifi_resume, "Unexpected Phosh Wi-Fi marker after thaw"))
            if phosh_wifi_resume:
                for wrong in (thaw_wifi, wifi_resume * 2):
                    image = (kernel / "Image").read_bytes().replace(wifi_resume, b"X" * len(wifi_resume)) + wrong
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh Wi-Fi marker after thaw", kernel=altered)
            if phosh_thaw_wifi:
                for wrong in (thaw_wifi.replace(b"accepted", b"rejected"), thaw_wifi * 2):
                    image = (kernel / "Image").read_bytes().replace(thaw_wifi, b"X" * len(thaw_wifi)) + wrong
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh Wi-Fi marker after thaw", kernel=altered)
            idle_cycle = b"phosh idle cycle=%u begin\n"
            markers.append((idle_cycle, "Unexpected Phosh idle cycle marker"))
            if phosh_idle_cycles:
                for wrong in (idle_cycle.replace(b"begin", b"start"), idle_cycle * 2):
                    image = (kernel / "Image").read_bytes().replace(idle_cycle, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh idle cycle marker", kernel=altered)
            if phosh_freezer:
                markers.append((b"phosh freezer unknown\n", "Unexpected Phosh freezer markers"))
            if phosh_freezer and not phosh_wifi_resume:
                markers.append((b"shiba wlan: radio released", "Unexpected DHD restart"))
                markers.append((b"radio cycle=%u irq=1 drained=1 restored=1", "Unexpected DHD restart"))
            if awake:
                markers.append((drain.replace(b"errors=", b"status="), "Unexpected DHD packet drain"))
                markers.append((pktid.replace(b"errors=", b"status="), "Unexpected DHD packet IDs"))
                markers.append((batch.replace(b"tail=", b"left="), "Unexpected DHD RX batch"))
            markers.append((b"shiba-ufs: frozen scsi=%llu mgmt=%llu tm=%llu uic=%llu",
                            "Unexpected UFS freezer observation"))
            queue_marker = b"shiba-ufs: queues drained=4 quiesced=4 pm_only=4 resumed=4 released=4\n"
            markers.append((queue_marker, "Unexpected UFS queue drain"))
            markers.append((b"shiba-ufs: queues drained=4 released=4\n", "Unexpected UFS queue drain"))
            retained = b"shiba-ufs: retained device_suspend=1 host_suspend=1 host_resume=1 device_resume=1\n"
            markers.append((retained, "Unexpected UFS retained callbacks"))
            wlun = b"shiba-ufs: wlun drained=1 quiesced=1 pm_only=1 resumed=1 released=1\n"
            markers.append((wlun, "Unexpected UFS WLUN quiesce"))
            scsi = b"shiba-ufs: scsi bus suspended=7 resumed=7 disks=4 unbound=2 host=1\n"
            markers.append((scsi, "Unexpected UFS SCSI bus observation"))
            prepare = b"shiba-dpm: prepared=%u completed=%u prepare_calls=%u complete_calls=%u\n"
            markers.append((prepare, "Unexpected Phosh prepare observation"))
            cycle = (b"shiba-dpm: suspended=%u resumed=%u suspend_calls=%u resume_calls=%u "
                     b"direct=%u syscore=%u\n")
            markers.append((cycle, "Unexpected Phosh device PM observation"))
            late = b"shiba-dpm: late=%u early=%u late_calls=%u early_calls=%u pinctrl=%u\n"
            markers.append((late, "Unexpected Phosh late PM observation"))
            direct = b"shiba-dpm: direct_restored=%u sync_preserved=%u\n"
            markers.append((direct, "Unexpected direct completion observation"))
            noirq = b"shiba-dpm: noirq=%u restored=%u suspend_noirq=%u resume_noirq=%u\n"
            markers.append((noirq, "Unexpected Phosh noirq observation"))
            irqs = b"shiba-dpm: irqs=%u masked=%u unmasked=%u\n"
            markers.append((irqs, "Unexpected Phosh IRQ observation"))
            markers.append((callbacks, "Unexpected Phosh noirq callback observation"))
            meter = b"shiba-meter: phase="
            for marker, required, error in (
                    (meter, phosh_wifi_meter, "Unexpected Phosh battery meter observation"),
                    (pre_thaw, phosh_wifi_meter_long, "Unexpected Phosh pre-thaw watchdog observation"),
                    (tick, phosh_wifi_tick, "Unexpected Phosh tick observation"),
                    (domains, phosh_wifi_domains, "Unexpected Phosh domain observation"),
                    (gpu_meter, phosh_wifi_gpu_meter, "Unexpected Phosh GPU meter observation"),
                    (main_meter, phosh_wifi_main_meter, "Unexpected Phosh main meter observation"),
                    (rates, phosh_wifi_rates, "Unexpected Phosh rate observation"),
                    (wfi, phosh_wifi_wfi, "Unexpected Phosh WFI observation")):
                markers.append((marker, error))
                if required:
                    image = (kernel / "Image").read_bytes() + marker
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, error, kernel=altered)
            for marker, wrong, required, error in (
                    (domains, domains.replace(b"%02x", b"%02u"), phosh_wifi_domains, "Unexpected Phosh domain observation"),
                    (gpu_meter, gpu_meter.replace(b"%llu", b"%lld"), phosh_wifi_gpu_meter,
                     "Unexpected Phosh GPU meter observation"),
                    (main_meter, main_meter.replace(b"%llu", b"%lld"), phosh_wifi_main_meter,
                     "Unexpected Phosh main meter observation"),
                    (rates, rates[:-1] + b"s", phosh_wifi_rates, "Unexpected Phosh rate observation"),
                    (wfi, wfi[:-1] + b"s", phosh_wifi_wfi, "Unexpected Phosh WFI observation")):
                if required:
                    image = (kernel / "Image").read_bytes().replace(marker, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, error, kernel=altered)
            timer = b"shiba-dpm: timer_ms=%u fired_us=%u completed_us=%u still_masked=%u\n"
            markers.append((timer, "Unexpected Phosh IRQ timer observation"))
            idle = b"shiba-dpm: idle_ms=%u fired_us=%u returned_us=%u entered=%u fallback=%u masked=%u\n"
            markers.append((idle, "Unexpected Phosh idle loop observation"))
            power = b"shiba-dpm: power_irq=%u entered=%u fallback=%u returned_us=%u masked=%u\n"
            markers.append((power, "Unexpected Phosh Power wake observation"))
            if phosh_power_wake:
                for wrong in (power.replace(b"fallback=", b"recovery="), power * 2):
                    image = (kernel / "Image").read_bytes().replace(power, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh Power wake observation", kernel=altered)
            if phosh_idle_loop:
                for wrong in (idle.replace(b"fallback=", b"recovery="), idle * 2):
                    image = (kernel / "Image").read_bytes().replace(idle, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh idle loop observation", kernel=altered)
            if phosh_irq_timer:
                for wrong in (timer.replace(b"still_masked=", b"still_active="), timer * 2):
                    image = (kernel / "Image").read_bytes().replace(timer, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh IRQ timer observation", kernel=altered)
            if phosh_wifi_unplugged:
                for marker in (b"shiba-unplugged: tcpm idle hold=%u", b"shiba-unplugged: dwc3 retained resume=%u", None):
                    image = (kernel / "Image").read_bytes()
                    image = (image.replace(marker, b"X" * len(marker)) if marker else
                             image + b"freeze-1-power\0" * (1 + int(phosh_callbacks and not phosh_wifi_meter)))
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh unplugged controls", kernel=altered)
            if phosh_callbacks:
                for wrong in (callbacks.replace(b"usi=2", b"usi=1"),
                              callbacks.replace(b"buses=4/4", b"buses=4/3"), callbacks * 2):
                    image = (kernel / "Image").read_bytes().replace(callbacks, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh noirq callback observation", kernel=altered)
            if phosh_noirq:
                for wrong in (noirq.replace(b"restored=", b"leftover="), noirq * 2):
                    image = (kernel / "Image").read_bytes().replace(noirq, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh noirq observation", kernel=altered)
            if phosh_late:
                for wrong in (direct.replace(b"sync_preserved", b"other_count"), direct * 2):
                    image = (kernel / "Image").read_bytes().replace(direct, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected direct completion observation", kernel=altered)
                for wrong in (late.replace(b"pinctrl=", b"skipped="), late * 2):
                    image = (kernel / "Image").read_bytes().replace(late, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh late PM observation", kernel=altered)
            if phosh_devpm:
                for wrong in (cycle.replace(b"resumed=", b"skipped="), cycle * 2):
                    image = (kernel / "Image").read_bytes().replace(cycle, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh device PM observation", kernel=altered)
            if phosh_prepare:
                for wrong in (prepare.replace(b"completed=", b"remaining="), prepare * 2):
                    image = (kernel / "Image").read_bytes().replace(prepare, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected Phosh prepare observation", kernel=altered)
            if phosh_scsi:
                for wrong in (scsi.replace(b"resumed=7", b"resumed=6"), scsi * 2):
                    image = (kernel / "Image").read_bytes().replace(scsi, wrong)
                    (altered / "Image").write_bytes(image)
                    (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                    pack(dest, "Unexpected UFS SCSI bus observation", kernel=altered)
            if freezer:
                markers.append((wlun.replace(b"quiesced=1", b"quiesced=0"), "Unexpected UFS WLUN quiesce"))
                markers.append((retained.replace(b"host_resume=1", b"host_resume=0"), "Unexpected UFS retained callbacks"))
            markers.append((b"gpio-keys\0", "Unexpected side key driver"))
            keys_policy = b"Shiba side keys active without system wake"
            markers.append((keys_policy, "Unexpected side key wake policy"))
            for marker, error in markers:
                image = (kernel / "Image").read_bytes()
                if ((host and marker in (b"shiba-wlan-host\0", b"shiba-wlan-clocks\0", b"shiba-wlan-elbi\0")) or
                        (side_keys and marker == b"gpio-keys\0") or
                        (wlan_keys and marker == keys_policy) or
                        (phosh_freezer and marker in phosh_markers) or
                        (phosh_idle_cycles and marker == idle_cycle) or
                        (phosh_thaw_pcie and marker in thaw_markers) or
                        (phosh_thaw_wifi and marker == thaw_wifi) or
                        (phosh_wifi_resume and marker == wifi_resume) or
                        (phosh_scsi and marker == scsi) or
                        (phosh_prepare and marker == prepare) or
                        (phosh_devpm and marker == cycle) or
                        (phosh_late and marker in (late, direct)) or
                        (phosh_noirq and marker in (noirq, irqs)) or
                        (phosh_callbacks and marker == callbacks) or
                        (phosh_wifi_meter and marker == meter) or
                        (phosh_wifi_meter_long and marker == pre_thaw) or
                        (phosh_wifi_tick and marker == tick) or
                        (phosh_wifi_domains and marker == domains) or
                        (phosh_wifi_gpu_meter and marker == gpu_meter) or
                        (phosh_wifi_main_meter and marker == main_meter) or
                        (phosh_wifi_rates and marker == rates) or
                        (phosh_wifi_wfi and marker == wfi) or
                        (phosh_irq_timer and marker == timer) or
                        (phosh_idle_loop and marker == idle) or
                        (phosh_power_wake and marker == power) or
                        (awake and marker in (drain, pktid, batch)) or
                        (slab and marker == slab_marker) or
                        error.startswith("Missing DHD") or
                        (freezer and (error == "Unexpected UFS freezer observation" or marker in (queue_marker, retained, wlun))) or
                        (attach and marker == b"preflight entering PCI setup") or
                        (vector and marker == msi_marker) or
                        (transport and marker == b"shiba-wlan-dma\0")):
                    image = image.replace(marker, b"X" * len(marker))
                else:
                    image += marker
                (altered / "Image").write_bytes(image)
                (altered / "Image.sha256").write_text(hashlib.sha256(image).hexdigest() + "\n")
                pack(dest, error, kernel=altered)
            for name in ("Image", "Image.sha256"):
                shutil.copyfile(kernel / name, altered / name)
        wrong = [s for s in symbols if not s.endswith(" shiba_tcpm_driver")]
        if mode not in ("--reconnect", "--auto-reconnect", "--ufs-ready", "--ufs-geometry",
                        "--storage-probe", "--storage-first", "--storage-counter", "--storage-third", "--storage-last", "--storage-pair", "--storage-walk", "--storage-open", "--storage-missing", "--storage-fallback", "--storage-ready", "--storage-generate", "--storage-follow"):
            wrong.append(f"{base} d shiba_tcpm_driver")
        (altered / "System.map").write_text("\n".join(wrong) + "\n")
        pack(dest, "Unexpected USB reconnect driver", kernel=altered)
        wrong = [s for s in symbols if not s.endswith(" shiba_ufs_ready_test")]
        if mode != "--ufs-ready":
            wrong.append(f"{base} t shiba_ufs_ready_test")
        (altered / "System.map").write_text("\n".join(wrong) + "\n")
        pack(dest, "Unexpected UFS readiness diagnostic", kernel=altered)
        wrong = [s for s in symbols if not s.endswith(" shiba_ufs_geometry_test")]
        if mode != "--ufs-geometry":
            wrong.append(f"{base} t shiba_ufs_geometry_test")
        (altered / "System.map").write_text("\n".join(wrong) + "\n")
        pack(dest, "Unexpected UFS geometry diagnostic", kernel=altered)
        for name in ("shiba_ufs_rpmb_open", "dev_attr_shiba_storage_first", "shiba_storage_trial"):
            wrong = [s for s in symbols if not s.endswith(" " + name)]
            if mode not in ("--storage-first", "--storage-counter", "--storage-third", "--storage-last", "--storage-pair", "--storage-walk", "--storage-open", "--storage-missing", "--storage-fallback", "--storage-ready", "--storage-generate", "--storage-follow"):
                wrong.append(f"{base} T {name}")
            (altered / "System.map").write_text("\n".join(wrong) + "\n")
            error = "Unexpected Trusty first read"
            if name == "shiba_ufs_rpmb_open" and mode not in ("--storage-first", "--storage-counter", "--storage-third", "--storage-last", "--storage-pair", "--storage-walk", "--storage-open", "--storage-missing", "--storage-fallback", "--storage-ready", "--storage-generate", "--storage-follow"):
                error = "Unexpected RPMB reader"
            pack(dest, error, kernel=altered)
        name = "shiba_storage_generate_claim"
        lines = [line for line in symbols if line.split()[-1] != name]
        if mode not in ("--storage-generate", "--storage-follow"):
            lines.append(f"{base} T {name}")
        (altered / "System.map").write_text("\n".join(lines) + "\n")
        pack(dest, "Unexpected KeyMint generation gate", kernel=altered)
        shutil.copyfile(kernel / "System.map", altered / "System.map")
        for name in ("shiba_storage_ready_phase", "dev_attr_shiba_storage_ready"):
            wrong = [s for s in symbols if not s.endswith(" " + name)]
            if mode not in ("--storage-ready", "--storage-generate", "--storage-follow"):
                wrong.append(f"{base} T {name}")
            (altered / "System.map").write_text("\n".join(wrong) + "\n")
            pack(dest, "Unexpected Trusty ready diagnostic", kernel=altered)
        wrong = [s for s in symbols if not s.endswith(" trusty_driver_init")]
        if mode not in ("--keymint", "--keymint-test", "--storage-probe", "--storage-first", "--storage-counter", "--storage-third", "--storage-last", "--storage-pair", "--storage-walk", "--storage-open", "--storage-missing", "--storage-fallback", "--storage-ready", "--storage-generate", "--storage-follow"):
            wrong.append(f"{base} t trusty_driver_init")
        (altered / "System.map").write_text("\n".join(wrong) + "\n")
        pack(dest, "Unexpected Trusty transport", kernel=altered)
        wrong = [s for s in symbols if not s.endswith(" dev_attr_storage_probe")]
        if mode != "--storage-probe":
            wrong.append(f"{base} d dev_attr_storage_probe")
        (altered / "System.map").write_text("\n".join(wrong) + "\n")
        pack(dest, "Unexpected Trusty storage probe", kernel=altered)
        wrong = [s for s in symbols if not s.endswith(" dev_attr_keymint_counts")]
        if mode != "--keymint-test":
            wrong.append(f"{base} d dev_attr_keymint_counts")
        (altered / "System.map").write_text("\n".join(wrong) + "\n")
        pack(dest, "Unexpected Trusty log observer", kernel=altered)
        wrong = [s for s in symbols if not s.endswith(" dev_attr_keymint_ipc_counts")]
        if mode != "--keymint-test":
            wrong.append(f"{base} d dev_attr_keymint_ipc_counts")
        (altered / "System.map").write_text("\n".join(wrong) + "\n")
        pack(dest, "Unexpected Trusty IPC counters", kernel=altered)
        wrong = [s for s in symbols if not s.endswith(" dev_attr_keymint_rx_ring")]
        if mode != "--keymint-test":
            wrong.append(f"{base} d dev_attr_keymint_rx_ring")
        (altered / "System.map").write_text("\n".join(wrong) + "\n")
        pack(dest, "Unexpected Trusty RX ring reader", kernel=altered)
        if mode in ("--keymint", "--keymint-test", "--storage-probe", "--storage-first", "--storage-counter", "--storage-third", "--storage-last", "--storage-pair", "--storage-walk", "--storage-open", "--storage-missing", "--storage-fallback", "--storage-ready", "--storage-generate", "--storage-follow"):
            wrong = [f"{base} d {s.split()[2]}" if s.endswith("_trusty_driver_init7") else s
                     for s in symbols]
            (altered / "System.map").write_text("\n".join(wrong) + "\n")
            pack(dest, "Trusty initialization precedes protected KVM", kernel=altered)
        symbols.append(f"{base} D __initramfs_start")
        (altered / "System.map").write_text("\n".join(symbols) + "\n")
        pack(dest, "Embedded initrd mismatch", kernel=altered)
    pack(dest)
    if v4:
        boot = dest.read_bytes()
        size = int.from_bytes(boot[8:12], "little")
        kernel_frame = boot[4096:4096 + size]
        assert kernel_frame[:4] == b"\x02\x21\x4c\x18"
        offset = 4
        while offset < size:
            block = int.from_bytes(kernel_frame[offset:offset + 4], "little")
            assert 0 < block <= 8 * 1024 * 1024
            offset += 4 + block
        assert offset == size and size > 4
    if v4 and (b"shiba.ufs_ready=1" in dest.read_bytes()[:4096]) != (mode == "--ufs-ready"):
        sys.exit("Incorrect UFS readiness marker")
    if v4 and (b"shiba.ufs_geometry=1" in dest.read_bytes()[:4096]) != (mode == "--ufs-geometry"):
        sys.exit("Incorrect UFS geometry marker")
    if v4 and (b"shiba.storage_probe=1" in dest.read_bytes()[:4096]) != (mode == "--storage-probe"):
        sys.exit("Incorrect storage probe marker")
    if v4 and (b"shiba.storage_first=1" in dest.read_bytes()[:4096]) != (mode == "--storage-first"):
        sys.exit("Unexpected first storage reply marker")
    if v4 and (b"shiba.storage_counter=1" in dest.read_bytes()[:4096]) != (mode == "--storage-counter"):
        sys.exit("Unexpected counter trial marker")
    if v4 and (b"shiba.storage_third=1" in dest.read_bytes()[:4096]) != (mode == "--storage-third"):
        sys.exit("Unexpected third-read trial marker")
    if v4 and (b"shiba.storage_last=1" in dest.read_bytes()[:4096]) != (mode == "--storage-last"):
        sys.exit("Unexpected final-read trial marker")
    if v4 and (b"shiba.storage_pair=1" in dest.read_bytes()[:4096]) != (mode == "--storage-pair"):
        sys.exit("Unexpected two-block trial marker")
    if v4 and (b"shiba.storage_walk=1" in dest.read_bytes()[:4096]) != (mode == "--storage-walk"):
        sys.exit("Unexpected bounded-read trial marker")
    follow = b"shiba.storage_follow=7" if development else b"shiba.storage_follow=6" if stage else b"shiba.storage_follow=5"
    if v4:
        command = dest.read_bytes()[44:1580].split(b"\0")[0].split()
        masks = [x for x in command if x.startswith(b"systemd.mask=")]
        assert masks == ([b"systemd.mask=shiba-wifi-boot.service"] if wlan_keys else [])
        markers = [x for x in command if x.startswith(b"shiba.phosh_")]
        assert markers == [flag for flag, required in (
            (b"shiba.phosh_freezer=1", phosh_freezer),
            (b"shiba.phosh_scsi=1", phosh_scsi),
            (b"shiba.phosh_prepare=1", phosh_prepare),
            (b"shiba.phosh_devpm=1", phosh_devpm),
            (b"shiba.phosh_late=1", phosh_late),
            (b"shiba.phosh_noirq=1", phosh_noirq),
            (b"shiba.phosh_callbacks=1", phosh_callbacks),
            (b"shiba.phosh_irq_timer=1", phosh_irq_timer),
            (b"shiba.phosh_idle_loop=1", phosh_idle_loop),
            (b"shiba.phosh_power_wake=1", phosh_power_wake),
            (b"shiba.phosh_idle_cycles=1", phosh_idle_cycles),
            (b"shiba.phosh_thaw_pcie=1", phosh_thaw_pcie),
            (b"shiba.phosh_thaw_wifi=1", phosh_thaw_wifi),
            (b"shiba.phosh_wifi_resume=1", phosh_wifi_resume),
            (b"shiba.phosh_wifi_cycles=1", phosh_wifi_cycles),
            (b"shiba.phosh_wifi_endurance=1", phosh_wifi_endurance),
            (b"shiba.phosh_wifi_unplugged=1", phosh_wifi_unplugged),
        ) if required]
        assert [x for x in command if x.startswith(b"log_buf_len=")] == (
            [] if extended_log else [b"log_buf_len=1M"])
        assert [x for x in command if x.partition(b"=")[0] == b"pm_async"] == (
            [b"pm_async=off"] if phosh_devpm else [])
        nohz = [x for x in command if x.partition(b"=")[0] == b"nohz"]
        if phosh_wifi_domains:
            assert nohz == [b"nohz=on"] and command[-2:] == [b"shiba.phosh_wifi_unplugged=1", b"nohz=on"]
        elif phosh_wifi_tick:
            first, second = (b"nohz=on", b"nohz=off") if profile_name == tick_pair[0] else (b"nohz=off", b"nohz=on")
            assert nohz == [first] and command[-2:] == [b"shiba.phosh_wifi_unplugged=1", first]
            alternate = (work / "alternate.img").read_bytes()
            line = boot[44:1580].split(b"\0")[0]
            assert line.endswith(b" shiba.phosh_wifi_unplugged=1 " + first)
            other_line = line.removesuffix(first) + second
            assert alternate == boot[:44] + other_line.ljust(1536, b"\0") + boot[1580:]
        else:
            assert not nohz
        if profile_name == "--wlan-keys":
            startup = work / "startup.img"
            pack(startup, defer_wifi=False, boot_wifi=True)
            suffix = b" systemd.mask=shiba-wifi-boot.service"
            line = boot[44:1580].split(b"\0")[0]
            assert line.endswith(suffix)
            assert startup.read_bytes() == boot[:44] + line.removesuffix(suffix).ljust(1536, b"\0") + boot[1580:]
        if profile_name == "--wlan-client":
            deferred = work / "deferred.img"
            pack(deferred, defer_wifi=True)
            line = boot[44:1580].split(b"\0")[0] + b" systemd.mask=shiba-wifi-boot.service"
            assert deferred.read_bytes() == boot[:44] + line.ljust(1536, b"\0") + boot[1580:]
        if any(x.startswith((b"slab_debug=", b"slub_debug=")) for x in command):
            raise AssertionError("Slab checks must be confined to the embedded kernel")
        if [x for x in command if x.startswith(b"reboot=")] != ([b"reboot=warm"] if development else []):
            raise AssertionError("Unexpected reboot mode")
        if [x for x in command if x.startswith(b"pcie_aspm=")] != ([b"pcie_aspm=off"] if pci_test or host else []):
            raise AssertionError("Unexpected PCIe ASPM policy")
        if release:
            alternate = (work / "alternate.img").read_bytes()
            normal, guarded = (alternate, boot) if pci_test else (boot, alternate)
            policy = b" pcie_aspm=off"
            line = normal[44:1580].split(b"\0")[0]
            assert len(line) + len(policy) < 1536
            assert guarded == normal[:44] + (line + policy).ljust(1536, b"\0") + normal[1580:]
    if v4 and (follow in dest.read_bytes()[:4096]) != (mode == "--storage-follow"):
        raise AssertionError("Unexpected storage-follow marker")
    if v4 and (b"shiba.storage_generate=1" in dest.read_bytes()[:4096]) != (mode == "--storage-generate"):
        raise AssertionError("Unexpected storage-generate marker")
    if v4 and (b"shiba.storage_ready=1" in dest.read_bytes()[:4096]) != (mode == "--storage-ready"):
        raise AssertionError("Unexpected storage-ready marker")
    if v4 and (b"shiba.storage_fallback=1" in dest.read_bytes()[:4096]) != (mode == "--storage-fallback"):
        raise AssertionError("Unexpected alternate-file marker")
    if v4 and (b"shiba.storage_missing=1" in dest.read_bytes()[:4096]) != (mode == "--storage-missing"):
        raise AssertionError("Unexpected missing-file marker")
    if v4 and (b"shiba.storage_open=1" in dest.read_bytes()[:4096]) != (mode == "--storage-open"):
        sys.exit("Unexpected file-classifier trial marker")
    if mode in ("--storage-probe", "--storage-first", "--storage-counter", "--storage-third", "--storage-last", "--storage-pair", "--storage-walk", "--storage-open", "--storage-missing", "--storage-fallback", "--storage-ready", "--storage-generate", "--storage-follow") and b"kvm-arm.mode=protected" not in dest.read_bytes()[:4096]:
        sys.exit("Missing protected KVM mode")
    if (dest.stat().st_mode & 0o777) != 0o600:
        sys.exit("Wrong output mode")
    dest.write_bytes(b"preserve")
    pack(dest, "FileExistsError")
    if dest.read_bytes() != b"preserve":
        sys.exit("Existing output was replaced")
print("Verified handheld image, rejected mismatched inputs and preserved existing output")
