#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build a temporary Shiba v2 or single-component v4 image. No device access."""
import argparse
import gzip
import hashlib
import json
import lzma
import os
from pathlib import Path
import runpy
import stat
import struct
import subprocess
import tempfile

from shiba_mobile_ramdisk import read_archive


# The v2 fastboot handoff uses the same header metadata as the last successful
# installed-root trial. This is separate from the Android v4 slot images.
HEADER = {
    "--header_version": "2", "--os_version": "17.0.0", "--os_patch_level": "2026-10",
    "--pagesize": "0x00001000", "--base": "0x00000000", "--kernel_offset": "0x10008000",
    "--ramdisk_offset": "0x11000000", "--second_offset": "0x00000000",
    "--tags_offset": "0x10000100", "--dtb_offset": "0x0000000011f00000", "--board": "",
    "--cmdline": (
        "console=ttySAC0,115200n8 console=tty0 console=tty1 fbcon=font:VGA8x16 "
        "printk.devkmsg=on bootloader.pixel.MTE_FORCE_ON earlycon=exynos4210,mmio32,0x10870000 "
        "keep_bootcon clk_ignore_unused pd_ignore_unused regulator_ignore_unused rdinit=/init "
        "panic=0 loglevel=4 lsm=landlock,yama,bpf ignore_loglevel loglevel=8 log_buf_len=1M "
        "shiba_trial=handheld-1"
    ),
}
DTB_SHA256 = "9901f5647597a86db5ef37b0f02763afb94e8b55a3b5dc39ec28670ec6a89389"
CONFIG_SHA256 = "7668b34f605df2bd527f2bdd4152fcb952eaaa9a4af1bc339d38be4ccc426814"
IMAGE_SHA256 = "0389888d6a2d17406d0c9a68ec786eedbc3fcf5244e7f194c6f154395e36fb88"
RELEASE = "7.3.0-rc7-shiba-mobile-root1"
STABLE_RELEASE = "7.3.11-shiba-mobile-root1"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_initrd(ramdisk, layout, key, *, auto_reconnect=False, keymint_stage=False,
                 development_root=False, release=RELEASE):
    files, _ = read_archive(lzma.decompress(ramdisk.read_bytes(), format=lzma.FORMAT_XZ))

    def target(name):
        link = files[name]
        path = link.content().decode()
        if not stat.S_ISLNK(link.mode) or not path.startswith("/nix/store/") or path[1:] not in files:
            raise ValueError(f"Missing store target for {name}")
        return path[1:]

    for name in ("init", "bin/mobile-luks-open-locked", "bin/mobile-luks-unlock"):
        entry = files[target(name)]
        if not stat.S_ISREG(entry.mode) or not entry.mode & 0o111:
            raise ValueError(f"{name} is not executable")
    quirks = target("etc/libinput/quirks") + "/"
    if not any(name.startswith(quirks) and name.endswith(".quirks") for name in files):
        raise ValueError("Missing libinput quirks")
    actual = files[target("etc/boot/ssh_authorized_keys")].content().strip()
    if not key.startswith(b"ssh-ed25519 ") or b"\n" in key or key != actual:
        raise ValueError("SSH public key mismatch")
    cfg = json.loads(files[target("etc/boot/config")].content())
    helper = "etc/boot/shiba-handheld-usb.sh"
    policy = cfg.get("shibaUsbReconnect")
    if auto_reconnect:
        expected = Path(__file__).with_name("shiba-handheld-usb.sh").read_bytes()
        expected = expected.replace(RELEASE.encode(), release.encode())
        if (policy != {"enabled": True} or helper not in files or
                files[target(helper)].content() != expected):
            raise ValueError("Unexpected v4 settings for the early USB helper")
        init = files[target("init.mrb")].content()
        if b"ShibaUsbReconnect" not in init or ("/" + helper).encode() not in init:
            raise ValueError("Missing automatic USB task")
        # The compiled root task enforces its own pin before it grants writes.
        releases = {value for value in (RELEASE, STABLE_RELEASE) if value.encode() in init}
        if b"ShibaPhysicalRoot" not in init or releases != {release}:
            raise ValueError("Unexpected physical-root task release")
    elif policy is not None or helper in files:
        raise ValueError("Unexpected v4 settings for manual USB activation")
    devices = {"mobile-root"}
    providers = {}
    stage_scripts = ("crypto-ram-policy.sh", "crypto-ram-device.sh",
                     "shiba-keymint-ram.sh", "shiba-keymint-stage.sh")
    if keymint_stage:
        devices.add("shiba-km-ram")
        providers["shiba-km-ram"] = {
            "command": ["/bin/sh", "/etc/boot/shiba-keymint-stage.sh", "open"], "mounts": []}
        if (not auto_reconnect or cfg.get("shibaKeymintStage") != {"enabled": True}
                or cfg["luksDevices"].get("shiba-km-ram") != {
                    "device": "/dev/loop0", "allowDiscards": False,
                    "bypassWorkqueues": False, "fallbackToPassword": True}
                or not all(name in init for name in (b"ShibaKeymintPrepare", b"ShibaKeymintStage"))
                or "bin/shiba-keymint-test" not in files):
            raise ValueError("Unexpected v4 settings for disposable KeyMint provider")
        for name in stage_scripts:
            path = "etc/boot/" + name
            if path not in files or files[target(path)].content() != Path(__file__).with_name(name).read_bytes():
                raise ValueError("Unexpected KeyMint provider script")
        client = files[target("bin/shiba-keymint-test")]
        if (not stat.S_ISREG(client.mode) or not client.mode & 0o111 or
                client.content()[:6] != b"\x7fELF\x02\x01" or client.content()[18:20] != b"\xb7\0"
                or b"--ram-reopen\0" not in client.content()):
            raise ValueError("Missing ARM64 KeyMint test client")
    elif ("shibaKeymintStage" in cfg or "bin/shiba-keymint-test" in files
          or any("etc/boot/" + name in files for name in stage_scripts)):
        raise ValueError("Unexpected v4 settings for an image without a KeyMint provider")
    root_script = "etc/boot/shiba-keymint-root.sh"
    if development_root:
        providers["mobile-root"] = {
            "command": ["/bin/sh", "/" + root_script, "open"], "mounts": []}
        if (keymint_stage or not auto_reconnect or cfg.get("shibaDevelopmentRoot") != {"enabled": True}
                or cfg["luksDevices"]["mobile-root"].get("fallbackToPassword") is not True
                or cfg["luksDevices"]["mobile-root"].get("bypassWorkqueues") is not False
                or root_script not in files or "bin/shiba-keymint-root" not in files
                or not any(name.endswith("/bin/jq") for name in files)
                or files[target(root_script)].content() != Path(__file__).with_name("shiba-keymint-root.sh").read_bytes()):
            raise ValueError("Unexpected v4 settings for development root")
        client = files[target("bin/shiba-keymint-root")]
        if (not stat.S_ISREG(client.mode) or not client.mode & 0o111 or
                client.content()[:6] != b"\x7fELF\x02\x01" or client.content()[18:20] != b"\xb7\0"
                or b"shiba-devel-root-v1" not in client.content()):
            raise ValueError("Missing ARM64 KeyMint development client")
    elif ("shibaDevelopmentRoot" in cfg or "bin/shiba-keymint-root" in files or root_script in files):
        raise ValueError("Unexpected v4 settings for an image without development unlock")
    if (cfg["stage"] != 1 or cfg["device"]["name"] != "google-shiba"
            or cfg.get("ramRoot", {}).get("enabled") or cfg["luksPasswordInput"] != "gui-or-ssh"
            or cfg["luksUnlockProviders"] != providers or not cfg["ssh"]["enabled"]
            or not cfg["ssh"]["retireWithCgroup"] or not cfg["shibaWatchdog"]["enabled"]):
        raise ValueError("Unexpected unlock, SSH or watchdog configuration")
    policy = cfg["shibaPhysicalRoot"]
    if (not policy["enabled"] or policy["kernelRelease"] != release
            or len(layout) != 64 or policy["layoutDigest"] != layout):
        raise ValueError("Physical-root policy mismatch")
    root = cfg["luksDevices"]["mobile-root"]
    if (set(cfg["luksDevices"]) != devices or root["allowDiscards"]
            or root["device"] != "/dev/disk/by-partlabel/nixos-root"):
        raise ValueError("Wrong encrypted root")
    return cfg


def build(kernel, ramdisk, dtb, layout, key, output):
    if digest(dtb) != DTB_SHA256:
        raise ValueError("Expected the qualified merged Shiba DTB")
    if (digest(kernel / "config") != CONFIG_SHA256
            or (kernel / "kernelrelease").read_text().strip() != RELEASE):
        raise ValueError("Unexpected kernel profile")
    check_initrd(ramdisk, layout, key)
    parts = {"--kernel": kernel / "Image", "--ramdisk": ramdisk, "--dtb": dtb}
    if digest(parts["--kernel"]) != IMAGE_SHA256:
        raise ValueError("Unexpected Shiba kernel image")
    return publish(HEADER, parts, output)


def publish(header, parts, output):
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        image = Path(directory) / "boot.img"
        args = [arg for pair in (header | parts).items() for arg in pair]
        subprocess.run(["mkbootimg", *args, "--output", image], check=True)
        if image.stat().st_size >= 32 * 1024 * 1024:
            raise ValueError("Image exceeds the temporary boot profile")
        raw = subprocess.check_output(["unpack_bootimg", "--boot_img", image, "--out",
                                       directory, "--format=mkbootimg", "-0"])
        if not raw.endswith(b"\0"):
            raise ValueError("Truncated boot metadata")
        fields = raw[:-1].decode().split("\0")
        if len(fields) != 2 * (len(header) + len(parts)):
            raise ValueError("Unexpected header fields")
        recovered = dict(zip(fields[::2], fields[1::2], strict=True))
        for label, part in parts.items():
            if Path(recovered.pop(label)).read_bytes() != part.read_bytes():
                raise ValueError(f"Changed component {label}")
        if recovered != header:
            raise ValueError("Header round trip failed")
        # Publish only a verified image and never replace an existing output.
        os.chmod(image, 0o600)
        os.link(image, output)
    return {"image": digest(output), "bytes": output.stat().st_size,
            **{name[2:]: digest(path) for name, path in parts.items()}}


# Signed factory releases with the same verified merged board tree. Match
# the whole release, archive and vbmeta tuple to reject a spliced report.
V4_AUDITS = (
    ("2026121001", "6ee3096eb3413cd70201a10306997cfd613b4d3b37c713ef5039974384187c6c",
     "911e381d3048e54218db7cb080f73d8681c6cba16176be9147eaed82d220ffc9"),
    ("2026121601", "f0e1b1266b424d9ef816842a46bcd9718a47089c584a362ce98a17da6596a0b7",
     "ac27ae3ffe8cb4b696fb3c9bd8b68ce69648dbfd6cc2d3fd7dd78c15233f4f3a"),
)


