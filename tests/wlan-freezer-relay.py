#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the USB freezer relay against a synthetic kernel and station service."""

import hashlib
import os
from pathlib import Path
import re
import runpy
import subprocess
import unittest
from unittest.mock import Mock, patch


fixture = runpy.run_path(str(Path(__file__).with_name("wlan-activation.py")))
wifi = fixture["wifi"]
client = fixture["client"]
notes = fixture["notes"]
profile = wifi["station"]("test-only", "synthetic-profile", False)
online = b'{"ok":true,"active":true,"associated":true,"ipv4":true}'
START = b"shiba wlan: activation complete\n"
PATH_MARKER = b"shiba_skb_path\0"
STREAM = b"AF_UNIX rounds=4096 sendmsg=8192 bytes=12288000\n"
COUNTS = (b"before direct=200 empty=3 fallback=1\n"
          b"all direct=8496 empty=17 fallback=4\n"
          b"task direct=8181 empty=10 fallback=1\n")
PKTID_MARKER = b"shiba wlan: pktid map=%s posted=%u returned=%u reclaimed=%u errors=%u\n"
BATCH_MARKER = b"shiba wlan: rx batch mapped=%u empty=%u tail=%u\n"
DRAIN_MARKER = (b"shiba wlan: packet drain refs=%d packets=%d pool=%u pending=%u "
                b"maps=%lld unmaps=%lld tx_bytes=%lld bidir_bytes=%lld errors=%d\n")
RETAINED_MARKER = b"shiba-ufs: retained device_suspend=1 host_suspend=1 host_resume=1 device_resume=1\n"
WLUN_MARKER = b"shiba-ufs: wlun drained=1 quiesced=1 pm_only=1 resumed=1 released=1\n"
OLD_QUEUE_MARKER = b"shiba-ufs: queues drained=4 released=4\n"
QUEUE_MARKER = b"shiba-ufs: queues drained=4 quiesced=4 pm_only=4 resumed=4 released=4\n"
FROZEN_MARKER = b"shiba-ufs: frozen scsi=%llu mgmt=%llu tm=%llu uic=%llu"
PRE_THAW = b"shiba-cl0: pre-thaw left=%u"
TICK_MARKER = b"shiba-dpm: tickless=%u arch_timer_irqs="
TICK_CONFIG = (b"CONFIG_SHIBA_PHOSH_TICK_TEST=y\nCONFIG_NO_HZ_IDLE=y\nCONFIG_NO_HZ_COMMON=y\n"
               b"CONFIG_TICK_ONESHOT=y\nCONFIG_HZ=250\n")
DOMAIN_MARKER = b"shiba-dpm: domains=%02x,%02x,%02x,%02x,%02x\n"
DOMAIN_CONFIG = b"CONFIG_SHIBA_PHOSH_DOMAIN_TEST=y\n"
GPU_METER_MARKER = b"shiba-dpm: gpu_meter=%llu,%u,%llu,%llu,%llu\n"
GPU_METER_CONFIG = b"CONFIG_SHIBA_PHOSH_GPU_METER_TEST=y\n"
MAIN_METER_MARKER = b"shiba-dpm: main_meter=%llu,%u,%llu,%llu,%llu,%llu\n"
MAIN_METER_CONFIG = b"CONFIG_SHIBA_PHOSH_MAIN_METER_TEST=y\n"
RATES_MARKER = b"shiba_rate_samples\0"
RATES_CONFIG = b"CONFIG_SHIBA_PHOSH_RATE_TEST=y\n"
WFI_MARKER = b"shiba_wfi_samples\0"
WFI_CONFIG = b"CONFIG_SHIBA_PHOSH_WFI_TEST=y\n"
RETAINED = b"[  104.706330] " + RETAINED_MARKER
WLUN = b"[  104.706342] " + WLUN_MARKER
QUEUES = b"[  104.706352] " + QUEUE_MARKER
QUIET = b"[  104.706437] shiba-ufs: frozen scsi=0 mgmt=0 tm=0 uic=0\n"
LOG_SIZE = b"[    0.000000] printk: log buffer data + meta data: 4194304 + 8388608 = 12582912 bytes\n"
TOTALS = b"[  104.706400] shiba-ufs: totals scsi=4097 mgmt=20 tm=0 uic=82\n"
COUNTERS = TOTALS + QUIET
QUEUE_REPORT = QUEUES + COUNTERS
WLUN_REPORT = WLUN + QUEUE_REPORT
REPORT = RETAINED + WLUN_REPORT
THAW = b"task freezer cycle=1 thawed host idle\n"
BAD_COUNTERS = (
    b"", TOTALS, QUIET, QUIET + TOTALS, TOTALS + COUNTERS, COUNTERS + TOTALS, COUNTERS + QUIET,
    TOTALS.replace(b"4097", b"0") + QUIET, TOTALS.replace(b"82", b"x") + QUIET,
    TOTALS + QUIET.replace(b"tm=0", b"tm=0x0"),
    TOTALS + QUIET.replace(b"mgmt=0 ", b""), TOTALS + QUIET.rstrip() + b" unexpected\n",
    *(TOTALS + QUIET.replace(field + b"=0", field + b"=1") for field in (b"scsi", b"mgmt", b"tm", b"uic")),
    COUNTERS + QUIET.replace(b"scsi=0", b"scsi=2"),
    TOTALS + QUIET.replace(b"tm=0", b"tm=1").rstrip() + b" " + QUIET,
)
BAD_QUEUE_REPORTS = (
    b"", COUNTERS, QUEUES + QUEUE_REPORT, TOTALS + QUEUES + QUIET, COUNTERS + QUEUES,
    OLD_QUEUE_MARKER + COUNTERS,
    QUEUES.replace(b"quiesced=4 pm_only=4", b"pm_only=4 quiesced=4") + COUNTERS,
    QUEUES.replace(b" pm_only=4", b"") + COUNTERS,
    *(QUEUES.replace(field + b"=4", field + b"=" + count) + COUNTERS
      for field in (b"drained", b"quiesced", b"pm_only", b"resumed", b"released")
      for count in (b"3", b"5")),
    QUEUES.rstrip() + b" unexpected\n" + COUNTERS,
    *(QUEUES + counters for counters in BAD_COUNTERS),
)
BAD_WLUN_REPORTS = (
    QUEUE_REPORT, WLUN + WLUN_REPORT, QUEUES + WLUN + COUNTERS, WLUN_REPORT + WLUN,
    WLUN.replace(b"quiesced=1 pm_only=1", b"pm_only=1 quiesced=1") + QUEUE_REPORT,
    WLUN.replace(b" pm_only=1", b"") + QUEUE_REPORT,
    WLUN.rstrip() + b" unexpected\n" + QUEUE_REPORT,
    *(WLUN.replace(field + b"=1", field + b"=" + count) + QUEUE_REPORT
      for field in (b"drained", b"quiesced", b"pm_only", b"resumed", b"released")
      for count in (b"0", b"2")),
    *(WLUN + report for report in BAD_QUEUE_REPORTS),
)
BAD_EVENTS = (
    b"", WLUN_REPORT, RETAINED + REPORT, WLUN + RETAINED + QUEUE_REPORT, REPORT + RETAINED,
    RETAINED.replace(b"host_suspend=1 host_resume=1", b"host_resume=1 host_suspend=1") + WLUN_REPORT,
    RETAINED.rstrip() + b" unexpected\n" + WLUN_REPORT,
    *(RETAINED.replace(field + b"=1", field + b"=" + count) + WLUN_REPORT
      for field in (b"device_suspend", b"host_suspend", b"host_resume", b"device_resume")
      for count in (b"0", b"2")),
    *(RETAINED + report for report in BAD_WLUN_REPORTS),
)
offline = online.replace(b'"ipv4":true', b'"ipv4":false')
interpreter = "/nix/store/" + "c" * 32 + "-python3-minimal-3.14.8/bin/python3"


def observer_image(*, pktid=PKTID_MARKER, batch=BATCH_MARKER, drain=DRAIN_MARKER,
                   retained=RETAINED_MARKER, wlun=WLUN_MARKER, queues=QUEUE_MARKER, frozen=FROZEN_MARKER):
    return notes + b"\0".join((pktid, batch, drain, retained, wlun, queues, frozen))


