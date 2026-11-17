"""Run the dedicated init with real BusyBox shell, files and child descriptors.

UID/PID, mounts, network, watchdog device type and Dropbear are adapted to
private regular files. No physical device, mount, network or reboot is used.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile


def require(value, detail):
    if not value:
        raise AssertionError(detail)


def exercise(root, busybox, scenario):
    source = (root / "tools/selector-debug-init.sh").read_text()
    with tempfile.TemporaryDirectory(prefix="shiba-selector-init-") as temporary:
        home = Path(temporary)
        for name in ("dev", "proc/self", "proc/1/fd", "sys/class/udc/11210000.usb",
                     "sys/class/net/usb0/statistics", "sys/kernel/config",
                     "sys/class/watchdog/watchdog0/device/of_node",
                     "sys/bus/platform/drivers/s3c2410-wdt", "run", "etc/shiba", "lib", "libexec"):
            (home / name).mkdir(parents=True, exist_ok=True)
        (home / "proc/self/stat").write_text(("2" if scenario == "non-pid1" else "1") + " (init) S 0\n")
        (home / "proc/uptime").write_text("20.00 0.00\n")
        (home / "sys/class/udc/11210000.usb/state").write_text("configured\n")
        for name in ("rx_packets", "tx_packets"):
            (home / "sys/class/net/usb0/statistics" / name).write_text("1\n")
        gadget = home / "sys/kernel/config/usb_gadget/shiba"
        (gadget / "functions/rndis.usb0").mkdir(parents=True)
        (gadget / "functions/rndis.usb0/ifname").write_text("usb0\n")
        (home / "etc/shiba/authorized_keys").write_text("PUBLIC-TEST-OWNER-KEY\n")
        if scenario == "missing-keys":
            (home / "etc/shiba/authorized_keys").unlink()
        if scenario == "wrong-interface":
            (gadget / "functions/rndis.usb0/ifname").write_text("eth0\n")
        watchdog = home / "sys/class/watchdog/watchdog0"
        for name, value in {"identity": "S3C2410 Watchdog", "nowayout": "1", "timeout": "60",
                            "timeleft": "60", "state": "active", "dev": "1:3"}.items():
            (watchdog / name).write_text(value + "\n")
        (watchdog / "device/of_node/compatible").write_bytes(b"google,zuma-wdt\0")
        (watchdog / "device/driver").symlink_to(home / "sys/bus/platform/drivers/s3c2410-wdt")
        (home / "dev/watchdog0").write_bytes(b"")

        def adapt(text):
            return re.sub(r"(?<![\w}/])/(dev|proc|sys|run|etc|tmp|root)(?=/|\b)",
                          lambda match: str(home / match.group(1)), text)

        for name in ("ram-debug-runtime", "watchdog-runtime"):
            library = (root / "tools" / (name + ".sh")).read_text()
            if name == "watchdog-runtime":
                require(library.count('[ -c "$wdt_dev" ]') == 1, "Watchdog type boundary moved")
                library = library.replace('[ -c "$wdt_dev" ]', '[ -f "$wdt_dev" ]')
            (home / "lib" / (name + ".sh")).write_text(adapt(library))

        prefix = "\n".join(f"{key}={shlex.quote(str(value))}" for key, value in {
            "host_bb": busybox, "fixture": home, "scenario": scenario,
            "record": home / "events",
        }.items()) + "\n"
        # The host BusyBox may provide only ash. Ordinary file operations use
        # the host's exact coreutils executables, always on private fixtures.
        commands = {name: shutil.which(name) for name in
                    ("mkdir", "chmod", "ln", "readlink", "mv", "cat", "cp", "stat")}
        require(all(commands.values()), commands)
        dispatch = "case \"$1\" in\n"
        for name, path in commands.items():
            dispatch += f"{name}) shift; exec {shlex.quote(path)} \"$@\" ;;\n"
        (home / "files.sh").write_text(dispatch + "*) exit 98 ;;\nesac\n")
        (home / "fdcheck.sh").write_text(prefix + r'''
if [ -L /proc/self/fd/3 ]; then state=leaked; else state=closed; fi
for descriptor in /proc/self/fd/*; do
    [ ! "$descriptor" -ef "$fixture/dev/watchdog0" ] || state=leaked
done
printf 'fd3.%s %s\n' "$state" "$1" >>"$record"
''')
        (home / "dropbearkey.sh").write_text(prefix + r'''
"$host_bb" sh "$fixture/fdcheck.sh" ssh-key
if [ "$1" = -t ]; then
    printf 'keygen\n' >>"$record"
    printf 'SYNTHETIC-KEY\n' >"$fixture/run/ssh/hostkey"
else
    printf 'ssh-ed25519 PUBLIC-TEST-HOST-KEY\n'
fi
''')
        (home / "dropbear.sh").write_text(prefix + r'''
"$host_bb" sh "$fixture/fdcheck.sh" ssh-exec
printf 'ssh.exec %s\n' "$*" >>"$record"
''')
        sshd = adapt((root / "tools/ram-debug-sshd.sh").read_text())
        sshd = sshd.replace('bb() { /bin/busybox "$@"; }', '__BB_FILES__')
        sshd = sshd.replace("/bin/busybox", shlex.quote(str(busybox)))
        sshd = sshd.replace('__BB_FILES__', 'bb() { ' + shlex.quote(str(busybox)) + ' sh ' +
                            shlex.quote(str(home / "files.sh")) + ' "$@"; }')
        for name in ("dropbearkey", "dropbear"):
            sshd = sshd.replace("/bin/" + name,
                                shlex.quote(str(busybox)) + " sh " + shlex.quote(str(home / (name + ".sh"))))
        (home / "libexec/ram-debug-sshd.sh").write_text(sshd)

        code = adapt(source)
        require(code.count('/bin/busybox "$@" 3>&-') == 1, "Child descriptor wrapper changed")
        code = code.replace('/bin/busybox "$@"', 'test_bb "$@"')
        for name in ("ram-debug-runtime", "watchdog-runtime"):
            code = code.replace("/lib/" + name + ".sh", str(home / "lib" / (name + ".sh")))
        code = code.replace("/libexec/ram-debug-sshd.sh", str(home / "libexec/ram-debug-sshd.sh"))
        code = code.replace("/bin/sh ", shlex.quote(str(busybox)) + " sh ")
        callbacks = r'''
cycles=0
test_bb() {
    "$host_bb" sh "$fixture/fdcheck.sh" helper
    for arg in "$@"; do
        case "$arg" in
            "$fixture"/*|/bin/busybox) ;;
            /dev|/dev/*|/proc|/proc/*|/sys|/sys/*|/run|/run/*|/etc|/etc/*|/tmp|/tmp/*|/root|/root/*) return 99 ;;
        esac
    done
    case "$1" in
        id)
            if [ "$scenario" = nonroot ]; then printf '1000\n'; else printf '0\n'; fi
            [ "$scenario" != uid-failure ]
            ;;
        uname)
            printf 'uname\n' >>"$record"
            if [ "$scenario" = wrong-release ]; then printf 'wrong\n'
            else printf '7.3.0-rc7-shiba-bootloader-control1\n'; fi
            [ "$scenario" != release-failure ]
            ;;
        stat)
            if [ "$2:$3:$4" = "-c:%t:%T:$fixture/dev/watchdog0" ]; then
                printf '1:3\n'
            else "$host_bb" sh "$fixture/files.sh" "$@"; fi
            ;;
        mount)
            printf 'mount %s\n' "$*" >>"$record"
            case "$scenario:$*" in
                configfs-failure:"mount -t configfs configfs $fixture/sys/kernel/config") return 37 ;;
            esac
            ;;
        ip|httpd|timeout)
            "$host_bb" sh "$fixture/fdcheck.sh" "$1"
            printf '%s\n' "$*" >>"$record"
            ;;
        sleep)
            cycles=$((cycles+1))
            if [ "$scenario" = deadline ]; then
                if [ "$cycles" -ge 4 ]; then wait; exit 0; fi
                case "$cycles" in 1) clock=25.00 ;; 2) clock=919.99 ;; 3) clock=920.00 ;; esac
            else
                if [ "$cycles" -ge 3 ]; then wait; exit 0; fi
                clock=$((20 + cycles * 5)).00
            fi
            printf '%s 0.00\n' "$clock" >"$fixture/proc/uptime"
            ;;
        cat)
            "$host_bb" sh "$fixture/files.sh" "$@" || return
            case "$scenario:$2" in state-failure:"$fixture/sys/class/udc/11210000.usb/state") return 37 ;; esac
            ;;
        mkdir|chmod|ln|readlink|mv) "$host_bb" sh "$fixture/files.sh" "$@" ;;
        *) printf 'forbidden %s\n' "$*" >>"$record"; return 98 ;;
    esac
}
emit() {
    case "$*" in
        SHIBA_WATCHDOG_OPEN*|SHIBA_WATCHDOG_STOP*)
            if [ /proc/self/fd/3 -ef "$fixture/dev/watchdog0" ]; then state=retained; else state=missing; fi
            printf 'owner.fd3.%s\n' "$state" >>"$record"
            ;;
        SHIBA_DEBUG_HOST_PING*)
            if [ -L /proc/self/fd/3 ]; then state=leaked; else state=closed; fi
            printf 'fd3.%s probe-shell\n' "$state" >>"$record"
            ;;
    esac
    printf '%s\n' "$*" >>"$record"
}
'''
        entry_names = re.findall(r'if ! ([a-z_]+) \"\$@\"; then', code)
        require(len(entry_names) == 1, 'Unique dedicated init entry missing')
        anchor = 'if ! ' + entry_names[0] + ' \"$@\"; then'
        require(code.count(anchor) == 1, "Dedicated init entry missing")
        code = code.replace(anchor, callbacks + "\n" + anchor)
        trial = "mainline-gpt-original-v1" if scenario == "wrong-trial" else "mainline-selector-control-v1"
        mode = "core_gpt1" if scenario == "wrong-mode" else "core_selector1"
        prefix += f"export SHIBA_DEBUG_TRIAL={trial} SHIBA_DEBUG_WATCHDOG={mode}\n"
        if scenario == "arguments":
            prefix += "set -- forbidden\n"
        result = subprocess.run([str(busybox), "sh", "-c", prefix + code],
                                capture_output=True, text=True, timeout=10)
        require(result.returncode == 0, (scenario, result.returncode, result.stderr))
        require(not result.stderr, (scenario, result.stderr))
        events = (home / "events").read_text().splitlines()
        server_log = home / "run/ssh/server.log"
        if server_log.exists():
            require(not server_log.read_text(), (scenario, server_log.read_text()))
        require(not any(line.startswith(("fd3.leaked", "forbidden")) for line in events), events)
        if scenario not in ("success", "deadline"):
            require(any(line.startswith("SHIBA_SELECTOR_INIT_ERROR ") for line in events), (scenario, events))
            feeds = [line for line in events if line.startswith("SHIBA_WATCHDOG_FEED ")]
            if scenario == "state-failure":
                require(len(feeds) == 1, events)
                require(not any(line.startswith("SHIBA_RNDIS_STATE ") for line in events), events)
                require((home / "dev/watchdog0").read_bytes() == b".", events)
            else:
                require(not feeds and not (home / "dev/watchdog0").read_bytes(), (scenario, events))
                require(not any(line.startswith(("ssh.exec ", "keygen", "httpd ")) for line in events), events)
                if scenario != "wrong-interface":
                    require(not (gadget / "UDC").exists(), (scenario, events))
                if scenario not in ("wrong-interface", "configfs-failure"):
                    require(not any(line.startswith("ip ") for line in events), (scenario, events))
            return {"case": scenario, "passed": True}
        require(len([line for line in events if line.startswith("SHIBA_WATCHDOG_OPEN ")]) == 1, events)
        require((home / "dev/watchdog0").read_bytes() == b"...", events)
        require(events.count("owner.fd3.retained") == (2 if scenario == "deadline" else 1), events)
        require("owner.fd3.missing" not in events, events)
        require(events.count("uname") == 1, events)
        for role in ("helper", "httpd", "timeout", "ssh-key", "ssh-exec", "probe-shell"):
            require(f"fd3.closed {role}" in events, (role, events))
        require(events.count("keygen") == 1, events)
        require(any(line.startswith("ssh.exec -F -E -s -j -k -r ") and
                    line.endswith("-p 172.16.88.2:22") for line in events), events)
        require((home / "root/.ssh/authorized_keys").read_text() == "PUBLIC-TEST-OWNER-KEY\n", events)
        require((gadget / "strings/0x409/serialnumber").read_text() == "shiba-selector-control1\n", events)
        require((gadget / "UDC").read_text() == "11210000.usb\n", events)
        require(not any("GPT" in line for line in events), events)
        if scenario == "deadline":
            stops = [line for line in events if line.startswith("SHIBA_WATCHDOG_STOP ")]
            require(len(stops) == 1 and "reason=deadline" in stops[0] and "feeds=3" in stops[0], events)
            status = (home / "run/watchdog/status").read_text()
            require("feeding=0\n" in status and "deadline_cs=92000\n" in status, status)
        return {"case": scenario, "passed": True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--busybox", type=Path, required=True)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    entry = root / "tools/selector-debug-init.sh"
    require(entry.is_file(), "Missing dedicated bootloader init")
    source = entry.read_text()
    require(re.findall(r"^\. (.+)$", source, re.M) ==
            ["/lib/ram-debug-runtime.sh", "/lib/watchdog-runtime.sh"], "Unexpected runtime dependency")
    require(not re.search(r"shiba-gpt|shiba-ufs|cryptsetup|/dev/(?:sd|loop|mapper)|shiba-reboot-bootloader|\bshiba-selector-control\b", source),
            "Storage or automatic reboot operation in dedicated init")
    cases = ("success", "arguments", "nonroot", "non-pid1", "wrong-release", "wrong-trial",
             "wrong-mode", "missing-keys", "uid-failure", "release-failure", "configfs-failure",
             "wrong-interface", "state-failure", "deadline")
    results = [exercise(root, args.busybox.resolve(), case) for case in cases]
    report = {"accepted": True, "cases": results,
              "source_sha256": hashlib.sha256(entry.read_bytes()).hexdigest(),
              "test_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "busybox": {"path": str(args.busybox.resolve()),
                          "sha256": hashlib.sha256(args.busybox.read_bytes()).hexdigest()},
              "reused_source_files": {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                                      for name in ("tools/ram-debug-runtime.sh", "tools/watchdog-runtime.sh",
                                                   "tools/ram-debug-sshd.sh")},
              "actual_child_watchdog_identity_checks": True,
              "owner_fd_retained_after_deadline": True,
              "scope": "Actual host BusyBox init, unchanged watchdog and SSH shell, private files and child descriptors; host coreutils provide ordinary fixture file operations. Privileged operations and Dropbear are modeled. No reboot, device, network or mount action."}
    encoded = json.dumps(report, sort_keys=True, indent=2) + "\n"
    if args.evidence:
        with args.evidence.open("x") as stream:
            stream.write(encoded)
        args.evidence.chmod(0o400)
    print(encoded, end="")


if __name__ == "__main__":
    main()