def verify_stock(audit):
    tree = audit["device_tree"]
    release = (audit["release"], audit.get("factory_sha256"), audit["vbmeta"]["sha256"])
    if (release not in V4_AUDITS
            or audit["vbmeta"]["flags"] != 0
            or tree["base_index"] != 3 or tree["overlay_index"] != 18
            or tree["merged_sha256"] != "5684db8f2aa64ff07ebf172c7d5c3bd3cf02df07df92db316cf22186e7de1e8d"
            or tree["board_id"] != 0x40306 or tree["board_rev"] != 0x10000):
        raise ValueError("Unexpected v4 factory or device tree")


def phosh_variant_config(config, *, callbacks, wifi_cycles, endurance, unplugged, meter=False, meter_long=False,
                         tick=False, domains=False, gpu_meter=False, main_meter=False, rates=False, wfi=False):
    # Normalize only the checked differences from noirq and Wi-Fi resume.
    # The embedded kernel must still match the full, original config.
    if (endurance and (unplugged or callbacks)) or ((endurance or unplugged) and not wifi_cycles):
        raise ValueError("Unexpected v4 settings for the Phosh Wi-Fi cycle profile")
    if (meter and not (callbacks and unplugged)) or (meter_long and not meter):
        raise ValueError("Unexpected v4 settings for the Phosh Wi-Fi meter")
    if tick and not meter_long:
        raise ValueError("Unexpected v4 settings for the Phosh timer comparison")
    if domains and not tick:
        raise ValueError("Unexpected v4 settings for the Phosh domain observation")
    if gpu_meter and not domains:
        raise ValueError("Unexpected v4 settings for the Phosh GPU meter observation")
    if main_meter and (not domains or gpu_meter):
        raise ValueError("Unexpected v4 settings for the Phosh main meter observation")
    if rates and (not domains or gpu_meter or main_meter):
        raise ValueError("Unexpected v4 settings for the Phosh rate observation")
    if wfi and (not domains or gpu_meter or main_meter or rates):
        raise ValueError("Unexpected v4 settings for the Phosh WFI observation")
    lines = config.splitlines(keepends=True)
    settings = [(b"CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=", callbacks),
                (b"CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=", wifi_cycles),
                (b"CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=", endurance),
                (b"CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=", unplugged),
                (b"CONFIG_SHIBA_PHOSH_METER_TEST=", meter),
                (b"CONFIG_SHIBA_PHOSH_METER_LONG_TEST=", meter_long),
                (b"CONFIG_SHIBA_PHOSH_TICK_TEST=", tick),
                (b"CONFIG_SHIBA_PHOSH_DOMAIN_TEST=", domains),
                (b"CONFIG_SHIBA_PHOSH_GPU_METER_TEST=", gpu_meter),
                (b"CONFIG_SHIBA_PHOSH_MAIN_METER_TEST=", main_meter),
                (b"CONFIG_SHIBA_PHOSH_RATE_TEST=", rates),
                (b"CONFIG_SHIBA_PHOSH_WFI_TEST=", wfi)]
    if meter:
        settings.extend((option, True) for option in (
            b"CONFIG_BATTERY_MAX17042=", b"CONFIG_SHIBA_MAX77759_GAUGE=", b"CONFIG_SHIBA_MAX77759_AUTO="))
    if tick:
        settings.extend(((b"CONFIG_TICK_ONESHOT=", True), (b"CONFIG_NO_HZ_COMMON=", True),
                         (b"CONFIG_HZ_PERIODIC=", False), (b"CONFIG_NO_HZ_FULL=", False)))
        if ([line for line in lines if line.startswith(b"CONFIG_HZ=")] != [b"CONFIG_HZ=250\n"] or
                [line for line in lines if line.startswith(b"CONFIG_NO_HZ_IDLE=")] != [b"CONFIG_NO_HZ_IDLE=y\n"]):
            raise ValueError("Unexpected v4 settings for the Phosh timer comparison")
    for setting, required in settings:
        values = [line for line in lines if line.startswith(setting)]
        if values != ([setting + b"y\n"] if required else []):
            raise ValueError("Unexpected v4 settings for " + setting[:-1].decode())
        if required:
            lines.remove(values[0])
    if tick:
        lines[lines.index(b"CONFIG_NO_HZ_IDLE=y\n")] = b"CONFIG_HZ_PERIODIC=y\n"
    if endurance or unplugged:
        values = [line for line in lines if line.startswith(b"CONFIG_LOG_BUF_SHIFT=")]
        if values != [b"CONFIG_LOG_BUF_SHIFT=22\n"]:
            raise ValueError("Unexpected v4 settings for the extended log buffer")
        lines[lines.index(values[0])] = b"CONFIG_LOG_BUF_SHIFT=17\n"
    return b"".join(lines)