# Leave dd, digest checks and cleanup intact. The simulated system manager
# records exactly what would arrive in the service directory and stdin.
MODEL = r"""
stat() {
    if [[ $1 == -fc ]]; then echo tmpfs
    elif [[ $2 == %u:%a ]]; then echo "0:$(command stat -c %a "$3")"
    else command stat "$@"
    fi
}
dmesg() { cat "$root/log"; }
systemctl() {
    if [[ $1 == is-active ]]; then test ! -e "$root/dead"
    elif [[ $1 == show ]]; then cat "$root/state"
    else return 1
    fi
}
systemd-run() {
    if [[ $1 == --unit=shiba-standby ]]; then
        test "${!#}" = "$action"
        test -p "$dir/input"
        test ! -L "$dir/input"
        test "$(stat -c %a "$dir/input")" = 600
        (
            cat < "$dir/input" > "$root/input"
            if [[ ! -e $root/dead ]]; then cp "$root/mode" "$dir/ready"; fi
        ) >/dev/null 2>&1 &
        return
    fi
    test "${!#}" = "$round"
    cp "$dir"/{worker,stop,start} "$root"
    if [[ $action == phosh-* ]]; then
        cp "$dir/freezer" "$root/"
    fi
    if [[ $action == phosh-*rejoin ]]; then
        test "${@: -2:1}" = "$action"
        cat "$root/timing" > "$dir/timing"
    fi
    cat >"$root/input"
    cat "$root/event" >>"$root/log"
    if [[ $action != phosh-* ]]; then
        echo "task freezer cycle=$round thawed host idle" >>"$root/log"
    fi
    echo 'shiba wlan: activation complete' >>"$root/log"
    if test -e "$root/lose-disk"; then
        rm "$root/sys/class/block/sdd/device/state"
    fi
    cp "$root/final" "$root/status"
}
"""