def check_embedded(kernel, ramdisk, *, maintenance=False, keymint=False, keymint_test=False,
                   phosh_freezer=False, phosh_scsi=False, phosh_prepare=False, phosh_devpm=False, phosh_late=False,
                   phosh_noirq=False, phosh_callbacks=False, phosh_irq_timer=False, phosh_idle_loop=False,
                   phosh_power_wake=False,
                   phosh_idle_cycles=False, phosh_thaw_pcie=False, phosh_thaw_wifi=False, phosh_wifi_resume=False,
                   phosh_wifi_cycles=False, phosh_wifi_endurance=False, phosh_wifi_unplugged=False, phosh_wifi_meter=False,
                   phosh_wifi_meter_long=False, phosh_wifi_tick=False, phosh_wifi_domains=False,
                   phosh_wifi_gpu_meter=False, phosh_wifi_main_meter=False, phosh_wifi_rates=False, phosh_wifi_wfi=False,
                   reconnect=False, ufs_ready=False, ufs_geometry=False, storage_probe=False, storage_first=False, storage_counter=False, storage_third=False, storage_last=False, storage_pair=False, storage_walk=False, storage_open=False, storage_missing=False, storage_fallback=False, storage_ready=False, storage_generate=False, storage_follow=False, development_root=False, side_keys=False, gauge=False, wlan_phy_test=False, wlan_retain_test=False, wlan_release_test=False, wlan_host=False, wlan_transport=False, wlan_msi_preflight=False, wlan_client=False, wlan_attach=False, wlan_awake=False, wlan_freezer=False, wlan_slab=False):
    reader = storage_first or storage_counter or storage_third or storage_last or storage_pair or storage_walk or storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow
    profile = Path(__file__).resolve().parents[1] / "pkgs/kernel-handheld/verify-embedded.py"
    config = (kernel / "config").read_bytes()
    checks = runpy.run_path(str(profile))
    base = (kernel / "base.config").read_bytes()
    checked_config = phosh_variant_config(config, callbacks=phosh_callbacks, wifi_cycles=phosh_wifi_cycles,
                                          endurance=phosh_wifi_endurance, unplugged=phosh_wifi_unplugged,
                                          meter=phosh_wifi_meter, meter_long=phosh_wifi_meter_long,
                                          tick=phosh_wifi_tick, domains=phosh_wifi_domains,
                                          gpu_meter=phosh_wifi_gpu_meter, main_meter=phosh_wifi_main_meter,
                                          rates=phosh_wifi_rates, wfi=phosh_wifi_wfi)
    checked_side_keys = side_keys
    if phosh_wifi_cycles and not phosh_wifi_resume:
        raise ValueError("Unexpected v4 settings for the Phosh Wi-Fi cycles test")
    if phosh_wifi_resume and (not phosh_idle_cycles or phosh_thaw_pcie or phosh_thaw_wifi):
        raise ValueError("Unexpected v4 settings for the Phosh Wi-Fi resume test")
    if phosh_thaw_wifi and not phosh_thaw_pcie:
        raise ValueError("Unexpected v4 settings for the Phosh Wi-Fi test after thaw")
    if phosh_thaw_pcie and not phosh_idle_cycles:
        raise ValueError("Unexpected v4 settings for the Phosh PCIe test after thaw")
    if phosh_idle_cycles and not phosh_power_wake:
        raise ValueError("Unexpected v4 settings for the Phosh idle cycles test")
    if phosh_power_wake and not phosh_idle_loop:
        raise ValueError("Unexpected v4 settings for the Phosh Power wake test")
    if phosh_idle_loop and not phosh_irq_timer:
        raise ValueError("Unexpected v4 settings for the Phosh idle loop test")
    if phosh_irq_timer and not phosh_noirq:
        raise ValueError("Unexpected v4 settings for the Phosh IRQ timer test")
    # The short Wi-Fi cycles keep the Power IRQ armed even on a timer-only run.
    if phosh_callbacks and (not phosh_noirq or phosh_irq_timer != phosh_idle_loop or
                            phosh_power_wake != phosh_wifi_cycles):
        raise ValueError("Unexpected v4 settings for the Phosh noirq callbacks")
    if phosh_noirq and not phosh_late:
        raise ValueError("Unexpected v4 settings for the Phosh noirq test")
    if phosh_late and not phosh_devpm:
        raise ValueError("Unexpected v4 settings for the Phosh late PM test")
    if phosh_devpm and not phosh_prepare:
        raise ValueError("Unexpected v4 settings for the Phosh device PM test")
    if phosh_prepare and not phosh_scsi:
        raise ValueError("Unexpected v4 settings for the Phosh prepare test")
    if phosh_scsi and not phosh_freezer:
        raise ValueError("Unexpected v4 settings for the Phosh SCSI test")
    if phosh_freezer:
        if (not (side_keys and wlan_client and development_root and storage_follow) or
                wlan_attach or wlan_awake or wlan_freezer or wlan_slab):
            raise ValueError("Unexpected v4 settings for the Phosh freezer test")
        phosh = runpy.run_path(str(profile.with_name("verify-phosh-freezer.py")))
        checked_config = phosh["keys_config"](checked_config, scsi=phosh_scsi, prepare=phosh_prepare,
                                              devpm=phosh_devpm, late=phosh_late, noirq=phosh_noirq,
                                              irq_timer=phosh_irq_timer, idle_loop=phosh_idle_loop,
                                              power_wake=phosh_power_wake, idle_cycles=phosh_idle_cycles,
                                              thaw_pcie=phosh_thaw_pcie, thaw_wifi=phosh_thaw_wifi,
                                              wifi_resume=phosh_wifi_resume)
    if side_keys and wlan_client:
        # Validate the two GPIO settings separately, then check the standard
        # client profile. Keep both driver checks on the actual image below.
        keys = runpy.run_path(str(profile.with_name("verify-wlan-keys.py")))
        checked_config = keys["client_config"](base, checked_config, checks)
        checked_side_keys = False
    checks["verify"](base, checked_config,
                                          maintenance=maintenance, keymint=keymint, keymint_test=keymint_test,
                                          reconnect=reconnect, ufs_ready=ufs_ready, ufs_geometry=ufs_geometry,
                                          storage_probe=storage_probe, storage_first=storage_first, storage_counter=storage_counter, storage_third=storage_third, storage_last=storage_last, storage_pair=storage_pair, storage_walk=storage_walk, storage_open=storage_open, storage_missing=storage_missing, storage_fallback=storage_fallback, storage_ready=storage_ready, storage_generate=storage_generate, storage_follow=storage_follow, development_root=development_root, side_keys=checked_side_keys, gauge=gauge, wlan_phy_test=wlan_phy_test, wlan_retain_test=wlan_retain_test, wlan_release_test=wlan_release_test, wlan_host=wlan_host,
                         wlan_transport=wlan_transport, wlan_msi_preflight=wlan_msi_preflight,
                         wlan_client=wlan_client, wlan_attach=wlan_attach, wlan_awake=wlan_awake,
                         wlan_freezer=wlan_freezer, wlan_slab=wlan_slab)
    release = STABLE_RELEASE if hashlib.sha256(base).hexdigest() == checks["STABLE_CONFIG"] else RELEASE
    if (kernel / "kernelrelease").read_text().strip() != release:
        raise ValueError("Unexpected v4 kernel release")
    raw = (kernel / "Image").read_bytes()
    symbols = {}
    path_readers = []
    prepare_symbols = ("dpm_prepare", "dpm_complete", "shiba_dpm_rehearse")
    cycle_symbol = "shiba_dpm_cycle"
    late_symbol = "shiba_dpm_pinctrl"
    noirq_symbols = ("shiba_tcpm_quiesce", "shiba_dpm_irqs")
    # s2idle_wake is a generic kernel helper outside the isolated Phosh trials.
    idle_symbols = ("shiba_dpm_idle_wait", "s2idle_wake") if phosh_freezer else ("shiba_dpm_idle_wait",)
    power_symbol = "shiba_dpm_power_wait"
    for line in (kernel / "System.map").read_text().splitlines():
        address, kind, name = line.split()[:3]
        if name == "shiba_path_read":
            path_readers.append(kind)
        if name in prepare_symbols and (kind != "T" or name in symbols):
            raise ValueError("Unexpected Phosh prepare symbol")
        if name == cycle_symbol and (kind != "T" or name in symbols):
            raise ValueError("Unexpected Phosh device PM symbol")
        if name == late_symbol and (kind != "T" or name in symbols):
            raise ValueError("Unexpected Phosh late PM symbol")
        if name in noirq_symbols and (kind != "T" or name in symbols):
            raise ValueError("Unexpected Phosh noirq symbol")
        if name in idle_symbols and (kind != "T" or name in symbols):
            raise ValueError("Unexpected Phosh idle loop symbol")
        if name == power_symbol and (kind != "T" or name in symbols):
            raise ValueError("Unexpected Phosh Power wake symbol")
        symbols[name] = int(address, 16)

    def offset(name):
        index = symbols[name] - symbols["_text"]
        if not 0 <= index < len(raw):
            raise ValueError(f"Bad symbol offset for {name}")
        return index

    if raw[56:60] != b"ARM\x64" or digest(kernel / "Image") != (kernel / "Image.sha256").read_text().strip():
        raise ValueError("Unexpected embedded kernel image")
    if not raw.startswith(f"Linux version {release} ".encode(), offset("linux_banner")):
        raise ValueError("Unexpected v4 kernel banner")
    for name in ("shiba_reserve_scanout", "shiba_register_scanout", "shiba_display_handoff_probe_init"):
        offset(name)
    auto_gauge = phosh_wifi_meter or (development_root and not (gauge or side_keys or wlan_phy_test))
    if ("shiba_fg_auto_init" in symbols) != auto_gauge:
        raise ValueError("Unexpected automatic battery gauge registration")
    has_gauge = gauge or auto_gauge
    for symbol in ("shiba_fg_desc", "shiba_fg_regmap", "shiba_fg_readable", "shiba_fg_writeable"):
        if (symbol in symbols) != has_gauge:
            raise ValueError("Unexpected battery gauge driver")
    if (b"shiba-max77759-ro\0" in raw) != has_gauge:
        raise ValueError("Unexpected battery gauge client")
    if raw.count(b"shiba-meter: phase=") != int(phosh_wifi_meter):
        raise ValueError("Unexpected Phosh battery meter observation")
    if raw.count(b"shiba-cl0: pre-thaw left=%u") != int(phosh_wifi_meter_long):
        raise ValueError("Unexpected Phosh pre-thaw watchdog observation")
    if raw.count(b"shiba-dpm: tickless=%u arch_timer_irqs=") != int(phosh_wifi_tick):
        raise ValueError("Unexpected Phosh tick observation")
    if (raw.count(b"shiba-dpm: domains=") != int(phosh_wifi_domains) or
            (phosh_wifi_domains and b"shiba-dpm: domains=%02x,%02x,%02x,%02x,%02x\n" not in raw)):
        raise ValueError("Unexpected Phosh domain observation")
    if (raw.count(b"shiba-dpm: gpu_meter=") != int(phosh_wifi_gpu_meter) or
            (phosh_wifi_gpu_meter and b"shiba-dpm: gpu_meter=%llu,%u,%llu,%llu,%llu\n" not in raw)):
        raise ValueError("Unexpected Phosh GPU meter observation")
    if (raw.count(b"shiba-dpm: main_meter=") != int(phosh_wifi_main_meter) or
            (phosh_wifi_main_meter and b"shiba-dpm: main_meter=%llu,%u,%llu,%llu,%llu,%llu\n" not in raw)):
        raise ValueError("Unexpected Phosh main meter observation")
    if raw.count(b"shiba_rate_samples\0") != int(phosh_wifi_rates):
        raise ValueError("Unexpected Phosh rate observation")
    if raw.count(b"shiba_wfi_samples\0") != int(phosh_wifi_wfi):
        raise ValueError("Unexpected Phosh WFI observation")
    if (("gpio_keys_probe" in symbols) != side_keys or
            ("gpio_keys_device_driver" in symbols) != side_keys or
            (b"gpio-keys\0" in raw) != side_keys):
        raise ValueError("Unexpected side key driver")
    if (b"Shiba side keys active without system wake" in raw) != (side_keys and wlan_client):
        raise ValueError("Unexpected side key wake policy")
    if ("dev_attr_shiba_slot_confirm" in symbols) != maintenance:
        raise ValueError("Unexpected slot confirmation interface")
    for name, trigger in (("phy_set", "phy"), ("pll_set", "pll"), ("state_set", "phy-state"),
                          ("level_set", "level"), ("joint_set", "level-pll"), ("input_set", "input"),
                          ("gate_set", "gate"), ("source_set", "source"), ("setup_show", "setup"),
                          ("reset_set", "reset"), ("down_set", "pma-down"), ("cal_set", "pma-cal"),
                          ("l2_set", "pma-l2"), ("exit_set", "pma-exit"),
                          ("gating_set", "pma-gating"), ("cap_set", "dbi-cap"),
                          ("eq_set", "dbi-eq"), ("cal_eq_set", "pma-eq"),
                          ("eq_cycle_set", "pma-eq-cycle"),
                          ("hold_set", "pma-l2-hold"), ("sequence_set", "pma-sequence"),
                          ("power_set", "power"), ("clkreq_set", "clkreq"),
                          ("powered_set", "powered-source"), ("powered_reset_set", "powered-reset"),
                          ("powered_cal_set", "powered-cal"),
                          ("powered_sequence_set", "powered-sequence"), ("retain_set", "retain"),
                          ("release_set", "release"), ("mode_set", "mode"),
                          ("linkdown_set", "linkdown"), ("pending_set", "pending"),
                          ("qch_set", "qch"), ("mnak_set", "mnak"),
                          ("root_port_set", "root-port"), ("port_cal_set", "port-cal"),
                          ("port_timing_set", "port-timing"), ("link_state_set", "link-state"),
                          ("bridge_set", "bridge"), ("train_set", "train"),
                          ("route_set", "route"), ("id_set", "id"), ("header_set", "header"),
                          ("inventory_set", "inventory"), ("caps_set", "caps"), ("rom_set", "rom"), ("rom_size_set", "rom-size"), ("extcfg_set", "extcfg"), ("extcaps_set", "extcaps"), ("pcie_ctl_set", "pcie-ctl"), ("rcb_set", "rcb"), ("ep_intx_set", "ep-intx"), ("common_clock_set", "common-clock"), ("retrain_set", "retrain"), ("l1ss_set", "l1ss"), ("pci_read_set", "pci-read"), ("pci_ext_set", "pci-ext"), ("pci_vc_set", "pci-vc"), ("root_setup_set", "root-setup"), ("root_scan_set", "root-scan"), ("ep_scan_set", "ep-scan"), ("live_scan_set", "live-scan"), ("claim_set", "claim"), ("match_set", "match"), ("owned_layout_set", "owned-layout"), ("owned_decode_set", "owned-decode"), ("owned_chipid_set", "owned-chipid"), ("live_config_set", "live-config"), ("pme_set", "pme"), ("selector_set", "selector"), ("page_set", "page"), ("chipid_set", "chipid"), ("erom_set", "erom"), ("oobr_set", "oobr"),
                          ("oobr_cores_set", "oobr-cores"), ("coreinfo_set", "coreinfo"), ("erom1_set", "erom1"), ("erom2_set", "erom2"), ("erom2_cores_set", "erom2-cores"), ("bars_set", "bars"), ("windows_set", "windows"),
                          ("atu_stage_set", "atu-stage"), ("atu_toggle_set", "atu-toggle"),
                          ("bridge_mem_set", "bridge-mem"), ("bridge_size_set", "bridge-size"), ("bridge_serr_set", "bridge-serr"), ("bridge_rrs_set", "bridge-rrs"), ("bridge_intx_set", "bridge-intx"), ("assign_set", "assign"), ("layout_set", "layout"), ("decode_set", "decode")):
        required = {"release": wlan_release_test, "mode": wlan_release_test,
                    "linkdown": wlan_release_test, "pending": wlan_release_test, "qch": wlan_release_test,
                    "mnak": wlan_release_test, "root-port": wlan_release_test,
                    "port-cal": wlan_release_test, "port-timing": wlan_release_test,
                    "link-state": wlan_release_test, "bridge": wlan_release_test, "train": wlan_release_test,
                    "route": wlan_release_test, "id": wlan_release_test, "header": wlan_release_test,
                    "inventory": wlan_release_test, "caps": wlan_release_test, "rom": wlan_release_test, "rom-size": wlan_release_test, "extcfg": wlan_release_test, "extcaps": wlan_release_test, "pcie-ctl": wlan_release_test, "rcb": wlan_release_test, "ep-intx": wlan_release_test, "common-clock": wlan_release_test, "retrain": wlan_release_test, "l1ss": wlan_release_test, "pci-read": wlan_release_test, "pci-ext": wlan_release_test, "pci-vc": wlan_release_test, "root-setup": wlan_release_test, "root-scan": wlan_release_test, "ep-scan": wlan_release_test, "live-scan": wlan_release_test, "claim": wlan_release_test, "match": wlan_release_test, "owned-layout": wlan_release_test, "owned-decode": wlan_release_test, "owned-chipid": wlan_release_test, "live-config": wlan_release_test, "pme": wlan_release_test, "selector": wlan_release_test, "page": wlan_release_test, "chipid": wlan_release_test, "erom": wlan_release_test, "oobr": wlan_release_test,
                    "oobr-cores": wlan_release_test, "coreinfo": wlan_release_test, "erom1": wlan_release_test, "erom2": wlan_release_test, "erom2-cores": wlan_release_test, "bars": wlan_release_test, "windows": wlan_release_test,
                    "atu-stage": wlan_release_test, "atu-toggle": wlan_release_test,
                    "bridge-mem": wlan_release_test, "bridge-size": wlan_release_test, "bridge-serr": wlan_release_test, "bridge-rrs": wlan_release_test, "bridge-intx": wlan_release_test, "assign": wlan_release_test, "layout": wlan_release_test, "decode": wlan_release_test,
                    "retain": wlan_retain_test}.get(trigger, wlan_phy_test)
        # The retained host reuses the PHY code without exporting the experiments.
        required = required and not wlan_host
        # The host owns the same labeled MMIO and PCI resources. Their
        # names survive even though the corresponding debugfs callbacks do not.
        label_required = required or (wlan_host and trigger == "claim")
        symbol = f"shiba_wlan_{name}"
        if ((symbol in symbols) != required or
                (f"shiba-wlan-{trigger}\0".encode() in raw) != label_required):
            raise ValueError("Unexpected WLAN PHY test")
        if required:
            offset(symbol)
    snapshot = development_root and not wlan_host
    if (("shiba_wlan_init" in symbols) != snapshot or
            ("shiba_wlan_clocks_show" in symbols) != snapshot or
            ("shiba_wlan_elbi_show" in symbols) != snapshot or
            ("shiba_wlan_perst_set" in symbols) != snapshot or
            (b"shiba-wlan-perst\0" in raw) != snapshot or
            (b"shiba-wlan-clocks\0" in raw) != development_root or
            (b"shiba-wlan-elbi\0" in raw) != development_root or
            (b"shiba-wlan-pcie: channel 1 resources verified" in raw) != snapshot):
        raise ValueError("Unexpected WLAN PCIe snapshot")
    if snapshot:
        offset("shiba_wlan_init")
        offset("shiba_wlan_clocks_show")
        offset("shiba_wlan_elbi_show")
        offset("shiba_wlan_perst_set")
    for name in ("shiba_host_driver", "shiba_host_probe", "shiba_host_shutdown",
                 "shiba_host_read", "shiba_host_write"):
        if (name in symbols) != wlan_host:
            raise ValueError("Unexpected WLAN host driver")
        if wlan_host:
            offset(name)
    for name in ("shiba_dma_driver", "shiba_dma_probe", "shiba_wlan_msi_irq",
                 "dw_handle_msi_irq", "dw_pcie_free_msi"):
        present = wlan_transport or (wlan_client and not name.startswith("shiba_dma_"))
        if (name in symbols) != present:
            raise ValueError("Unexpected WLAN transport")
        if present:
            offset(name)
    if (b"shiba-wlan-dma\0" in raw) != wlan_transport:
        raise ValueError("Unexpected WLAN DMA name")
    if (b"MSI preflight virq=%d vectors=1 hwirq=0 masked=1 master=0 freed=1 restored=1" in raw) != wlan_msi_preflight:
        raise ValueError("Unexpected WLAN MSI preflight")
    if (b"shiba-wlan-host\0" in raw) != wlan_host:
        raise ValueError("Unexpected WLAN host name")
    # The Phosh profile validates the restart option in keys_config() and
    # keeps the installed-root boot policy. Its DHD binary is restartable.
    restartable = wlan_awake or phosh_wifi_resume
    if wlan_host:
        if ("shiba_wlan_snapshot" in symbols or
                any(s.startswith("shiba_wlan_") and s.endswith("_fops") for s in symbols) or
                b"shiba-wlan-pcie: snapshot unavailable" in raw):
            raise ValueError("Unexpected WLAN PCIe snapshot")
        if wlan_client:
            for name in ("dhd_module_init", "shiba_activate", "dhdpcie_pci_probe",
                         "wl_cfg80211_ops", "nci_scan"):
                if name not in symbols:
                    raise ValueError("Missing DHD driver")
                offset(name)
            activation = b"shiba_wifi_awake\0" if restartable else b"shiba_wifi_activate\0"
            if b"pcieh\0" not in raw or activation not in raw:
                raise ValueError("Missing DHD activation")
            if restartable and b"shiba_wifi_activate\0" in raw:
                raise ValueError("Unexpected automatic activation")
            if restartable and (b"shiba wlan: radio released" not in raw or
                                b"radio cycle=%u irq=1 drained=1 restored=1" not in raw or
                                "dev_attr_ram_idle" not in symbols):
                raise ValueError("Missing DHD teardown")
            if not wlan_attach and b"firmware country verified" not in raw:
                raise ValueError("Missing DHD regulatory check")
        elif (any(s.startswith(("dhd_", "dhdpcie_", "bcmdhd_")) for s in symbols) or
              b"pcieh\0" in raw or b"bcmdhd\0" in raw or b"shiba_wifi_activate\0" in raw):
            raise ValueError("Unexpected DHD driver")
        if (b"preflight entering PCI setup" in raw) != wlan_attach:
            raise ValueError("Unexpected DHD attach preflight")
    for name in ("shiba_tcpm_driver", "dwc3_handoff_set_role", "shiba_tcpc_irq_thread"):
        if (name in symbols) != (reconnect or ufs_ready or ufs_geometry or storage_probe or reader):
            raise ValueError("Unexpected USB reconnect driver")
    if not restartable and b"shiba_wifi_awake\0" in raw:
        raise ValueError("Unexpected awake activation")
    if phosh_freezer and not phosh_wifi_resume and (
            "dev_attr_ram_idle" in symbols or "shiba_host_restart" in symbols or
            b"shiba wlan: radio released" in raw or b"radio cycle=" in raw):
        raise ValueError("Unexpected DHD restart")
    pktid = b"shiba wlan: pktid map=%s posted=%u returned=%u reclaimed=%u errors=%u\n"
    if raw.count(b"shiba wlan: pktid ") != int(restartable) or (restartable and pktid not in raw):
        raise ValueError("Unexpected DHD packet IDs")
    batch = b"shiba wlan: rx batch mapped=%u empty=%u tail=%u\n"
    if raw.count(b"shiba wlan: rx batch ") != int(restartable) or (restartable and batch not in raw):
        raise ValueError("Unexpected DHD RX batch")
    drain = (b"shiba wlan: packet drain refs=%d packets=%d pool=%u pending=%u "
             b"maps=%lld unmaps=%lld tx_bytes=%lld bidir_bytes=%lld errors=%d\n")
    if (raw.count(b"shiba wlan: packet drain ") != int(restartable) or
            (restartable and drain not in raw) or ("shiba_rx_drain" in symbols) != restartable):
        raise ValueError("Unexpected DHD packet drain")
    if restartable:
        offset("shiba_rx_drain")
    if (b"slab_debug=F,kmalloc-2k" in raw) != wlan_slab:
        raise ValueError("Unexpected WLAN slab checks")
    paths = wlan_freezer and not wlan_slab
    if (b"shiba_skb_path\0" in raw) != paths:
        raise ValueError("Unexpected skb path marker")
    if path_readers != (["t"] if paths else []):
        raise ValueError("Unexpected skb path reader")
    if paths:
        offset("shiba_path_read")
    phosh_markers = (b"phosh freezer begin host idle\n", b"phosh freezer thawed host idle\n")
    if (raw.count(b"phosh freezer ") != len(phosh_markers) * int(phosh_freezer) or
            any(raw.count(marker) != int(phosh_freezer) for marker in phosh_markers)):
        raise ValueError("Unexpected Phosh freezer markers")
    if (raw.count(b"phosh idle cycle=") != int(phosh_idle_cycles) or
            (phosh_idle_cycles and b"phosh idle cycle=%u begin\n" not in raw)):
        raise ValueError("Unexpected Phosh idle cycle marker")
    thaw_markers = (b"phosh PCIe start after thaw\n", b"phosh PCIe stopped after thaw\n")
    if (raw.count(b"phosh PCIe ") != len(thaw_markers) * int(phosh_thaw_pcie) or
            any(raw.count(marker) != int(phosh_thaw_pcie) for marker in thaw_markers)):
        raise ValueError("Unexpected Phosh PCIe markers after thaw")
    if (raw.count(b"phosh Wi-Fi ") != int(phosh_thaw_wifi or phosh_wifi_resume) or
            (phosh_thaw_wifi and b"phosh Wi-Fi client accepted after thaw\n" not in raw) or
            (phosh_wifi_resume and b"phosh Wi-Fi restart after thaw\n" not in raw)):
        raise ValueError("Unexpected Phosh Wi-Fi marker after thaw")
    freezer = wlan_freezer or phosh_freezer
    for name in ("dev_attr_freezer_test", "freezer_test_store", "freeze_processes",
                 "freeze_kernel_threads", "thaw_processes", "thaw_kernel_threads",
                 "shiba_ufs_check_freeze"):
        if (name in symbols) != freezer:
            raise ValueError("Unexpected Phosh freezer test" if phosh_freezer else "Unexpected WLAN freezer test")
        if freezer:
            offset(name)
    if (b"shiba-ufs: frozen scsi=%llu mgmt=%llu tm=%llu uic=%llu" in raw) != freezer:
        raise ValueError("Unexpected UFS freezer observation")
    if (raw.count(b"shiba-ufs: queues ") != int(freezer) or
            (freezer and b"shiba-ufs: queues drained=4 quiesced=4 pm_only=4 resumed=4 released=4\n" not in raw)):
        raise ValueError("Unexpected UFS queue drain")
    retained = b"shiba-ufs: retained device_suspend=1 host_suspend=1 host_resume=1 device_resume=1\n"
    if raw.count(b"shiba-ufs: retained") != int(freezer) or (freezer and retained not in raw):
        raise ValueError("Unexpected UFS retained callbacks")
    wlun = b"shiba-ufs: wlun drained=1 quiesced=1 pm_only=1 resumed=1 released=1\n"
    if raw.count(b"shiba-ufs: wlun") != int(freezer) or (freezer and wlun not in raw):
        raise ValueError("Unexpected UFS WLUN quiesce")
    scsi = b"shiba-ufs: scsi bus suspended=7 resumed=7 disks=4 unbound=2 host=1\n"
    if raw.count(b"shiba-ufs: scsi bus ") != int(phosh_scsi) or (phosh_scsi and scsi not in raw):
        raise ValueError("Unexpected UFS SCSI bus observation")
    if ("shiba_sd_pm_ready" in symbols) != phosh_scsi:
        raise ValueError("Unexpected Phosh SCSI test")
    if phosh_scsi:
        offset("shiba_sd_pm_ready")
    prepare = b"shiba-dpm: prepared=%u completed=%u prepare_calls=%u complete_calls=%u\n"
    if raw.count(b"shiba-dpm: prepared=") != int(phosh_prepare) or (phosh_prepare and prepare not in raw):
        raise ValueError("Unexpected Phosh prepare observation")
    for name in prepare_symbols:
        if (name in symbols) != phosh_prepare:
            raise ValueError("Unexpected Phosh prepare symbol")
        if phosh_prepare:
            offset(name)
    cycle = (b"shiba-dpm: suspended=%u resumed=%u suspend_calls=%u resume_calls=%u "
             b"direct=%u syscore=%u\n")
    if raw.count(b"shiba-dpm: suspended=") != int(phosh_devpm) or (phosh_devpm and cycle not in raw):
        raise ValueError("Unexpected Phosh device PM observation")
    if (cycle_symbol in symbols) != phosh_devpm:
        raise ValueError("Unexpected Phosh device PM symbol")
    if phosh_devpm:
        offset(cycle_symbol)
    late = b"shiba-dpm: late=%u early=%u late_calls=%u early_calls=%u pinctrl=%u\n"
    if raw.count(b"shiba-dpm: late=") != int(phosh_late) or (phosh_late and late not in raw):
        raise ValueError("Unexpected Phosh late PM observation")
    direct = b"shiba-dpm: direct_restored=%u sync_preserved=%u\n"
    if raw.count(b"shiba-dpm: direct_restored=") != int(phosh_late) or (phosh_late and direct not in raw):
        raise ValueError("Unexpected direct completion observation")
    if (late_symbol in symbols) != phosh_late:
        raise ValueError("Unexpected Phosh late PM symbol")
    if phosh_late:
        offset(late_symbol)
    noirq = b"shiba-dpm: noirq=%u restored=%u suspend_noirq=%u resume_noirq=%u\n"
    if raw.count(b"shiba-dpm: noirq=") != int(phosh_noirq) or (phosh_noirq and noirq not in raw):
        raise ValueError("Unexpected Phosh noirq observation")
    irqs = b"shiba-dpm: irqs=%u masked=%u unmasked=%u\n"
    if raw.count(b"shiba-dpm: irqs=") != int(phosh_noirq) or (phosh_noirq and irqs not in raw):
        raise ValueError("Unexpected Phosh IRQ observation")
    for name in noirq_symbols:
        if (name in symbols) != phosh_noirq:
            raise ValueError("Unexpected Phosh noirq symbol")
        if phosh_noirq:
            offset(name)
    callbacks = b"shiba-callbacks: pmu=1/1 i2c=1/1 usi=2 buses=4/4\n"
    if raw.count(b"shiba-callbacks: pmu=") != int(phosh_callbacks) or (phosh_callbacks and callbacks not in raw):
        raise ValueError("Unexpected Phosh noirq callback observation")
    timer = b"shiba-dpm: timer_ms=%u fired_us=%u completed_us=%u still_masked=%u\n"
    if raw.count(b"shiba-dpm: timer_ms=") != int(phosh_irq_timer) or (phosh_irq_timer and timer not in raw):
        raise ValueError("Unexpected Phosh IRQ timer observation")
    idle = b"shiba-dpm: idle_ms=%u fired_us=%u returned_us=%u entered=%u fallback=%u masked=%u\n"
    if raw.count(b"shiba-dpm: idle_ms=") != int(phosh_idle_loop) or (phosh_idle_loop and idle not in raw):
        raise ValueError("Unexpected Phosh idle loop observation")
    for name in idle_symbols:
        if (name in symbols) != phosh_idle_loop:
            raise ValueError("Unexpected Phosh idle loop symbol")
        if phosh_idle_loop:
            offset(name)
    power = b"shiba-dpm: power_irq=%u entered=%u fallback=%u returned_us=%u masked=%u\n"
    if raw.count(b"shiba-dpm: power_irq=") != int(phosh_power_wake) or (phosh_power_wake and power not in raw):
        raise ValueError("Unexpected Phosh Power wake observation")
    if (power_symbol in symbols) != phosh_power_wake:
        raise ValueError("Unexpected Phosh Power wake symbol")
    if phosh_power_wake:
        offset(power_symbol)
    if "pm_suspend" in symbols or "suspend_devices_and_enter" in symbols:
        raise ValueError("Unexpected device suspend")
    if ("shiba_ufs_ready_test" in symbols) != ufs_ready or (b"shiba-ufs-ready: begin=" in raw) != ufs_ready:
        raise ValueError("Unexpected UFS readiness diagnostic")
    if ufs_ready:
        offset("shiba_ufs_ready_test")
    if (("shiba_ufs_geometry_test" in symbols) != ufs_geometry or
            (b"shiba-ufs-geometry: region0=" in raw) != ufs_geometry):
        raise ValueError("Unexpected UFS geometry diagnostic")
    if ufs_geometry:
        offset("shiba_ufs_geometry_test")
    if any(name.startswith(("shiba_ufs_rpmb_", "shiba_rpmb_")) for name in symbols) != reader:
        raise ValueError("Unexpected RPMB reader")
    for name in ("shiba_ufs_rpmb_open", "shiba_ufs_rpmb_read", "shiba_ufs_rpmb_close",
                 "shiba_storage_trial", "shiba_storage_exchange", "shiba_storage_first_read",
                 "dev_attr_shiba_storage_first"):
        if (name in symbols) != reader:
            raise ValueError("Unexpected Trusty first read")
        if reader:
            offset(name)
    for name in ("trusty_driver_init", "virtio_tipc_driver"):
        if (name in symbols) != (keymint or keymint_test or storage_probe or reader):
            raise ValueError("Unexpected Trusty transport")
    if (("dev_attr_storage_probe" in symbols) != storage_probe or
            (b"com.android.trusty.storage.proxy\0" in raw) != (storage_probe or reader)):
        raise ValueError("Unexpected Trusty storage probe")
    for name in ("shiba_storage_ready_phase", "dev_attr_shiba_storage_ready"):
        if (name in symbols) != (storage_ready or storage_generate or storage_follow):
            raise ValueError("Unexpected Trusty ready diagnostic")
        if storage_ready or storage_generate or storage_follow:
            offset(name)
    if ("shiba_storage_generate_claim" in symbols) != (storage_generate or storage_follow):
        raise ValueError("Unexpected KeyMint generation gate")
    if storage_generate or storage_follow:
        offset("shiba_storage_generate_claim")
    if ((b"disposable-luks\n\0" in raw) != (storage_follow and not development_root)
            or (b"development-luks\n\0" in raw) != development_root):
        raise ValueError("Unexpected Trusty follow-up trigger")
    if (b"ready-generate\n\0" in raw) != storage_generate:
        raise ValueError("Unexpected Trusty generation trigger")
    if (b"ready-once\n\0" in raw) != storage_ready:
        raise ValueError("Unexpected Trusty ready trigger")
    if (b"missing-both\n\0" in raw) != storage_fallback:
        raise ValueError("Unexpected Trusty alternate-file trigger")
    if (b"missing-once\n\0" in raw) != storage_missing:
        raise ValueError("Unexpected Trusty missing-file trigger")
    if (b"inspect-open\n\0" in raw) != storage_open:
        raise ValueError("Unexpected Trusty file-classifier trigger")
    if (b"read-walk\n\0" in raw) != storage_walk:
        raise ValueError("Unexpected Trusty bounded-read trigger")
    if (b"read-pair\n\0" in raw) != storage_pair:
        raise ValueError("Unexpected Trusty two-block trigger")
    if (b"read-last\n\0" in raw) != storage_last:
        raise ValueError("Unexpected Trusty final-read trigger")
    if (b"read-third\n\0" in raw) != storage_third:
        raise ValueError("Unexpected Trusty third-read trigger")
    if (b"read-counter\n\0" in raw) != storage_counter:
        raise ValueError("Unexpected Trusty counter trigger")
    if storage_probe:
        offset("dev_attr_storage_probe")
    for name in ("shiba_keymint_log_driver", "dev_attr_keymint_counts"):
        if (name in symbols) != keymint_test:
            raise ValueError("Unexpected Trusty log observer")
    if ("dev_attr_keymint_ipc_counts" in symbols) != keymint_test:
        raise ValueError("Unexpected Trusty IPC counters")
    if ("dev_attr_keymint_rx_ring" in symbols) != keymint_test:
        raise ValueError("Unexpected Trusty RX ring reader")
    if keymint or keymint_test or storage_probe or reader:
        # An earlier initcall tries to negotiate FF-A before the host proxy
        # owns the interface. Verify the order in this linked image.
        def initcall(suffix):
            entries = [offset(name) for name in symbols
                       if name.startswith("__initcall") and name.endswith("_" + suffix)]
            if len(entries) != 1:
                raise ValueError(f"Missing or ambiguous initcall for {suffix}")
            return entries[0]

        if initcall("finalize_pkvm6s") >= initcall("trusty_driver_init7"):
            raise ValueError("Trusty initialization precedes protected KVM")
        if b"com.android.trusty.keymint\0" not in raw:
            raise ValueError("Missing KeyMint service filter")
        if ((b"shiba-disposable-v1" in raw) != (keymint_test or storage_generate or
                                                 (storage_follow and not development_root))
                or (b"shiba-devel-root-v1" in raw) != development_root):
            raise ValueError("Unexpected disposable KeyMint filter")
    if gzip.decompress(raw[offset("kernel_config_data"):offset("kernel_config_data_end")]) != config:
        raise ValueError("Embedded kernel config mismatch")
    if phosh_wifi_unplugged:
        # Ordinary callback kernels may support a physical first wake.
        # The meter image must keep all three waits on the timer.
        if (raw.count(b"freeze-1-power\0") > int(phosh_callbacks and not phosh_wifi_meter) or
                raw.count(b"shiba-unplugged: tcpm idle hold=%u") != 1 or
                raw.count(b"shiba-unplugged: dwc3 retained resume=%u") != 1):
            raise ValueError("Unexpected Phosh unplugged controls")
    length, = struct.unpack_from("<Q", raw, offset("__initramfs_size"))
    start = offset("__initramfs_start")
    if length != ramdisk.stat().st_size or raw[start:start + length] != ramdisk.read_bytes():
        raise ValueError("Embedded initrd mismatch")
    return raw


LEGACY_MAGIC = b"\x02\x21\x4c\x18"
LEGACY_BLOCK = 8 * 1024 * 1024


def write_legacy_kernel(stream, raw):
    # The Pixel loader rejects a compressed legacy block larger than 8 MiB.
    # A full block of already compressed initrd data can expand beyond that.
    # Keep a single legacy frame and split only blocks which would overflow.
    def block(chunk):
        encoded = subprocess.check_output(["lz4", "-l", "-12", "-c"], input=chunk)
        length = int.from_bytes(encoded[4:8], "little")
        if encoded[:4] != LEGACY_MAGIC or not length or length != len(encoded) - 8:
            raise ValueError("Expected one legacy LZ4 block")
        if length <= LEGACY_BLOCK:
            stream.write(encoded[4:])
        elif len(chunk) > LEGACY_BLOCK // 2:
            block(chunk[:LEGACY_BLOCK // 2])
            block(chunk[LEGACY_BLOCK // 2:])
        else:
            raise ValueError("Oversized legacy LZ4 block")

    stream.write(LEGACY_MAGIC)
    for offset in range(0, len(raw), LEGACY_BLOCK):
        block(raw[offset:offset + LEGACY_BLOCK])


def build_v4(kernel, ramdisk, audit, layout, key, output, *, defer_wifi=False, boot_wifi=False, maintenance=False, keymint=False,
             keymint_stage=False, phosh_freezer=False, phosh_scsi=False, phosh_prepare=False, phosh_devpm=False,
             phosh_late=False, phosh_noirq=False, phosh_callbacks=False, phosh_irq_timer=False, phosh_idle_loop=False,
             phosh_power_wake=False,
             phosh_idle_cycles=False, phosh_thaw_pcie=False, phosh_thaw_wifi=False, phosh_wifi_resume=False,
             phosh_wifi_cycles=False, phosh_wifi_endurance=False, phosh_wifi_unplugged=False, phosh_wifi_meter=False,
             phosh_wifi_meter_long=False, phosh_wifi_nohz=None, phosh_wifi_domains=False,
             phosh_wifi_gpu_meter=False, phosh_wifi_main_meter=False, phosh_wifi_rates=False, phosh_wifi_wfi=False,
             keymint_test=False, reconnect=False, auto_reconnect=False, ufs_ready=False,
             ufs_geometry=False, storage_probe=False, storage_first=False, storage_counter=False, storage_third=False, storage_last=False, storage_pair=False, storage_walk=False, storage_open=False, storage_missing=False, storage_fallback=False, storage_ready=False, storage_generate=False, storage_follow=False, development_root=False, side_keys=False, gauge=False, wlan_phy_test=False, wlan_retain_test=False, wlan_release_test=False,
             wlan_pci_test=False, wlan_host=False, wlan_transport=False, wlan_msi_preflight=False, wlan_client=False, wlan_attach=False, wlan_awake=False, wlan_freezer=False, wlan_slab=False):
    if phosh_wifi_nohz is not None and (phosh_wifi_nohz not in ("on", "off") or not phosh_wifi_meter_long):
        raise ValueError("Unexpected v4 settings for the Phosh timer comparison")
    if phosh_wifi_domains and phosh_wifi_nohz != "on":
        raise ValueError("Unexpected v4 settings for the Phosh domain observation")
    if wlan_pci_test and (wlan_host or not (development_root and wlan_release_test)):
        raise ValueError("PCI discovery requires the WLAN release profile")
    if phosh_wifi_unplugged and (not phosh_wifi_cycles or not defer_wifi or boot_wifi or phosh_wifi_endurance):
        raise ValueError("--phosh-wifi-unplugged requires --defer-wifi and the short Phosh Wi-Fi cycles test")
    if phosh_wifi_endurance and (not phosh_wifi_cycles or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-wifi-endurance requires --defer-wifi and the Phosh Wi-Fi cycles test")
    if phosh_wifi_cycles and (not phosh_wifi_resume or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-wifi-cycles requires --defer-wifi and the Phosh Wi-Fi resume test")
    if phosh_wifi_resume and (not phosh_idle_cycles or phosh_thaw_pcie or phosh_thaw_wifi or
                              not defer_wifi or boot_wifi or wlan_awake or wlan_freezer):
        raise ValueError("--phosh-wifi-resume requires --defer-wifi and the Phosh idle cycles test")
    if phosh_thaw_wifi and (not phosh_thaw_pcie or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-thaw-wifi requires --defer-wifi and the Phosh PCIe test after thaw")
    if phosh_thaw_pcie and (not phosh_idle_cycles or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-thaw-pcie requires --defer-wifi and the Phosh idle cycles test")
    if phosh_idle_cycles and (not phosh_power_wake or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-idle-cycles requires --defer-wifi and the Phosh Power wake test")
    if phosh_power_wake and (not phosh_idle_loop or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-power-wake requires --defer-wifi and the Phosh idle loop test")
    if phosh_idle_loop and (not phosh_irq_timer or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-idle-loop requires --defer-wifi and the Phosh IRQ timer test")
    if phosh_irq_timer and (not phosh_noirq or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-irq-timer requires --defer-wifi and the Phosh noirq test")
    if phosh_callbacks and (not phosh_noirq or phosh_irq_timer != phosh_idle_loop or
                            phosh_power_wake != phosh_wifi_cycles or phosh_wifi_endurance or
                            not defer_wifi or boot_wifi):
        raise ValueError("Phosh callbacks require --defer-wifi and immediate resume, one idle loop or short Wi-Fi cycles")
    if phosh_noirq and (not phosh_late or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-noirq requires --defer-wifi and the Phosh late PM test")
    if phosh_late and (not phosh_devpm or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-late requires --defer-wifi and the Phosh device PM test")
    if phosh_devpm and (not phosh_prepare or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-devpm requires --defer-wifi and the Phosh prepare test")
    if phosh_prepare and (not phosh_scsi or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-prepare requires --defer-wifi and the Phosh SCSI test")
    if phosh_scsi and (not phosh_freezer or not defer_wifi or boot_wifi):
        raise ValueError("--phosh-scsi requires --defer-wifi and the Phosh freezer")
    if phosh_freezer and (not defer_wifi or boot_wifi):
        raise ValueError("--phosh-freezer requires --defer-wifi")
    if boot_wifi and (not (side_keys and wlan_client) or defer_wifi):
        raise ValueError("--boot-wifi requires --wlan-keys without --defer-wifi")
    if side_keys and wlan_client and not (defer_wifi or boot_wifi):
        raise ValueError("--wlan-keys requires --defer-wifi or --boot-wifi")
    storage_follow = storage_follow or keymint_stage or development_root
    reader = storage_first or storage_counter or storage_third or storage_last or storage_pair or storage_walk or storage_open or storage_missing or storage_fallback or storage_ready or storage_generate or storage_follow
    verify_stock(json.loads(audit.read_bytes()))
    release = (kernel / "kernelrelease").read_text().strip()
    if release not in (RELEASE, STABLE_RELEASE):
        raise ValueError("Unexpected v4 kernel release")
    if (release == STABLE_RELEASE or defer_wifi) and (
            not (wlan_client and development_root) or wlan_attach or wlan_awake):
        raise ValueError("Unexpected v4 settings for the ordinary Wi-Fi client")
    check_initrd(ramdisk, layout, key, release=release, keymint_stage=keymint_stage, development_root=development_root,
                 auto_reconnect=auto_reconnect or ufs_ready or ufs_geometry or storage_probe or reader)
    raw = check_embedded(kernel, ramdisk, maintenance=maintenance, keymint=keymint,
                         phosh_freezer=phosh_freezer, phosh_scsi=phosh_scsi, phosh_prepare=phosh_prepare,
                         phosh_devpm=phosh_devpm, phosh_late=phosh_late, phosh_noirq=phosh_noirq,
                         phosh_callbacks=phosh_callbacks,
                         phosh_irq_timer=phosh_irq_timer, phosh_idle_loop=phosh_idle_loop,
                         phosh_power_wake=phosh_power_wake, phosh_idle_cycles=phosh_idle_cycles,
                         phosh_thaw_pcie=phosh_thaw_pcie, phosh_thaw_wifi=phosh_thaw_wifi,
                         phosh_wifi_resume=phosh_wifi_resume, phosh_wifi_cycles=phosh_wifi_cycles,
                         phosh_wifi_endurance=phosh_wifi_endurance, phosh_wifi_unplugged=phosh_wifi_unplugged,
                         phosh_wifi_meter=phosh_wifi_meter, phosh_wifi_meter_long=phosh_wifi_meter_long,
                         phosh_wifi_tick=phosh_wifi_nohz is not None, phosh_wifi_domains=phosh_wifi_domains,
                         phosh_wifi_gpu_meter=phosh_wifi_gpu_meter, phosh_wifi_main_meter=phosh_wifi_main_meter,
                         phosh_wifi_rates=phosh_wifi_rates, phosh_wifi_wfi=phosh_wifi_wfi,
                         keymint_test=keymint_test, reconnect=reconnect or auto_reconnect,
                         ufs_ready=ufs_ready, ufs_geometry=ufs_geometry,
                         storage_probe=storage_probe, storage_first=storage_first, storage_counter=storage_counter, storage_third=storage_third, storage_last=storage_last, storage_pair=storage_pair, storage_walk=storage_walk, storage_open=storage_open, storage_missing=storage_missing, storage_fallback=storage_fallback, storage_ready=storage_ready, storage_generate=storage_generate, storage_follow=storage_follow, development_root=development_root, side_keys=side_keys, gauge=gauge, wlan_phy_test=wlan_phy_test, wlan_retain_test=wlan_retain_test, wlan_release_test=wlan_release_test, wlan_host=wlan_host,
                         wlan_transport=wlan_transport, wlan_msi_preflight=wlan_msi_preflight,
                         wlan_client=wlan_client, wlan_attach=wlan_attach, wlan_awake=wlan_awake,
                         wlan_freezer=wlan_freezer, wlan_slab=wlan_slab)
    # The kernel appends rdinit=/init. ABL supplies the vendor DT and Android
    # ramdisks. INITRAMFS_FORCE keeps those archives out of the NixOS root.
    cmdline = HEADER["--cmdline"].replace("rdinit=/init ", "")
    trial = "slot-maintenance-1" if maintenance else "handheld-2"
    if reconnect or auto_reconnect:
        trial = "usb-reconnect-2" if auto_reconnect else "usb-reconnect-1"
    if ufs_ready or ufs_geometry:
        # Preserve the exact stage 1 USB task. The UART checker requires both markers.
        trial = "usb-reconnect-2"
        cmdline += " shiba.ufs_ready=1" if ufs_ready else " shiba.ufs_geometry=1"
    if keymint or keymint_test:
        trial = "keymint-test-1" if keymint_test else "keymint-info-1"
        cmdline += " kvm-arm.mode=protected"
    if storage_probe or reader:
        trial = "usb-reconnect-2"
        marker = ("storage_follow" if storage_follow else "storage_generate" if storage_generate else "storage_ready" if storage_ready else "storage_fallback" if storage_fallback else "storage_missing" if storage_missing else "storage_open" if storage_open else "storage_walk" if storage_walk else "storage_pair" if storage_pair else "storage_last" if storage_last else "storage_third" if storage_third else "storage_counter" if storage_counter
                  else "storage_first" if storage_first else "storage_probe")
        cmdline += f" kvm-arm.mode=protected shiba.{marker}={7 if development_root else 6 if keymint_stage else 5 if storage_follow else 1}"
    if development_root:
        cmdline += " reboot=warm"
    if wlan_pci_test or wlan_host:
        if b"CONFIG_PCIEASPM=y" not in (kernel / "config").read_bytes().splitlines():
            raise ValueError("PCI discovery requires CONFIG_PCIEASPM=y")
        cmdline += " pcie_aspm=off"
    if defer_wifi:
        cmdline += " systemd.mask=shiba-wifi-boot.service"
    if phosh_freezer:
        cmdline += " shiba.phosh_freezer=1"
    if phosh_scsi:
        cmdline += " shiba.phosh_scsi=1"
    if phosh_prepare:
        cmdline += " shiba.phosh_prepare=1"
    if phosh_devpm:
        cmdline += " shiba.phosh_devpm=1 pm_async=off"
    if phosh_late:
        cmdline += " shiba.phosh_late=1"
    if phosh_noirq:
        cmdline += " shiba.phosh_noirq=1"
    if phosh_callbacks:
        cmdline += " shiba.phosh_callbacks=1"
    if phosh_irq_timer:
        cmdline += " shiba.phosh_irq_timer=1"
    if phosh_idle_loop:
        cmdline += " shiba.phosh_idle_loop=1"
    if phosh_power_wake:
        cmdline += " shiba.phosh_power_wake=1"
    if phosh_idle_cycles:
        cmdline += " shiba.phosh_idle_cycles=1"
    if phosh_thaw_pcie:
        cmdline += " shiba.phosh_thaw_pcie=1"
    if phosh_thaw_wifi:
        cmdline += " shiba.phosh_thaw_wifi=1"
    if phosh_wifi_resume:
        cmdline += " shiba.phosh_wifi_resume=1"
    if phosh_wifi_cycles:
        cmdline += " shiba.phosh_wifi_cycles=1"
    if phosh_wifi_endurance or phosh_wifi_unplugged:
        # The bootloader supplies its own option. Use the compiled floor.
        cmdline = cmdline.replace(" log_buf_len=1M ", " ")
        cmdline += " shiba.phosh_wifi_endurance=1" if phosh_wifi_endurance else " shiba.phosh_wifi_unplugged=1"
    if phosh_wifi_nohz is not None:
        cmdline += " nohz=" + phosh_wifi_nohz
    header = {"--header_version": "4", "--os_version": "17.0.0", "--os_patch_level": "2026-12",
              "--cmdline": cmdline.replace("shiba_trial=handheld-1", "shiba_trial=" + trial)}
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        payload = Path(directory) / "Image.lz4"
        empty = Path(directory) / "empty"
        empty.touch()
        with payload.open("xb") as stream:
            write_legacy_kernel(stream, raw)
        if subprocess.check_output(["lz4", "-dc", payload]) != raw:
            raise ValueError("Kernel compression did not round trip")
        report = publish(header, {"--kernel": payload, "--ramdisk": empty}, output)
        return {**report, "uncompressed_kernel": digest(kernel / "Image"),
                "embedded_initrd": digest(ramdisk), "header_version": 4}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("kernel", "ramdisk", "layout", "public-key", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--dtb", type=Path, help="v2 display DTB")
    choice.add_argument("--v4-audit", type=Path, help="v4 signed factory audit JSON")
    profile = parser.add_mutually_exclusive_group()
    wifi = parser.add_mutually_exclusive_group()
    wifi.add_argument("--defer-wifi", action="store_true",
                      help="Skip the installed kernel-bound Wi-Fi service for a USB Wi-Fi trial")
    wifi.add_argument("--boot-wifi", action="store_true",
                      help="Allow automatic station startup for the --wlan-keys provisioning and storage image")
    profile.add_argument("--wlan-client", action="store_true",
                         help="USB-only Wi-Fi station with private firmware supplied after unlock")
    profile.add_argument("--wlan-keys", action="store_true",
                         help="Stable Wi-Fi client with Power and volume buttons (select --defer-wifi or --boot-wifi)")
    profile.add_argument("--phosh-freezer", action="store_true",
                         help="USB-only task freeze and UFS checks on the installed Phosh system (requires --defer-wifi)")
    profile.add_argument("--phosh-scsi", action="store_true",
                         help="USB-only Phosh freezer with powered SCSI bus checks (requires --defer-wifi)")
    profile.add_argument("--phosh-prepare", action="store_true",
                         help="USB-only device preparation and completion with Phosh SCSI checks (requires --defer-wifi)")
    profile.add_argument("--phosh-devpm", action="store_true",
                         help="USB-only synchronous device suspend and resume with Phosh (requires --defer-wifi)")
    profile.add_argument("--phosh-late", action="store_true",
                         help="USB-only late device suspend and early resume with Phosh (requires --defer-wifi)")
    profile.add_argument("--phosh-noirq", action="store_true",
                         help="USB-only noirq device suspend and resume with Phosh (requires --defer-wifi)")
    profile.add_argument("--phosh-callbacks", action="store_true",
                         help="USB-only Phosh noirq callbacks with immediate resume (requires --defer-wifi)")
    profile.add_argument("--phosh-irq-timer", action="store_true",
                         help="USB-only timer check with device IRQs masked (requires --defer-wifi)")
    profile.add_argument("--phosh-idle-loop", action="store_true",
                         help="USB-only Phosh idle loop with a timer wake (requires --defer-wifi)")
    profile.add_argument("--phosh-callbacks-idle", action="store_true",
                         help="USB-only Phosh noirq callbacks with one timer idle loop (requires --defer-wifi)")
    profile.add_argument("--phosh-power-wake", action="store_true",
                         help="USB-only Phosh Power wake with a timer fallback (requires --defer-wifi)")
    profile.add_argument("--phosh-idle-cycles", action="store_true",
                         help="USB-only repeated Phosh idle cycles on the same boot (requires --defer-wifi)")
    profile.add_argument("--phosh-thaw-pcie", action="store_true",
                         help="USB-only Wi-Fi PCIe host test after Phosh thaw (requires --defer-wifi)")
    profile.add_argument("--phosh-thaw-wifi", action="store_true",
                         help="USB-only Wi-Fi client test after Phosh thaw (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-resume", action="store_true",
                         help="USB-only Wi-Fi restart after Phosh thaw (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-cycles", action="store_true",
                         help="USB-only Wi-Fi restart after each Phosh thaw (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-callbacks", action="store_true",
                         help="Three wired Wi-Fi restarts with Phosh noirq callbacks (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-callbacks-unplugged", action="store_true",
                         help="Three wakes with Wi-Fi and noirq callbacks after USB detach (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-meter", action="store_true",
                         help="Sample battery current around three unplugged Wi-Fi wakes (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-meter-long", action="store_true",
                         help="Extend the unplugged meter test and check the watchdog before thaw (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-tickless", action="store_const", dest="phosh_wifi_nohz", const="on",
                         help="Use tickless idle in the long meter test (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-periodic", action="store_const", dest="phosh_wifi_nohz", const="off",
                         help="Use periodic ticks in the long meter test (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-domains", action="store_true",
                         help="Sample PMU power domains in the tickless meter test (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-gpu-meter", action="store_true",
                         help="Measure GPU power alongside the PMU domain samples (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-main-meter", action="store_true",
                         help="Measure main PMIC power alongside the PMU domain samples (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-rates", action="store_true",
                         help="Sample clock rates alongside the PMU domain samples (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-wfi", action="store_true",
                         help="Sample CPU WFI alongside the PMU domain samples (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-unplugged", action="store_true",
                         help="USB boot for three Phosh Wi-Fi wakes after cable removal (requires --defer-wifi)")
    profile.add_argument("--phosh-wifi-endurance", action="store_true",
                         help="USB-only 30-cycle Phosh Wi-Fi restart trial (requires --defer-wifi)")
    profile.add_argument("--wlan-awake", action="store_true",
                         help="exercise Wi-Fi hardware restarts on the awake installed root")
    profile.add_argument("--wlan-slab", action="store_true",
                         help="check the 2 KiB allocation cache during the USB freezer test")
    profile.add_argument("--wlan-freezer", action="store_true",
                         help="exercise task freeze and thaw between Wi-Fi hardware lifetimes")
    profile.add_argument("--wlan-attach", action="store_true",
                         help="USB-only DHD attachment without firmware or endpoint DMA")
    profile.add_argument("--wlan-msi-preflight", action="store_true",
                         help="USB-only single masked WLAN MSI vector lifecycle test")
    profile.add_argument("--wlan-transport", action="store_true",
                         help="USB-only WLAN MSI receiver and DMA API test without bus mastering")
    profile.add_argument("--wlan-host", action="store_true",
                         help="USB-only retained WLAN PCIe host without endpoint driver or MSI")
    profile.add_argument("--wlan-pci-test", action="store_true",
                         help="USB-only WLAN release kernel with global PCIe ASPM disabled")
    profile.add_argument("--wlan-release-test", action="store_true",
                         help="USB-only single Wi-Fi test, including optional link training "
                              "or fixed read-only PCI endpoint checks")
    profile.add_argument("--wlan-retain-test", action="store_true",
                         help="USB-only PHY test with a one-shot channel 1 PMU bit 10 request")
    profile.add_argument("--wlan-phy-test", action="store_true",
                         help="USB-only development root with one-shot PHY isolation and PLL tests")
    profile.add_argument("--gauge", action="store_true",
                         help="USB-only development root with a manual read-only fuel gauge")
    profile.add_argument("--side-keys", action="store_true",
                         help="USB-only development root with Power and volume buttons")
    profile.add_argument("--development-root", action="store_true",
                         help="USB-only developer KeyMint unlock with interactive passphrase fallback")
    profile.add_argument("--keymint-stage", action="store_true",
                         help="USB-only v4 disposable RAM volume via Mobile's LUKS provider")
    profile.add_argument("--storage-follow", action="store_true",
                         help="USB-only v4 disposable KeyMint RAM volume with bounded storage reads")
    profile.add_argument("--storage-generate", action="store_true",
                         help="USB-only v4 one disposable generation during the ready window")
    profile.add_argument("--storage-ready", action="store_true",
                         help="USB-only v4 one ready acknowledgement and bounded connection")
    profile.add_argument("--storage-fallback", action="store_true",
                         help="USB-only v4 bounded reads and two ordered missing-file responses")
    profile.add_argument("--storage-missing", action="store_true",
                         help="USB-only v4 bounded reads and one missing backing-file response")
    profile.add_argument("--storage-open", action="store_true",
                         help="USB-only v4 bounded reads and backing-file category observation")
    profile.add_argument("--storage-walk", action="store_true",
                         help="USB-only v4 four startup replies and at most eight two-block reads")
    profile.add_argument("--storage-pair", action="store_true",
                         help="USB-only v4 five fixed Trusty replies, ending with a two-block read")
    profile.add_argument("--storage-last", action="store_true",
                         help="USB-only v4 four fixed Trusty replies, ending with the final block")
    profile.add_argument("--storage-third", action="store_true",
                         help="USB-only v4 single read, counter query and another single read")
    profile.add_argument("--storage-counter", action="store_true",
                         help="USB-only v4 Trusty single read followed by a counter query")
    profile.add_argument("--storage-first", action="store_true",
                         help="USB-only v4 single Trusty storage reply experiment")
    profile.add_argument("--storage-probe", action="store_true",
                         help="USB-only v4 first Trusty storage request diagnostic")
    profile.add_argument("--ufs-geometry", action="store_true",
                         help="USB-only v4 cached UFS geometry check with automatic reconnect")
    profile.add_argument("--ufs-ready", action="store_true",
                         help="USB-only v4 no-data UFS readiness test with automatic reconnect")
    profile.add_argument("--auto-reconnect", action="store_true",
                         help="handheld v4 profile with fixed-sink USB activation in stage 1")
    profile.add_argument("--reconnect", action="store_true",
                         help="USB-only v4 profile for the Shiba fixed-sink port")
    profile.add_argument("--maintenance", action="store_true",
                         help="USB-only v4 profile with the manual B confirmation interface")
    profile.add_argument("--keymint", action="store_true",
                         help="USB-only v4 profile for KeyMint hardware information")
    profile.add_argument("--keymint-test", action="store_true",
                         help="USB-only v4 profile for disposable KeyMint data")
    args = parser.parse_args()
    if args.boot_wifi and not args.wlan_keys:
        parser.error("--boot-wifi requires --wlan-keys")
    if args.phosh_wifi_rates or args.phosh_wifi_wfi:
        if not args.defer_wifi:
            mode = "rates" if args.phosh_wifi_rates else "wfi"
            parser.error(f"--phosh-wifi-{mode} requires --defer-wifi")
        args.phosh_wifi_domains = True
    if args.phosh_wifi_gpu_meter or args.phosh_wifi_main_meter:
        if not args.defer_wifi:
            meter = "gpu" if args.phosh_wifi_gpu_meter else "main"
            parser.error(f"--phosh-wifi-{meter}-meter requires --defer-wifi")
        args.phosh_wifi_domains = True
    if args.phosh_wifi_domains:
        if not args.defer_wifi:
            parser.error("--phosh-wifi-domains requires --defer-wifi")
        args.phosh_wifi_nohz = "on"
    if args.phosh_wifi_nohz is not None:
        if not args.defer_wifi:
            mode = "tickless" if args.phosh_wifi_nohz == "on" else "periodic"
            parser.error(f"--phosh-wifi-{mode} requires --defer-wifi")
        args.phosh_wifi_meter_long = True
    if args.phosh_wifi_meter_long:
        if not args.defer_wifi:
            parser.error("--phosh-wifi-meter-long requires --defer-wifi")
        args.phosh_wifi_meter = True
    if args.phosh_wifi_meter:
        if not args.defer_wifi:
            parser.error("--phosh-wifi-meter requires --defer-wifi")
        args.phosh_wifi_callbacks_unplugged = True
    if args.phosh_wifi_callbacks_unplugged:
        if not args.defer_wifi:
            parser.error("--phosh-wifi-callbacks-unplugged requires --defer-wifi")
        args.phosh_wifi_unplugged = args.phosh_wifi_callbacks = True
    if args.phosh_wifi_unplugged:
        if not args.defer_wifi:
            parser.error("--phosh-wifi-unplugged requires --defer-wifi")
        args.phosh_wifi_cycles = True
    if args.phosh_wifi_endurance:
        if not args.defer_wifi:
            parser.error("--phosh-wifi-endurance requires --defer-wifi")
        args.phosh_wifi_cycles = True
    if args.phosh_wifi_callbacks:
        if not args.defer_wifi:
            parser.error("--phosh-wifi-callbacks requires --defer-wifi")
        args.phosh_callbacks = True
        args.phosh_wifi_cycles = True
    if args.phosh_wifi_cycles:
        if not args.defer_wifi:
            parser.error("--phosh-wifi-cycles requires --defer-wifi")
        args.phosh_wifi_resume = True
    if args.phosh_wifi_resume:
        if not args.defer_wifi:
            parser.error("--phosh-wifi-resume requires --defer-wifi")
        args.phosh_idle_cycles = True
    if args.phosh_thaw_wifi:
        if not args.defer_wifi:
            parser.error("--phosh-thaw-wifi requires --defer-wifi")
        args.phosh_thaw_pcie = True
    if args.phosh_thaw_pcie:
        if not args.defer_wifi:
            parser.error("--phosh-thaw-pcie requires --defer-wifi")
        args.phosh_idle_cycles = True
    if args.phosh_idle_cycles:
        if not args.defer_wifi:
            parser.error("--phosh-idle-cycles requires --defer-wifi")
        args.phosh_power_wake = True
    if args.phosh_power_wake:
        if not args.defer_wifi:
            parser.error("--phosh-power-wake requires --defer-wifi")
        args.phosh_idle_loop = True
    if args.phosh_callbacks_idle:
        if not args.defer_wifi:
            parser.error("--phosh-callbacks-idle requires --defer-wifi")
        args.phosh_callbacks = True
        args.phosh_idle_loop = True
    if args.phosh_idle_loop:
        if not args.defer_wifi:
            parser.error("--phosh-idle-loop requires --defer-wifi")
        args.phosh_irq_timer = True
    if args.phosh_irq_timer:
        if not args.defer_wifi:
            parser.error("--phosh-irq-timer requires --defer-wifi")
        args.phosh_noirq = True
    if args.phosh_callbacks:
        if not args.defer_wifi:
            parser.error("--phosh-callbacks requires --defer-wifi")
        args.phosh_noirq = True
    if args.phosh_noirq:
        if not args.defer_wifi:
            parser.error("--phosh-noirq requires --defer-wifi")
        args.phosh_late = True
    if args.phosh_late:
        if not args.defer_wifi:
            parser.error("--phosh-late requires --defer-wifi")
        args.phosh_devpm = True
    if args.phosh_devpm:
        if not args.defer_wifi:
            parser.error("--phosh-devpm requires --defer-wifi")
        args.phosh_prepare = True
    if args.phosh_prepare:
        if not args.defer_wifi:
            parser.error("--phosh-prepare requires --defer-wifi")
        args.phosh_scsi = True
    if args.phosh_scsi:
        if not args.defer_wifi:
            parser.error("--phosh-scsi requires --defer-wifi")
        args.phosh_freezer = True
    if args.phosh_freezer and not args.defer_wifi:
        parser.error("--phosh-freezer requires --defer-wifi")
    if args.wlan_keys or args.phosh_freezer:
        if not (args.defer_wifi or args.boot_wifi):
            parser.error("--wlan-keys requires --defer-wifi or --boot-wifi")
        args.wlan_client = True
        args.side_keys = True
    if args.side_keys or args.gauge:
        args.development_root = True
    if args.defer_wifi and not args.wlan_client:
        parser.error("--defer-wifi requires --wlan-client, --wlan-keys, --phosh-freezer, "
                     "--phosh-scsi, --phosh-prepare, --phosh-devpm, --phosh-late, --phosh-noirq, "
                     "--phosh-callbacks, --phosh-irq-timer, --phosh-idle-loop, --phosh-callbacks-idle, "
                     "--phosh-power-wake, --phosh-idle-cycles, --phosh-thaw-pcie, --phosh-thaw-wifi, "
                     "--phosh-wifi-resume, --phosh-wifi-cycles, --phosh-wifi-callbacks, "
                     "--phosh-wifi-callbacks-unplugged, --phosh-wifi-meter, --phosh-wifi-meter-long, "
                     "--phosh-wifi-tickless, --phosh-wifi-periodic, --phosh-wifi-domains, --phosh-wifi-gpu-meter, "
                     "--phosh-wifi-main-meter, --phosh-wifi-rates, --phosh-wifi-wfi, --phosh-wifi-endurance "
                     "or --phosh-wifi-unplugged")
    if args.wlan_msi_preflight:
        args.wlan_transport = True
    if args.wlan_slab:
        args.wlan_freezer = True
    if args.wlan_freezer:
        args.wlan_awake = True
    if args.wlan_attach or args.wlan_awake:
        args.wlan_client = True
    if args.wlan_transport or args.wlan_client:
        args.wlan_host = True
    if args.wlan_pci_test or args.wlan_host:
        args.wlan_release_test = True
    if (args.maintenance or args.keymint or args.keymint_test or args.reconnect or
            args.auto_reconnect or args.ufs_ready or args.ufs_geometry or
            args.storage_probe or args.storage_first or args.storage_counter or args.storage_third or args.storage_last or args.storage_pair or args.storage_walk or args.storage_open or args.storage_missing or args.storage_fallback or args.storage_ready or args.storage_generate or args.storage_follow or args.keymint_stage or args.development_root or args.wlan_phy_test or args.wlan_retain_test or args.wlan_release_test) and not args.v4_audit:
        parser.error("USB diagnostics require --v4-audit")
    make = build_v4 if args.v4_audit else build
    options = dict(defer_wifi=args.defer_wifi, boot_wifi=args.boot_wifi, maintenance=args.maintenance, keymint=args.keymint,
                   phosh_freezer=args.phosh_freezer, phosh_scsi=args.phosh_scsi, phosh_prepare=args.phosh_prepare,
                   phosh_devpm=args.phosh_devpm, phosh_late=args.phosh_late, phosh_noirq=args.phosh_noirq,
                   phosh_callbacks=args.phosh_callbacks,
                   phosh_irq_timer=args.phosh_irq_timer, phosh_idle_loop=args.phosh_idle_loop,
                   phosh_power_wake=args.phosh_power_wake, phosh_idle_cycles=args.phosh_idle_cycles,
                   phosh_thaw_pcie=args.phosh_thaw_pcie, phosh_thaw_wifi=args.phosh_thaw_wifi,
                   phosh_wifi_resume=args.phosh_wifi_resume, phosh_wifi_cycles=args.phosh_wifi_cycles,
                   phosh_wifi_endurance=args.phosh_wifi_endurance, phosh_wifi_unplugged=args.phosh_wifi_unplugged,
                   phosh_wifi_meter=args.phosh_wifi_meter, phosh_wifi_meter_long=args.phosh_wifi_meter_long,
                   phosh_wifi_nohz=args.phosh_wifi_nohz, phosh_wifi_domains=args.phosh_wifi_domains,
                   phosh_wifi_gpu_meter=args.phosh_wifi_gpu_meter, phosh_wifi_main_meter=args.phosh_wifi_main_meter,
                   phosh_wifi_rates=args.phosh_wifi_rates, phosh_wifi_wfi=args.phosh_wifi_wfi,
                   keymint_test=args.keymint_test, reconnect=args.reconnect,
                   auto_reconnect=args.auto_reconnect, ufs_ready=args.ufs_ready,
                   ufs_geometry=args.ufs_geometry, storage_probe=args.storage_probe,
                   storage_first=args.storage_first, storage_counter=args.storage_counter,
                   storage_third=args.storage_third, storage_last=args.storage_last, storage_pair=args.storage_pair, storage_walk=args.storage_walk, storage_open=args.storage_open, storage_missing=args.storage_missing, storage_fallback=args.storage_fallback, storage_ready=args.storage_ready, storage_generate=args.storage_generate, storage_follow=args.storage_follow,
                   keymint_stage=args.keymint_stage, development_root=args.development_root or args.wlan_phy_test or args.wlan_retain_test or args.wlan_release_test,
                   wlan_phy_test=args.wlan_phy_test or args.wlan_retain_test or args.wlan_release_test,
                   wlan_retain_test=args.wlan_retain_test or args.wlan_release_test,
                   wlan_release_test=args.wlan_release_test, wlan_host=args.wlan_host,
                   wlan_transport=args.wlan_transport, wlan_msi_preflight=args.wlan_msi_preflight,
                   wlan_client=args.wlan_client, wlan_attach=args.wlan_attach, wlan_awake=args.wlan_awake,
                   wlan_freezer=args.wlan_freezer, wlan_slab=args.wlan_slab,
                   side_keys=args.side_keys, gauge=args.gauge, wlan_pci_test=args.wlan_pci_test) if args.v4_audit else {}
    print(json.dumps(make(args.kernel, args.ramdisk, args.v4_audit or args.dtb,
                          args.layout.read_text().strip(), args.public_key.read_bytes().strip(),
                          args.output, **options), indent=2))