class FreezerRelay(unittest.TestCase):
    def setUp(self):
        self.base = base = fixture["Activation"]()
        self.addCleanup(base.doCleanups)
        base.setUp()
        self.root = base.root
        self.args = base.args
        self.args.round = 1
        self.config = self.root / "config"
        self.enabled = (self.config.read_bytes() + b"CONFIG_SHIBA_WLAN_AWAKE_TEST=y\n"
                        b"CONFIG_SHIBA_WLAN_FREEZER_TEST=y\nCONFIG_FREEZER=y\n")
        self.config.write_bytes(self.enabled)
        base.write("Image", observer_image())
        self.programs = {
            client: f"#!{interpreter} -IB\n".encode(),
            client.with_name("shiba-wifi-boot"): b"helper",
            client.parents[1] / "libexec/shiba-wifi.py": b"wifi",
            client.parents[1] / "libexec/shiba-wlan-layout.py": b"layout",
        }
        for program, content in self.programs.items():
            base.write(program.relative_to("/"), content)
        self.boot_id = "5" * 36
        base.write("proc/sys/kernel/random/boot_id", self.boot_id.encode())
        base.write("sys/kernel/notes", notes)
        base.write("sys/kernel/shiba_wifi_awake")
        base.write("sys/bus/platform/devices/13120000.pcie/freezer_test")
        for disk in ("sda", "sdb", "sdc", "sdd"):
            dev = f"sys/class/block/{disk}/device"
            base.write(f"{dev}/state", b"running\n")
            base.write(f"{dev}/power/control", b"on\n")
            base.write(f"{dev}/power/runtime_status", b"active\n")
        base.write("sys/power/state")
        base.write("sys/power/pm_freeze_timeout", b"20000\n")
        base.write("sys/class/watchdog/watchdog0/timeleft", b"35\n")
        base.write("run/shiba-station/online")
        base.write("log", START)
        base.write("event", REPORT)
        base.write("status", online)
        base.write("final", online)
        self.get = Mock(return_value=profile)
        self.installed = Mock(return_value=self.boot_id)
        self.corrupt = False

    def invoke(self, argv, payload):
        self.assertEqual(argv[:-1], ["fake-ssh"])
        command = argv[-1]
        self.assertLess(len(command.encode()), 128 * 1024)
        self.assertNotIn("synthetic-profile", command)
        self.assertNotIn("xxxx", command)
        self.assertNotIn("station.cred", command)
        if payload:
            self.get.assert_called_once_with()
            if self.action in wifi["STANDBY"]:
                self.assertIn("systemd-run --unit=shiba-standby --quiet --collect", command)
                self.assertNotIn("--pipe", command)
                self.assertNotIn("--wait", command)
                self.assertIn("--property=LimitCORE=0", command)
                self.assertIn("--property=StandardOutput=null --property=StandardError=null", command)
                limit = 7200 if self.action == "phosh-endurance" else 1800
                self.assertIn(f"--property=RuntimeMaxSec={limit}s", command)
            else:
                self.assertIn("systemd-run --unit=shiba-freezer-cycle --pipe --wait", command)
            self.assertIn("--setenv=PATH=/run/current-system/sw/bin", command)
            self.assertIn(interpreter + ' -IB "$dir/worker"', command)
            if self.corrupt:
                payload[0] ^= 1
        else:
            self.get.assert_not_called()
        command = command.replace(f"{client} status", 'cat "$root/status"')
        command = re.sub(r"(?<!\w)/(sys|run|proc|nix)(?=/|\))",
                         lambda match: str(self.root) + match[0], command)
        result = subprocess.run(["bash", "-c", MODEL + command], input=payload, timeout=10,
                                env={"root": str(self.root), "action": self.action,
                                     "round": self.action if self.action == "phosh-cycle" or
                                     self.action == "phosh-power-cycle" else str(self.args.round),
                                     "PATH": os.environ["PATH"]}, capture_output=True)
        self.assertFalse(list((self.root / "run").glob("shiba-freezer.*")))
        if result.returncode:
            raise ValueError
        return result.stdout

    def cycle(self, action="freezer-cycle", invoke=None):
        self.action = action
        boot = {"installed": self.installed, "installed_ssh": lambda _: ["fake-ssh"], "run": None}
        read = Path.read_bytes
        with patch.object(Path, "read_bytes", lambda p: self.programs[p] if p in self.programs else read(p)):
            return wifi["remote_action"](boot, self.root, {"usb_port": "1-2.1"}, self.root,
                                         client, action, self.get, invoke or self.invoke, args=self.args)

    def test_local_stream(self):
        for debug in (False, True):
            with self.subTest(debug=debug):
                self.stream_kernel(debug)
                invoke = Mock(side_effect=[notes, STREAM if debug else STREAM + COUNTS])
                result = self.cycle("skb-stream", invoke)
                expected = {"slab_checks": debug, "sendmsg": 8192, "bytes": 12288000}
                if not debug:
                    expected.update(direct=8181, empty=10, fallback=1, all_direct=8496,
                                    all_empty=17, all_fallback=4)
                self.assertEqual(result, expected)
                command, payload = invoke.call_args.args
                self.assertIn(interpreter + " -IB -", command[-1])
                self.assertIn("test -w /sys/kernel/shiba_wifi_awake", command[-1])
                self.assertNotIn("/13120000.pcie/freezer_test", command[-1])
                self.assertEqual("--control" in command[-1], not debug)
                self.assertIn(self.boot_id, command[-1])
                self.assertEqual(payload, (fixture["TOOLS"] / "shiba-wlan-slab.py").read_bytes())
                self.get.assert_not_called()

    def test_burst_header_and_kernel(self):
        self.stream_kernel(True)
        with self.assertRaises(ValueError):
            self.cycle("skb-burst", Mock(side_effect=[notes, STREAM]))
        self.stream_kernel(False)
        with self.assertRaises(ValueError):
            self.cycle("skb-burst", Mock(side_effect=[notes, STREAM + COUNTS]))
        burst = STREAM.replace(b"AF_UNIX ", b"AF_UNIX depth=32 ")
        invoke = Mock(side_effect=[notes, burst + COUNTS])
        result = self.cycle("skb-burst", invoke)
        self.assertEqual(result["depth"], 32)
        self.assertEqual(result["empty"], 10)
        self.assertTrue(invoke.call_args.args[0][-1].endswith(" --control --burst"))
        self.get.assert_not_called()

    def stream_kernel(self, debug):
        extra = b'CONFIG_CMDLINE="rdinit=/init"\n'
        if debug:
            extra = b'CONFIG_SLUB_DEBUG=y\nCONFIG_CMDLINE="rdinit=/init slab_debug=F,kmalloc-2k"\n'
        self.config.write_bytes(self.enabled + extra)
        self.base.write("Image", observer_image() + (b"slab_debug=F,kmalloc-2k" if debug else PATH_MARKER))

    def test_stream_path_marker(self):
        for debug, marker in ((False, b""), (False, PATH_MARKER * 2),
                              (True, b"slab_debug=F,kmalloc-2k" + PATH_MARKER)):
            with self.subTest(debug=debug, marker=marker):
                self.stream_kernel(debug)
                self.base.write("Image", observer_image() + marker)
                invoke = Mock(side_effect=[notes])
                with self.assertRaises(ValueError):
                    self.cycle("skb-stream", invoke)
                invoke.assert_called_once()
        self.get.assert_not_called()

    def test_refuse_bad_path_counts(self):
        self.stream_kernel(False)
        for counts in (b"", COUNTS[:-1], COUNTS + b"extra\n", COUNTS * 2,
                       COUNTS.replace(b"8496", b"8380"), COUNTS.replace(b"17", b"12"),
                       COUNTS.replace(b"8181", b"8180"), COUNTS.replace(b"8181", b"8182"),
                       COUNTS.replace(b"8496", b"08496"), COUNTS.replace(b"8496", str(2**64).encode()),
                       COUNTS.replace(b"fallback=4", b"fallback=1"), COUNTS.replace(b"task ", b"all ")):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                self.cycle("skb-stream", Mock(side_effect=[notes, STREAM + counts]))
        self.get.assert_not_called()

    def test_refuse_stream_profile_mismatch(self):
        self.stream_kernel(True)
        cfg = self.config.read_bytes()
        for bad in (self.enabled, cfg.replace(b"SLUB_DEBUG=y", b"SLUB_DEBUG_ON=y"),
                    cfg.replace(b"kmalloc-2k", b"kmalloc-4k"),
                    cfg.replace(b"CONFIG_SHIBA_WLAN_FREEZER_TEST=y", b""),
                    cfg + b"CONFIG_SLUB_DEBUG_ON=y\n", cfg + b"CONFIG_PM_SLEEP=y\n"):
            self.config.write_bytes(bad)
            with self.assertRaises(ValueError):
                self.cycle("skb-stream", Mock(side_effect=[notes]))
        self.config.write_bytes(cfg)
        self.base.write("Image", observer_image())
        with self.assertRaises(ValueError):
            self.cycle("skb-stream", Mock(side_effect=[notes]))
        self.get.assert_not_called()

    def test_refuse_partial_stream_result(self):
        self.stream_kernel(True)
        for reply in (b"", b"AF_UNIX rounds=4096 sendmsg=8191 bytes=12288000\n",
                      STREAM + b"extra", STREAM + COUNTS):
            with self.assertRaises(ValueError):
                self.cycle("skb-stream", Mock(side_effect=[notes, reply]))
        self.get.assert_not_called()

    def test_framing(self):
        self.assertTrue(self.cycle()["associated"])
        self.assertEqual(self.installed.call_args.args[1]["config_sha256"],
                         hashlib.sha256(self.enabled).hexdigest())
        self.assertEqual((self.root / "worker").read_bytes(),
                         (fixture["TOOLS"] / "shiba-station-cycle.py").read_bytes())
        for name, number in (("stop", 1), ("start", 2)):
            script = (self.root / name).read_text()
            self.assertIn(f"number={number}\n", script)
            self.assertIn('flock -n "$1"', script)
            self.assertIn('flock -n "$2"', script)
        self.assertEqual((self.root / "input").read_bytes(),
                         wifi["activation_frames"](self.args) + profile)

    def phosh_setup(self):
        self.args.round = None
        self.config.write_bytes(self.enabled.replace(b"CONFIG_SHIBA_WLAN_FREEZER_TEST=y\n", b"") +
                                b"CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST=y\nCONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=y\n"
                                b"CONFIG_SHIBA_PHOSH_FREEZER_TEST=y\nCONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=y\n"
                                b"CONFIG_PM_SLEEP=y\nCONFIG_FW_CACHE=y\nCONFIG_SHIBA_WLAN_MSI=y\n")
        self.base.write("proc/cmdline", b"shiba.phosh_wifi_resume=1 systemd.mask=shiba-wifi-boot.service\n")
        restart = b"phosh Wi-Fi restart after thaw\n"
        self.base.write("Image", observer_image() + restart)
        event = b"".join(f"phosh idle cycle={n} begin\n".encode() + QUIET +
                         b"phosh freezer thawed host idle\n" for n in range(1, 4)) + restart
        self.base.write("event", event)
        return event

    def test_phosh_cycle_payload(self):
        self.phosh_setup()
        for action in ("phosh-cycle", "phosh-power-cycle"):
            self.get.reset_mock()
            self.base.write("log", START)
            self.assertTrue(self.cycle(action)["associated"])
            self.assertEqual((self.root / "freezer").read_bytes(),
                             (fixture["TOOLS"] / "shiba-phosh-freezer.sh").read_bytes())
            self.assertEqual((self.root / "input").read_bytes(), wifi["activation_frames"](self.args) + profile)
            for name, number in (("stop", 1), ("start", 2)):
                script = (self.root / name).read_text()
                self.assertIn(f"number={number}\n", script)
                self.assertIn('flock -n "$1"', script)
                self.assertIn('flock -n "$2"', script)
                self.assertEqual("rmdir /run/shiba-phosh-thawed" in script, name == "start")

    def individual_wakes(self, number, *, callbacks=False, callback_power=False, endurance=False, unplugged=False,
                         meter=False, meter_long=False, nohz=None, domains=False, gpu_meter=False, main_meter=False,
                         rates=False, wfi=False):
        self.phosh_setup()
        config = self.config.read_bytes() + b"CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y\n"
        flags = (self.root / "proc/cmdline").read_bytes().strip() + b" shiba.phosh_wifi_cycles=1"
        if callbacks:
            config += b"CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y\n"
            flags += b" shiba.phosh_callbacks=1"
            with (self.root / "Image").open("ab") as image:
                image.write(b"shiba-callbacks: pmu=1/1 i2c=1/1 usi=2 buses=4/4\n")
                if callback_power:
                    image.write(b"freeze-1-power\0")
                if meter:
                    image.write(b"shiba-meter: phase=")
                    config += (b"CONFIG_SHIBA_PHOSH_METER_TEST=y\nCONFIG_BATTERY_MAX17042=y\n"
                               b"CONFIG_SHIBA_MAX77759_GAUGE=y\nCONFIG_SHIBA_MAX77759_AUTO=y\n")
                if meter_long:
                    image.write(PRE_THAW)
                    config += b"CONFIG_SHIBA_PHOSH_METER_LONG_TEST=y\n"
                if nohz is not None:
                    image.write(TICK_MARKER)
                    config += TICK_CONFIG
                    flags += b" nohz=" + nohz
                if domains:
                    image.write(DOMAIN_MARKER)
                    config += DOMAIN_CONFIG
                if gpu_meter:
                    image.write(GPU_METER_MARKER)
                    config += GPU_METER_CONFIG
                if main_meter:
                    image.write(MAIN_METER_MARKER)
                    config += MAIN_METER_CONFIG
                if rates:
                    image.write(RATES_MARKER)
                    config += RATES_CONFIG
                if wfi:
                    image.write(WFI_MARKER)
                    config += WFI_CONFIG
        if endurance:
            config += b"CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=y\nCONFIG_LOG_BUF_SHIFT=22\n"
            flags += b" shiba.phosh_wifi_endurance=1 log_buf_len=1024K"
        if unplugged:
            config += b"CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=y\nCONFIG_LOG_BUF_SHIFT=22\n"
            flags += b" shiba.phosh_wifi_unplugged=1"
        self.config.write_bytes(config)
        self.base.write("proc/cmdline", flags + b"\n")
        self.args.round = number
        self.base.write("timing", b"15120 430 1820\n")

        def event(n):
            return (f"radio cycle={n} irq=1 drained=1 restored=1\nphosh idle cycle={n} begin\n".encode() +
                    QUIET + b"phosh freezer thawed host idle\nphosh Wi-Fi restart after thaw\n")

        boot = LOG_SIZE if endurance or unplugged else b""
        self.base.write("log", boot + START + b"".join(event(n) + START for n in range(1, number)))
        self.base.write("event", event(number))

    def test_individual_rejoin(self):
        for action, n in (("phosh-power-rejoin", 1), *(("phosh-rejoin", n) for n in (1, 2, 3))):
            self.get.reset_mock()
            self.individual_wakes(n)
            values = self.cycle(action)
            self.assertTrue(values["ipv4"])
            self.assertEqual([values[k] for k in ("checks_ms", "radio_ms", "join_ms")], [15120, 430, 1820])
            self.assertIn(f"number={n}\n", (self.root / "stop").read_text())
            start = (self.root / "start").read_text()
            self.assertIn(f"number={n + 1}\n", start)
            self.assertIn(f"phosh idle cycle={n} begin", start)
            self.assertIn("rmdir /run/shiba-phosh-thawed", start)
            self.assertEqual((self.root / "input").read_bytes(), wifi["activation_frames"](self.args) + profile)

    def standby(self, power=False, mode=None, *, callbacks=False, callback_power=False, endurance=False, unplugged=False,
                meter=False, meter_long=False, nohz=None, domains=False, gpu_meter=False, main_meter=False,
                rates=False, wfi=False):
        cycles = 30 if endurance else 3
        options = dict(callbacks=callbacks, callback_power=callback_power, endurance=endurance, unplugged=unplugged,
                       meter=meter, meter_long=meter_long, nohz=nohz, domains=domains,
                       gpu_meter=gpu_meter, main_meter=main_meter, rates=rates, wfi=wfi)
        self.individual_wakes(1, **options)
        self.args.round = None
        self.base.write("mode", mode or (b"power\n" if power else b"timer\n"))
        self.base.write("state", b"inactive\n")
        self.folder = self.root / "run/shiba-standby"
        action = "phosh-power-standby" if power else "phosh-standby"
        if callbacks:
            action = "phosh-wifi-callbacks-power" if power else "phosh-wifi-callbacks"
        if endurance:
            action = "phosh-endurance"
        expected = {"armed": True, "power": power}
        if unplugged:
            action = "phosh-wifi-callbacks-unplugged" if callbacks else "phosh-unplugged"
            if power:
                action = "phosh-wifi-callbacks-unplugged-power"
            if meter:
                action = "phosh-wifi-meter-long" if meter_long else "phosh-wifi-meter"
            if nohz is not None:
                action = "phosh-wifi-domains" if domains else "phosh-wifi-ticks"
            if gpu_meter:
                action = "phosh-wifi-gpu-meter"
            if main_meter:
                action = "phosh-wifi-main-meter"
            expected["unplugged"] = True
            self.base.write("mode", mode or (b"unplugged-power\n" if power else b"unplugged\n"))
        self.assertEqual(self.cycle(action), expected)
        self.assertFalse((self.folder / "input").exists())
        self.assertEqual((self.root / "input").read_bytes(), wifi["activation_frames"](self.args) + profile)
        for path in self.folder.iterdir():
            self.assertTrue(path.is_file())
            self.assertNotIn(profile, path.read_bytes())
        for n in range(1, cycles + 1):
            self.assertIn(f"number={n}\n", (self.folder / f"stop{n}").read_text())
            start = (self.folder / f"start{n+1}").read_text()
            self.assertIn(f"number={n+1}\n", start)
            self.assertIn(f"phosh idle cycle={n} begin", start)
        self.assertEqual((self.folder / "keys").read_bytes(),
                         (fixture["TOOLS"] / "shiba-side-keys.pl").read_bytes())
        self.get.reset_mock()
        self.individual_wakes(cycles + 1, **options)
        self.args.round = None
        self.record = self.folder / "result"
        self.rows = b"1100 0 700 3000 9800 1500 9000 42\n" * cycles
        if meter_long:
            self.rows = b"1100 500 700 3000 9800 1500 1600 57\n" * cycles
        self.record.write_bytes(self.rows)

    def test_callbacks_complete(self):
        self.standby(callbacks=True)
        report = self.cycle("standby-result")
        self.assertFalse(report["power"])
        self.assertEqual([row["headroom_s"] for row in report["cycles"]], [42] * 3)
        self.assertNotIn("unplugged", report)
        for ready in (b"power\n", b"unplugged\n", b"timer", b"timer\n\n"):
            (self.folder / "ready").write_bytes(ready)
            with self.subTest(ready=ready), self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.get.assert_not_called()

    def test_callbacks_wrong_arm(self):
        with self.assertRaises(ValueError):
            self.standby(mode=b"power\n", callbacks=True)

    def test_callbacks_power_first(self):
        self.standby(power=True, callbacks=True, callback_power=True)
        report = self.cycle("standby-result")
        self.assertTrue(report["power"])
        self.assertEqual(len(report["cycles"]), 3)
        self.assertNotIn("unplugged", report)
        image = self.root / "Image"
        base = image.read_bytes().removesuffix(b"freeze-1-power\0")
        for marker in (b"", b"freeze-1-power", b"freeze-1-power\0" * 2):
            image.write_bytes(base + marker)
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.get.assert_not_called()

    def test_callbacks_power_capable_timer(self):
        self.standby(callbacks=True, callback_power=True)
        self.assertFalse(self.cycle("standby-result")["power"])
        self.get.assert_not_called()

    def test_callbacks_power_wrong_arm(self):
        with self.assertRaises(ValueError):
            self.standby(power=True, mode=b"timer\n", callbacks=True, callback_power=True)

    def test_callbacks_power_old_image(self):
        with self.assertRaises(ValueError):
            self.standby(power=True, callbacks=True)
        self.get.assert_not_called()
        self.assertFalse(self.folder.exists())

    def test_callbacks_boot_checks(self):
        self.individual_wakes(1, callbacks=True, callback_power=True)
        self.args.round = None
        cmdline = self.root / "proc/cmdline"
        flags = cmdline.read_bytes().strip()
        for key in (b"shiba.phosh_callbacks=1", b"shiba.phosh_wifi_cycles=1", b"shiba.phosh_wifi_resume=1"):
            for invalid in (flags.replace(key, b""), flags + b" " + key, flags.replace(key, key[:-2]),
                            flags.replace(key, key[:-1] + b"0")):
                cmdline.write_bytes(invalid + b"\n")
                for action in ("phosh-wifi-callbacks", "phosh-wifi-callbacks-power"):
                    with self.subTest(flags=invalid, action=action), self.assertRaises(ValueError):
                        self.cycle(action)
        for extra in (b"shiba.phosh_wifi_endurance=1", b"shiba.phosh_wifi_unplugged=1"):
            cmdline.write_bytes(flags + b" " + extra + b"\n")
            for action in ("phosh-wifi-callbacks", "phosh-wifi-callbacks-power"):
                with self.subTest(extra=extra, action=action), self.assertRaises(ValueError):
                    self.cycle(action)
        self.individual_wakes(1)
        self.args.round = None
        cmdline.write_bytes(flags + b"\n")
        with self.assertRaises(ValueError):
            self.cycle("phosh-standby")
        self.get.assert_not_called()

    def test_unplugged_complete(self):
        self.standby(unplugged=True)
        self.check_unplugged_result()
        (self.folder / "ready").write_bytes(b"unplugged-power\n")
        with self.assertRaises(ValueError):
            self.cycle("standby-result")

    def test_callbacks_unplugged_complete(self):
        self.standby(unplugged=True, callbacks=True)
        self.check_unplugged_result()

    def test_meter_complete(self):
        self.standby(callbacks=True, unplugged=True, meter=True)
        self.check_unplugged_result()
        with self.assertRaises(ValueError):
            self.cycle("phosh-wifi-callbacks-unplugged")
        settings = self.config.read_bytes()
        for opt in (b"SHIBA_PHOSH_METER_TEST", b"BATTERY_MAX17042", b"SHIBA_MAX77759_AUTO",
                    b"SHIBA_MAX77759_GAUGE", b"SHIBA_PHOSH_CALLBACKS_TEST"):
            self.config.write_bytes(settings.replace(b"CONFIG_" + opt + b"=y\n", b""))
            with self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.config.write_bytes(settings)
        with (self.root / "Image").open("ab") as image:
            image.write(b"freeze-1-power\0")
        with self.assertRaises(ValueError):
            self.cycle("standby-result")

    def test_long_meter_complete(self):
        self.standby(callbacks=True, unplugged=True, meter=True, meter_long=True)
        self.check_unplugged_result()
        (self.folder / "ready").write_bytes(b"unplugged\n")
        for bad in (b"1100", b"1590", b"1610", b"9000"):
            self.record.write_bytes(self.rows.replace(b"1600", bad, 1))
            with self.subTest(feed=bad), self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.record.write_bytes(self.rows)
        self.assertTrue(self.cycle("standby-result")["ipv4"])
        image = self.root / "Image"
        good = image.read_bytes()
        for altered in (good + PRE_THAW, good.replace(PRE_THAW, b""), good + b"freeze-1-power\0", good + TICK_MARKER,
                        good.replace(b"shiba-meter: phase=", b"")):
            image.write_bytes(altered)
            with self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.get.assert_not_called()

    def test_tick_boot_flags(self):
        self.standby(callbacks=True, unplugged=True, meter=True, meter_long=True, nohz=b"on")
        self.check_unplugged_result()
        (self.folder / "ready").write_bytes(b"unplugged\n")
        cmdline = self.root / "proc/cmdline"
        flags = cmdline.read_bytes()
        for bad in (b"", b"nohz", b"nohz=", b"nohz=1", b"nohz=offx", b"nohz=on nohz=on",
                    b"nohz=off nohz=on", b"nohz=on nohz=off", b"nohz=off nohz", b"-- nohz=on",
                    b'"nohz=off" nohz=on', b'nohz=off "nohz=on"', b'""nohz=on nohz=off'):
            cmdline.write_bytes(flags.replace(b"nohz=on", bad))
            with self.subTest(flags=bad), self.assertRaises(ValueError):
                self.cycle("standby-result")
        # Both settings use the identical image.
        cmdline.write_bytes(flags.replace(b"nohz=on", b"nohz=off"))
        self.assertTrue(self.cycle("standby-result")["ipv4"])
        self.record.write_bytes(self.rows.replace(b"1600", b"9000", 1))
        with self.assertRaises(ValueError):
            self.cycle("standby-result")
        self.get.assert_not_called()

    def test_tick_profile(self):
        self.standby(callbacks=True, unplugged=True, meter=True, meter_long=True, nohz=b"off")
        self.check_unplugged_result()
        (self.folder / "ready").write_bytes(b"unplugged\n")
        for wrong in ("phosh-wifi-meter", "phosh-wifi-meter-long", "phosh-wifi-callbacks-unplugged"):
            with self.subTest(action=wrong), self.assertRaises(ValueError):
                self.cycle(wrong)
        settings = self.config.read_bytes()
        for opt in (*TICK_CONFIG.splitlines(keepends=True), b"CONFIG_SHIBA_PHOSH_METER_LONG_TEST=y\n",
                    b"CONFIG_SHIBA_PHOSH_METER_TEST=y\n"):
            for invalid in (settings.replace(opt, b""), settings + opt):
                self.config.write_bytes(invalid)
                with self.subTest(option=opt), self.assertRaises(ValueError):
                    self.cycle("standby-result")
        for invalid in (settings + b"CONFIG_HZ_PERIODIC=y\n", settings + b"CONFIG_NO_HZ_FULL=y\n",
                        settings.replace(b"CONFIG_HZ=250", b"CONFIG_HZ=100")):
            self.config.write_bytes(invalid)
            with self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.config.write_bytes(settings)
        image = self.root / "Image"
        good = image.read_bytes()
        for altered in (good + TICK_MARKER, good.replace(TICK_MARKER, b""), good.replace(PRE_THAW, b"")):
            image.write_bytes(altered)
            with self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.get.assert_not_called()

    def test_domain_profile(self):
        self.check_domain_profile("phosh-wifi-domains")

    def test_gpu_meter_profile(self):
        self.check_domain_profile("phosh-wifi-gpu-meter")

    def test_main_meter_profile(self):
        self.check_domain_profile("phosh-wifi-main-meter")

    def test_rates_profile(self):
        self.check_domain_profile("phosh-wifi-domains", rates=True)

    def test_wfi_profile(self):
        self.check_domain_profile("phosh-wifi-domains", wfi=True)

    def test_mixed_meter_profile(self):
        self.individual_wakes(1, callbacks=True, unplugged=True, meter=True, meter_long=True, nohz=b"on",
                              domains=True, gpu_meter=True, main_meter=True)
        self.args.round = None
        for mode in ("phosh-wifi-gpu-meter", "phosh-wifi-main-meter", "phosh-wifi-domains", "standby-result"):
            invoke = Mock()
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.cycle(mode, invoke)
            invoke.assert_not_called()
        self.get.assert_not_called()

    def check_domain_profile(self, mode, *, rates=False, wfi=False):
        gpu_meter = mode == "phosh-wifi-gpu-meter"
        main_meter = mode == "phosh-wifi-main-meter"
        self.standby(callbacks=True, unplugged=True, meter=True, meter_long=True, nohz=b"on", domains=True,
                     gpu_meter=gpu_meter, main_meter=main_meter, rates=rates, wfi=wfi)
        self.check_unplugged_result()
        (self.folder / "ready").write_bytes(b"unplugged\n")
        for wrong in ("phosh-wifi-domains", "phosh-wifi-gpu-meter", "phosh-wifi-main-meter",
                      "phosh-wifi-ticks", "phosh-wifi-meter-long"):
            if wrong == mode:
                continue
            invoke = Mock()
            with self.subTest(action=wrong), self.assertRaises(ValueError):
                self.cycle(wrong, invoke)
            invoke.assert_not_called()
        cmdline = self.root / "proc/cmdline"
        flags = cmdline.read_bytes()
        for bad in (b"", b"nohz=off", b"nohz=on nohz=off", b"nohz=on nohz=on", b"-- nohz=on", b'"nohz=on"'):
            cmdline.write_bytes(flags.replace(b"nohz=on", bad))
            for action in (mode, "standby-result"):
                with self.subTest(action=action, flags=bad), self.assertRaises(ValueError):
                    self.cycle(action)
        cmdline.write_bytes(flags)
        self.record.write_bytes(self.rows.replace(b"1600", b"1610", 1))
        with self.assertRaises(ValueError):
            self.cycle("standby-result")
        self.record.write_bytes(self.rows)
        settings = self.config.read_bytes()
        for invalid in (settings + DOMAIN_CONFIG, settings + RATES_CONFIG, settings + WFI_CONFIG,
                        settings.replace(DOMAIN_CONFIG, b""),
                        settings.replace(DOMAIN_CONFIG, b"CONFIG_SHIBA_PHOSH_DOMAIN_TEST=m\n")):
            self.config.write_bytes(invalid)
            with self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.config.write_bytes(settings)
        image = self.root / "Image"
        good = image.read_bytes()
        for altered in (good + DOMAIN_MARKER, good.replace(DOMAIN_MARKER, b""), good.replace(TICK_MARKER, b""),
                        good.replace(b",%02x\n", b"\n"), good.replace(b",%02x\n", b",%02x,%02x\n"),
                        good + GPU_METER_MARKER, good + MAIN_METER_MARKER, good + RATES_MARKER, good + WFI_MARKER):
            image.write_bytes(altered)
            with self.assertRaises(ValueError):
                self.cycle("standby-result")
        if gpu_meter or main_meter or rates or wfi:
            if rates or wfi:
                expected, setting = (RATES_MARKER, RATES_CONFIG) if rates else (WFI_MARKER, WFI_CONFIG)
                malformed = (expected[:-1] + b"s", WFI_MARKER if rates else RATES_MARKER)
                for config, marker in ((GPU_METER_CONFIG, GPU_METER_MARKER), (MAIN_METER_CONFIG, MAIN_METER_MARKER),
                                       (RATES_CONFIG, RATES_MARKER), (WFI_CONFIG, WFI_MARKER)):
                    if config == setting:
                        continue
                    self.config.write_bytes(settings + config)
                    image.write_bytes(good + marker)
                    with self.subTest(config=config), self.assertRaises(ValueError):
                        self.cycle("standby-result")
                self.config.write_bytes(settings)
            else:
                expected = GPU_METER_MARKER if gpu_meter else MAIN_METER_MARKER
                setting = GPU_METER_CONFIG if gpu_meter else MAIN_METER_CONFIG
                malformed = (expected.replace(b"%u", b"%llu"), expected.replace(b",%llu\n", b"\n"))
            for marker in (b"", *malformed):
                image.write_bytes(good.replace(expected, marker))
                with self.subTest(marker=marker), self.assertRaises(ValueError):
                    self.cycle("standby-result")
            image.write_bytes(good)
            for invalid in (settings + setting, settings.replace(setting, b""),
                            settings.replace(setting, setting.replace(b"=y", b"=m"))):
                self.config.write_bytes(invalid)
                with self.assertRaises(ValueError):
                    self.cycle("standby-result")
            image.write_bytes(good.replace(DOMAIN_MARKER, b""))
            self.config.write_bytes(settings.replace(DOMAIN_CONFIG, b""))
            with self.assertRaises(ValueError):
                self.cycle("standby-result")
        # A complete domains signature without the underlying tick trial is invalid.
        image.write_bytes(good.replace(TICK_MARKER, b""))
        self.config.write_bytes(settings.replace(TICK_CONFIG, b""))
        with self.assertRaises(ValueError):
            self.cycle("standby-result")
        self.get.assert_not_called()

    def test_tick_rejects_domains(self):
        self.individual_wakes(1, callbacks=True, unplugged=True, meter=True, meter_long=True, nohz=b"on")
        self.args.round = None
        with self.assertRaises(ValueError):
            self.cycle("phosh-wifi-domains")
        with (self.root / "Image").open("ab") as image:
            image.write(DOMAIN_MARKER)
        with self.assertRaises(ValueError):
            self.cycle("phosh-wifi-ticks", Mock(return_value=notes))
        self.get.assert_not_called()

    def test_meter_profile_swaps(self):
        for long in (False, True):
            self.individual_wakes(1, callbacks=True, unplugged=True, meter=True, meter_long=long)
            self.args.round = None
            action = "phosh-wifi-meter-long" if long else "phosh-wifi-meter"
            other = "phosh-wifi-meter" if long else "phosh-wifi-meter-long"
            for wrong in (other, "phosh-wifi-ticks", "phosh-wifi-domains", "phosh-wifi-gpu-meter",
                          "phosh-wifi-main-meter", "phosh-wifi-callbacks-unplugged",
                          "phosh-wifi-callbacks-unplugged-power"):
                with self.subTest(wrong=wrong, long=long), self.assertRaises(ValueError):
                    self.cycle(wrong)
            with (self.root / "Image").open("ab") as image:
                image.write(PRE_THAW)
            with self.assertRaises(ValueError):
                self.cycle(action)
        self.individual_wakes(1, callbacks=True, unplugged=True, meter_long=True)
        self.args.round = None
        for wrong in ("phosh-wifi-meter-long", "phosh-wifi-callbacks-unplugged"):
            with self.assertRaises(ValueError):
                self.cycle(wrong)
        self.get.assert_not_called()

    def test_callbacks_unplugged_power_first(self):
        self.standby(unplugged=True, callbacks=True, callback_power=True, power=True)
        self.check_unplugged_result(power=True)
        (self.folder / "ready").write_bytes(b"unplugged-power\n")
        image = self.root / "Image"
        base = image.read_bytes().removesuffix(b"freeze-1-power\0")
        for marker in (b"", b"freeze-1-power", b"freeze-1-power\0" * 2):
            image.write_bytes(base + marker)
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.get.assert_not_called()

    def test_callbacks_unplugged_power_capable_timer(self):
        self.standby(unplugged=True, callbacks=True, callback_power=True)
        self.check_unplugged_result()
        # A 16-byte file can start with the timer token and smuggle in
        # the first six bytes of the result. Validate the files separately.
        (self.folder / "ready").write_bytes(b"unplugged\n" + self.rows[:6])
        self.record.write_bytes(self.rows[6:])
        with self.assertRaises(ValueError):
            self.cycle("standby-result")

    def test_callbacks_unplugged_power_old_image(self):
        with self.assertRaises(ValueError):
            self.standby(unplugged=True, callbacks=True, power=True)
        self.get.assert_not_called()
        self.assertFalse(self.folder.exists())

    def test_callbacks_unplugged_power_wrong_arm(self):
        with self.assertRaises(ValueError):
            self.standby(unplugged=True, callbacks=True, callback_power=True, power=True, mode=b"unplugged\n")

    def check_unplugged_result(self, *, power=False):
        progress = self.folder / "progress.json"
        done = b'{"completed": 3, "failed": false, "round": 3, "stage": "complete"}\n'
        with self.assertRaises(ValueError):
            self.cycle("standby-result")
        for value in (done.replace(b'"complete"', b'"publish"'), done.replace(b"false", b"true"),
                      done.replace(b": 3", b": 2"), done + b"\n"):
            progress.write_bytes(value)
            progress.chmod(0o600)
            with self.subTest(progress=value), self.assertRaises(ValueError):
                self.cycle("standby-result")
        progress.write_bytes(done)
        progress.chmod(0o644)
        with self.assertRaises(ValueError):
            self.cycle("standby-result")
        progress.chmod(0o600)
        progress.rename(self.folder / "other")
        progress.symlink_to("other")
        with self.assertRaises(ValueError):
            self.cycle("standby-result")
        progress.unlink()
        (self.folder / "other").rename(progress)
        report = self.cycle("standby-result")
        self.assertTrue(report["unplugged"])
        self.assertIs(report["power"], power)
        self.assertEqual(len(report["cycles"]), 3)
        for ready in (b"timer\n", b"power\n", b"unplugged", b"unplugged\n\n", b"unplugged ",
                      b"unplugged-power", b"unplugged-power\n\n", b"unplugged-power ", b"x" * 4096):
            (self.folder / "ready").write_bytes(ready)
            with self.subTest(ready=ready), self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.get.assert_not_called()

    def test_unplugged_wrong_arm(self):
        with self.assertRaises(ValueError):
            self.standby(mode=b"timer\n", unplugged=True)

    def test_callbacks_unplugged_wrong_arm(self):
        with self.assertRaises(ValueError):
            self.standby(mode=b"timer\n", callbacks=True, unplugged=True)

    def test_callbacks_unplugged_boot_checks(self):
        self.individual_wakes(1, callbacks=True, callback_power=True, unplugged=True)
        self.args.round = None
        cmdline = self.root / "proc/cmdline"
        flags = cmdline.read_bytes().strip()
        for key in (b"shiba.phosh_callbacks=1", b"shiba.phosh_wifi_unplugged=1",
                    b"shiba.phosh_wifi_cycles=1", b"shiba.phosh_wifi_resume=1"):
            for invalid in (flags.replace(key, b""), flags + b" " + key, flags.replace(key, key[:-2]),
                            flags.replace(key, key[:-1] + b"0")):
                cmdline.write_bytes(invalid + b"\n")
                for action in ("phosh-wifi-callbacks-unplugged", "phosh-wifi-callbacks-unplugged-power"):
                    with self.subTest(flags=invalid, action=action), self.assertRaises(ValueError):
                        self.cycle(action)
        cmdline.write_bytes(flags + b" shiba.phosh_wifi_endurance=1\n")
        with self.assertRaises(ValueError):
            self.cycle("phosh-wifi-callbacks-unplugged")
        cmdline.write_bytes(flags + b"\n")
        self.base.write("log", START)
        with self.assertRaises(ValueError):
            self.cycle("phosh-wifi-callbacks-unplugged")
        self.individual_wakes(1, unplugged=True)
        self.args.round = None
        cmdline.write_bytes(flags + b"\n")
        with self.assertRaises(ValueError):
            self.cycle("phosh-unplugged")
        self.get.assert_not_called()

    def test_unplugged_boot_checks(self):
        self.individual_wakes(1, unplugged=True)
        self.args.round = None
        cmdline = self.root / "proc/cmdline"
        flags = cmdline.read_bytes().strip()
        key = b"shiba.phosh_wifi_unplugged=1"
        for invalid in (flags.replace(key, b""), flags + b" " + key,
                        flags.replace(key, key[:-1] + b"0"), flags + b" shiba.phosh_wifi_endurance=1"):
            cmdline.write_bytes(invalid + b"\n")
            with self.subTest(flags=invalid), self.assertRaises(ValueError):
                self.cycle("phosh-unplugged")
        cmdline.write_bytes(flags + b"\n")
        self.base.write("log", START)
        with self.assertRaises(ValueError):
            self.cycle("phosh-unplugged")
        self.individual_wakes(1)
        self.args.round = None
        cmdline.write_bytes(flags + b"\n")
        with self.assertRaises(ValueError):
            self.cycle("phosh-standby")
        self.get.assert_not_called()

    def test_endurance_complete(self):
        self.standby(endurance=True)
        self.base.write("proc/cmdline", (self.root / "proc/cmdline").read_bytes().replace(b" log_buf_len=1024K", b""))
        report = self.cycle("standby-result")
        self.assertFalse(report["power"])
        self.assertEqual([row["headroom_s"] for row in report["cycles"]], [42] * 30)
        self.record.write_bytes((b"999999 " * 7 + b"60\n") * 30)
        cycles = self.cycle("standby-result")["cycles"]
        self.assertEqual([row["feed_ms"] for row in cycles], [999999] * 30)
        self.get.assert_not_called()

    def test_endurance_reject_wrong_history_or_result(self):
        self.standby(endurance=True)
        row = self.rows.splitlines(keepends=True)[0]
        for raw in (row * 3, row * 29, row * 31, row * 29 + row.replace(b" 42\n", b" 41\n")):
            self.record.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.record.write_bytes(self.rows)
        (self.folder / "ready").write_bytes(b"power\n")
        with self.assertRaises(ValueError):
            self.cycle("standby-result")
        (self.folder / "ready").write_bytes(b"timer\n")
        log = self.root / "log"
        log.write_bytes(log.read_bytes().replace(b"radio cycle=29 ", b"radio cycle=28 "))
        with self.assertRaises(ValueError):
            self.cycle("standby-result")
        self.get.assert_not_called()

    def test_endurance_effective_log_size(self):
        self.individual_wakes(1, endurance=True)
        self.args.round = None
        cmdline = self.root / "proc/cmdline"
        cmdline.write_bytes(cmdline.read_bytes().replace(b"log_buf_len=1024K", b"log_buf_len=4M"))
        small = LOG_SIZE.replace(b"4194304 + 8388608 = 12582912", b"1048576 + 2097152 = 3145728")
        for log in (b"", small, LOG_SIZE * 2, LOG_SIZE + small, LOG_SIZE.replace(b"8388608", b"unknown"),
                    LOG_SIZE.replace(b"bytes", b"bytes trailing"), b"extra " + LOG_SIZE):
            self.base.write("log", log + START)
            with self.subTest(log=log), self.assertRaises(ValueError):
                self.cycle("phosh-endurance")
            self.get.assert_not_called()

    def test_endurance_boot_flags(self):
        self.individual_wakes(1, endurance=True)
        self.args.round = None
        cmdline = self.root / "proc/cmdline"
        flags = cmdline.read_bytes().strip()
        for flag in (b"shiba.phosh_wifi_cycles=1", b"shiba.phosh_wifi_endurance=1"):
            for invalid in (flags.replace(flag, b""), flags + b" " + flag,
                            flags.replace(flag, flag.split(b"=")[0] + b"=0")):
                cmdline.write_bytes(invalid + b"\n")
                with self.subTest(cmdline=invalid), self.assertRaises(ValueError):
                    self.cycle("phosh-endurance")
                self.get.assert_not_called()
        self.individual_wakes(1)
        self.args.round = None
        cmdline.write_bytes(flags + b"\n")
        with self.assertRaises(ValueError):
            self.cycle("phosh-standby")
        self.get.assert_not_called()

    def test_standby_complete(self):
        self.standby()
        report = self.cycle("standby-result")
        self.assertFalse(report["power"])
        self.assertEqual(report["cycles"], [dict(verify_ms=1100, reload_ms=0, guard_ms=700,
                                                 radio_ms=3000, associate_ms=9800, ipv4_ms=1500,
                                                 feed_ms=9000, headroom_s=42)] * 3)
        self.get.assert_not_called()
        self.individual_wakes(1)
        self.args.round = None
        with self.assertRaises(ValueError):
            self.cycle("phosh-standby")
        self.get.assert_not_called()

    def test_standby_physical(self):
        self.standby(power=True)
        self.assertTrue(self.cycle("standby-result")["power"])
        self.get.assert_not_called()

    def test_standby_maximum_result_size(self):
        self.standby()
        self.record.write_bytes((b"999999 " * 7 + b"60\n") * 3)
        cycles = self.cycle("standby-result")["cycles"]
        self.assertEqual([row["feed_ms"] for row in cycles], [999999] * 3)
        self.get.assert_not_called()

    def test_standby_dead_worker(self):
        self.base.write("dead")
        with self.assertRaises(ValueError):
            self.standby()
        self.assertFalse((self.folder / "input").exists())
        self.assertFalse((self.folder / "ready").exists())

    def test_standby_wrong_arm(self):
        with self.assertRaises(ValueError):
            self.standby(mode=b"power\n")

    def test_standby_corrupt_worker(self):
        self.corrupt = True
        with self.assertRaises(ValueError):
            self.standby()
        self.assertFalse((self.root / "input").exists())

    def test_standby_reject_incomplete_or_foreign_results(self):
        self.standby()
        for raw in (b"", self.rows[:-1], self.rows * 2, self.rows + b"\n", self.rows.replace(b"700", b"007"),
                    b"1100 0 700 3000 9800 1500\n" * 3, self.rows.replace(b" 42\n", b"\n", 1),
                    self.rows.replace(b" 42\n", b" 42 1\n", 1), self.rows.replace(b" 42\n", b"  42\n", 1),
                    self.rows.replace(b"3000", b"-1"), self.rows.replace(b"1100 ", b""),
                    self.rows.replace(b"0 ", b"10000000 ", 1), self.rows + b"x\n"):
            self.record.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.cycle("standby-result")
        self.record.write_bytes(self.rows)
        for name, invalid in (("state", b"active"), ("log", START), ("status", offline),
                              ("run/shiba-standby/ready", b"foreign\n")):
            path = self.root / name
            prior = path.read_bytes()
            path.write_bytes(invalid)
            with self.assertRaises(ValueError):
                self.cycle("standby-result")
            path.write_bytes(prior)
        self.get.assert_not_called()

    def test_individual_wrong_history_or_mode(self):
        self.phosh_setup()
        self.args.round = 1
        with self.assertRaises(ValueError):
            self.cycle("phosh-rejoin")
        self.individual_wakes(2)
        with self.assertRaises(ValueError):
            self.cycle("phosh-power-rejoin")
        for n in (None, 0, 1, 3, 4, True):
            self.args.round = n
            with self.assertRaises(ValueError):
                self.cycle("phosh-rejoin")
        self.args.round = None
        with self.assertRaises(ValueError):
            self.cycle("phosh-cycle")
        self.args.round = 2
        log = (self.root / "log").read_bytes()
        for marker in (b"radio cycle=1", b"phosh idle cycle=1", b"phosh Wi-Fi restart", b"restored=1"):
            self.base.write("log", log.replace(marker, b"invalid"))
            with self.assertRaises(ValueError):
                self.cycle("phosh-rejoin")
        self.get.assert_not_called()

    def test_individual_bad_timing(self):
        for timing in (b"", b"01 2 3\n", b"1 -2 3\n", b"1 2 3 4\n", b"payload\n", b"1 2 8888888888\n"):
            self.get.reset_mock()
            self.individual_wakes(1)
            self.base.write("timing", timing)
            with self.assertRaises(ValueError):
                self.cycle("phosh-rejoin")
            self.get.assert_called_once_with()

    def test_phosh_requires_first_radio_and_exact_boot(self):
        for action in ("phosh-cycle", "phosh-power-cycle"):
            with self.assertRaises(ValueError):
                self.cycle(action)
        self.phosh_setup()
        self.args.round = 2
        with self.assertRaises(ValueError):
            self.cycle("phosh-cycle")
        self.args.round = None
        for bad in (b"", START * 2, START + b"phosh idle cycle=1 begin\n", START + b"phosh freezer thawed host idle\n"):
            self.base.write("log", bad)
            with self.assertRaises(ValueError):
                self.cycle("phosh-power-cycle")
        self.base.write("log", START)
        self.base.mkdir("run/shiba-phosh-thawed")
        with self.assertRaises(ValueError):
            self.cycle("phosh-cycle")
        self.get.assert_not_called()

    def test_phosh_rejects_partial_or_failed_recovery(self):
        event = self.phosh_setup()
        for bad in (event.replace(b"cycle=2", b"cycle=3"), event.replace(QUIET, b"", 1),
                    event.replace(b"mgmt=0", b"mgmt=1"), event.split(b"phosh Wi-Fi")[0],
                    event + b"phosh freezer thawed host idle\n"):
            self.get.reset_mock()
            self.base.write("log", START)
            self.base.write("event", bad)
            with self.assertRaises(ValueError):
                self.cycle("phosh-cycle")
            self.get.assert_called_once_with()

    def test_phosh_requires_ipv4_after_rejoin(self):
        self.phosh_setup()
        self.base.write("final", offline)
        with self.assertRaises(ValueError):
            self.cycle("phosh-power-cycle")
        self.get.assert_called_once_with()

    def test_phosh_guards_before_reading_profile(self):
        self.phosh_setup()
        for name in ("config", "Image", "proc/cmdline"):
            path = self.root / name
            original = path.read_bytes()
            for line in original.splitlines(keepends=True):
                if not any(key in line for key in (b"POWER_WAKE_TEST", b"FW_CACHE", b"WLAN_AWAKE_TEST",
                                                   b"frozen scsi", b"phosh_wifi_resume")):
                    continue
                with self.subTest(name=name):
                    path.write_bytes(original.replace(line, b""))
                    with self.assertRaises(ValueError):
                        self.cycle("phosh-cycle")
                    self.get.assert_not_called()
            path.write_bytes(original)

    def refused(self):
        with self.assertRaises(ValueError):
            self.cycle()
        self.get.assert_not_called()
        self.assertFalse((self.root / "input").exists())

    def test_kernel_configuration(self):
        for setting in self.enabled.splitlines():
            self.config.write_bytes(self.enabled.replace(setting, b""))
            self.refused()
        for symbol in ("PM_SLEEP", "SUSPEND", "HIBERNATION", "SHIBA_WLAN_CLIENT_PREFLIGHT"):
            self.config.write_bytes(self.enabled + f"CONFIG_{symbol}=y\n".encode())
            self.refused()
        self.installed.assert_not_called()

    def test_kernel_without_ufs_observer(self):
        self.base.write("Image", notes + PKTID_MARKER + BATCH_MARKER + DRAIN_MARKER)
        self.refused()

    def test_require_one_pktid_marker(self):
        for marker in (b"", PKTID_MARKER * 2, PKTID_MARKER.rstrip(),
                       PKTID_MARKER.replace(b"returned=", b"status="),
                       PKTID_MARKER + b"shiba wlan: pktid old\n"):
            with self.subTest(marker=marker):
                self.base.write("Image", observer_image(pktid=marker))
                self.refused()

    def test_require_one_rx_batch_marker(self):
        for marker in (b"", BATCH_MARKER * 2, BATCH_MARKER.rstrip(),
                       BATCH_MARKER.replace(b"empty=", b"unused="),
                       BATCH_MARKER + b"shiba wlan: rx batch old\n"):
            with self.subTest(marker=marker):
                self.base.write("Image", observer_image(batch=marker))
                self.refused()

    def test_require_one_packet_drain_marker(self):
        for marker in (b"", DRAIN_MARKER * 2, DRAIN_MARKER.rstrip(),
                       DRAIN_MARKER.replace(b"errors=", b"status="),
                       DRAIN_MARKER + b"shiba wlan: packet drain old\n"):
            with self.subTest(marker=marker):
                self.base.write("Image", observer_image(drain=marker))
                self.refused()

    def test_old_observer_without_queue_drain(self):
        self.base.write("Image", observer_image(queues=b""))
        self.refused()

    def test_require_one_retained_marker(self):
        for marker in (b"", RETAINED_MARKER * 2, RETAINED_MARKER.rstrip(),
                       RETAINED_MARKER.replace(b"device_resume=1", b"device_resume=0"),
                       RETAINED_MARKER + b"shiba-ufs: retained\n"):
            with self.subTest(marker=marker):
                self.base.write("Image", observer_image(retained=marker))
                self.refused()

    def test_require_one_wlun_marker(self):
        for marker in (b"", WLUN_MARKER * 2, WLUN_MARKER.rstrip(),
                       WLUN_MARKER.replace(b"quiesced=1", b"quiesced=0"),
                       WLUN_MARKER + b"shiba-ufs: wlun\n"):
            with self.subTest(marker=marker):
                self.base.write("Image", observer_image(wlun=marker))
                self.refused()

    def test_require_one_quiesce_marker(self):
        for marker in (OLD_QUEUE_MARKER, OLD_QUEUE_MARKER + QUEUE_MARKER, QUEUE_MARKER * 2,
                       QUEUE_MARKER.replace(b"released=4", b"released=40")):
            with self.subTest(marker=marker):
                self.base.write("Image", observer_image(queues=marker))
                self.refused()

    def test_kernel_missing_frozen_marker(self):
        self.base.write("Image", observer_image(frozen=b""))
        self.refused()

    def test_notes(self):
        for raw in (notes[:-1], b"Z" * 84):
            self.base.write("sys/kernel/notes", raw)
            self.refused()
        self.base.write("sys/kernel/notes", notes)
        self.base.write("Image", (self.root / "Image").read_bytes() + notes)
        self.refused()

    def test_boot_and_package_guards(self):
        self.installed.return_value = "6" * 36
        self.refused()
        self.installed.return_value = self.boot_id
        for program, content in self.programs.items():
            path = self.base.write(program.relative_to("/"), b"stale")
            self.refused()
            path.write_bytes(content)

    def test_round_and_country(self):
        for number in (0, True, 1.0, 2, 8):
            self.args.round = number
            self.refused()
        self.args.round = 1
        self.args.country = "CA"
        self.refused()

    def test_last_round(self):
        self.args.round = 7
        log = START
        for n in range(1, 7):
            log += REPORT + f"task freezer cycle={n} thawed host idle\n".encode() + START
        self.base.write("log", log)
        self.assertTrue(self.cycle()["associated"])
        self.assertIn("number=8\n", (self.root / "start").read_text())

    def test_require_quiet_history_before_credentials(self):
        self.args.round = 2
        for event in BAD_EVENTS:
            with self.subTest(event=event):
                self.base.write("log", START + event + THAW + START)
                self.refused()

    def test_require_quiet_window_after_worker(self):
        for event in BAD_EVENTS:
            with self.subTest(event=event):
                self.get.reset_mock()
                (self.root / "input").unlink(missing_ok=True)
                self.base.write("log", START)
                self.base.write("event", event)
                with self.assertRaises(ValueError):
                    self.cycle()
                self.get.assert_called_once_with()
                self.assertTrue((self.root / "input").exists())

    def test_windows_must_correspond_to_thaws(self):
        self.args.round = 3
        # Two quiet lines and two thaws, but no proof for the first hold.
        second = b"task freezer cycle=2 thawed host idle\n"
        self.base.write("log", START + THAW + START + REPORT + REPORT + second + START)
        self.refused()

    def test_retained_must_follow_activation(self):
        self.args.round = 2
        self.base.write("log", RETAINED + START + WLUN_REPORT + THAW + START)
        self.refused()

    def test_unfinished_queue_window(self):
        self.args.round = 2
        for partial in (RETAINED, RETAINED + WLUN, RETAINED + WLUN + QUEUES):
            with self.subTest(partial=partial):
                self.base.write("log", START + REPORT + THAW + START + partial)
                self.refused()

    def test_require_active_disks_before_credentials(self):
        for disk in ("sda", "sdb", "sdc", "sdd"):
            dev = self.root / "sys/class/block" / disk / "device"
            for name, bad in (("state", b"quiesce"), ("power/control", b"auto"),
                              ("power/runtime_status", b"suspended")):
                with self.subTest(disk=disk, name=name):
                    path = dev / name
                    good = path.read_bytes()
                    path.write_bytes(bad)
                    self.refused()
                    path.write_bytes(good)

    def test_require_active_disks_after_worker(self):
        self.base.write("lose-disk")
        with self.assertRaises(ValueError):
            self.cycle()
        self.get.assert_called_once_with()
        self.assertTrue((self.root / "input").exists())

    def test_missing_power_state(self):
        (self.root / "sys/power/state").unlink()
        self.refused()

    def test_preflight(self):
        for path, value in (("sys/power/state", b"freeze\n"),
                            ("sys/power/pm_freeze_timeout", b"2000\n"),
                            ("sys/class/watchdog/watchdog0/timeleft", b"34\n"),
                            ("status", offline), ("status", b'{"ok":true,"other":true}')):
            old = (self.root / path).read_bytes()
            self.base.write(path, value)
            self.refused()
            self.base.write(path, old)
        self.base.write("run/shiba-station/awake-attempt")
        self.refused()

    def test_bad_worker_digest(self):
        self.corrupt = True
        with self.assertRaises(ValueError):
            self.cycle()
        self.get.assert_called_once_with()
        self.assertFalse((self.root / "input").exists())

    def test_rejoin_required(self):
        self.base.write("final", offline)
        with self.assertRaises(ValueError):
            self.cycle()
        self.assertTrue((self.root / "input").exists())


if __name__ == "__main__":
    unittest.main()
