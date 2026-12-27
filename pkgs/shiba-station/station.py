# SPDX-License-Identifier: GPL-2.0-only
"""Temporary station on the Shiba PCI radio. The USB management link stays up."""
import contextlib
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import resource
import signal
import socket
import stat
import subprocess
import sys
import time

SELF = str(Path(__file__).resolve())
UNIT = "shiba-station.service"
NET = "wlan0"
LABEL = NET + ":shiba"
PCI = Path("/sys/bus/pci/drivers/pcieh")
PHYS = Path("/sys/class/ieee80211")
SYS = Path("/sys/class/net") / NET
NO6 = Path("/proc/sys/net/ipv6/conf") / NET / "disable_ipv6"
OTHER = Path("/run/wpa_supplicant") / NET
RUN = Path("/run/shiba-station")
CONFIG = RUN / "profile"
CONTROL = RUN / "control"
INDEX = RUN / "ifindex"
ENV = {"PATH": "@toolPath@:/run/current-system/sw/bin", "LC_ALL": "C"}
NULL = subprocess.DEVNULL


class Refused(Exception):
    pass


def require(ok):
    if not ok:
        raise Refused


def run(*args, data=b"", timeout=6):
    p = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=NULL,
                       env=ENV, timeout=timeout)
    require(p.returncode == 0)
    return p.stdout


def validate(profile):
    # Match the complete byte format emitted by tools/shiba-wifi.py.
    result = re.fullmatch(
        rb'update_config=0\nnetwork=\{\n    ssid=((?:[0-9a-f]{2}){1,32})\n    proto=RSN\n'
        rb'    key_mgmt=(?:SAE\n    ieee80211w=2|WPA-PSK\n    ieee80211w=1)\n'
        rb'    psk="([^\x00-\x1f\x7f]{8,63})"\n\}\n', profile)
    require(result)
    require("\x00" not in bytes.fromhex(result[1].decode("ascii")).decode("utf-8"))
    result[2].decode("utf-8")
    return f"ctrl_interface={CONTROL}\np2p_disabled=1\n".encode() + profile


def runtime():
    require(os.geteuid() == 0)
    compatible = Path("/sys/firmware/devicetree/base/compatible").read_bytes()
    require(b"google,ZUMA SHIBA" in compatible.split(b"\0"))
    root = RUN.parent.stat()
    dev = f"{os.major(root.st_dev)}:{os.minor(root.st_dev)}"
    mounts = Path("/proc/self/mountinfo").read_text().splitlines()
    require(any(line.split()[2] == dev and line.split()[4] == str(RUN.parent)
                and " - tmpfs " in line for line in mounts))
    # Neither temporary profiles nor supplicant memory should be swapped out.
    swaps = Path("/proc/swaps")
    require(not swaps.exists() or len(swaps.read_text().splitlines()) == 1)
    RUN.mkdir(mode=0o700, exist_ok=True)
    info = RUN.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0
            and stat.S_IMODE(info.st_mode) == 0o700 and info.st_dev == root.st_dev)


def identity():
    # DHD can parent the netdev to either the PCI device or the wiphy.
    phy = (SYS / "phy80211").resolve(strict=True)
    require(phy.name.startswith("phy"))
    if (phy / "device").exists():
        parent = (phy / "device").resolve(strict=True)
    else:
        # Stock PCI DHD leaves the wiphy parent unset, unlike its SDIO path.
        require([p.resolve() for p in PHYS.glob("phy*")] == [phy])
        require(b"driver: wl" in run("ethtool", "-i", NET).splitlines())
        device, = PCI.glob("*:*:*.*")
        parent = device.resolve(strict=True)
    require((parent / "vendor").read_text().strip() == "0x14e4")
    require((parent / "device").read_text().strip() == "0x4444")
    require((parent / "driver").resolve(strict=True) == PCI.resolve(strict=True))
    return int((SYS / "ifindex").read_text())


def owned():
    require(identity() == int(INDEX.read_text()))


def guard_ssh(*, install=False):
    # Older installed roots open the SSH port globally. Keep these two
    # interface-specific rules for this boot, including across service stops.
    rule = ("-i", NET, "-p", "tcp", "-m", "tcp", "--dport", "22", "-j", "DROP")
    expected = ("-A INPUT " + " ".join(rule)).encode()

    def rules(tool):
        lines = run(tool, "-w", "2", "-S", "INPUT").splitlines()
        require(lines and lines[0].startswith(b"-P INPUT "))
        return lines[1:]

    for tool in ("iptables", "ip6tables"):
        entries = rules(tool)
        if install and expected not in entries:
            run(tool, "-w", "2", "-I", "INPUT", "1", *rule)
            entries = rules(tool)
        # A matching rule further down can be shadowed by an earlier ACCEPT.
        require(entries and entries[0] == expected)


def us_domain(report, index):
    # iw also lists the global domain and any other radios. Only this
    # wiphy's self-managed entry can confirm DHD applied the US settings.
    name = b"phy#" + index
    lines = report.splitlines()
    entries = [i for i, line in enumerate(lines)
               if line == name or line.startswith(name + b" ")]
    if len(entries) != 1:
        return False
    pos = entries[0]
    return (lines[pos] == name + b" (self-managed)" and pos + 1 < len(lines)
            and lines[pos + 1] in (b"country US: DFS-UNSET", b"country US: DFS-FCC"))


def wait_us_domain():
    # The driver publishes its regulatory domain asynchronously. Never
    # request a global change or let the supplicant scan while it is pending.
    path = SYS / "phy80211" / "index"
    index = path.read_bytes().strip()
    require(re.fullmatch(rb"0|[1-9][0-9]*", index))
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if us_domain(run("iw", "reg", "get", timeout=2), index):
            owned()
            require(path.read_bytes().strip() == index)
            return
        time.sleep(0.25)
    raise Refused


def ctl(command):
    path = RUN / ("client-" + str(os.getpid()))
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.settimeout(2)
        sock.bind(str(path))
        try:
            sock.connect(str(CONTROL / NET))
            sock.send(command)
            return sock.recv(4096)
        finally:
            path.unlink(missing_ok=True)


def associated():
    try:
        return b"wpa_state=COMPLETED" in ctl(b"STATUS").splitlines()
    except OSError:
        return False


def addresses():
    return [(row["ifname"], addr.get("label"), ipaddress.IPv4Interface(
                f"{addr['local']}/{addr['prefixlen']}"))
            for row in json.loads(run("ip", "-j", "-4", "addr", "show"))
            for addr in row.get("addr_info", []) if addr["family"] == "inet"]


def mine():
    return [ip for dev, label, ip in addresses() if dev == NET and label == LABEL]


def clear_lease():
    owned()
    run("ip", "-4", "addr", "flush", "dev", NET, "label", LABEL)


def lease(event, env):
    # BusyBox calls this executable directly. No default route, resolver,
    # hostname, networkd reload, or commands supplied by the DHCP server.
    require(env.get("interface") == NET)
    owned()
    if event in ("nak", "deconfig"):
        clear_lease()
        return
    if event == "leasefail":
        return
    require(event in ("bound", "renew") and associated())
    ip = ipaddress.IPv4Interface((env["ip"], env["subnet"]))
    net = ip.network
    require(8 <= net.prefixlen <= 30 and not (ip.ip.is_multicast or ip.ip.is_reserved
            or ip.ip.is_loopback or ip.ip.is_link_local or ip.ip.is_unspecified))
    require(ip.ip not in (net.network_address, net.broadcast_address))
    seconds = min(int(env["lease"]), 86400)
    require(seconds > 0)
    entries = addresses()
    require(any(dev == "usb0" for dev, _, _ in entries))
    old = []
    for dev, label, other in entries:
        if dev == NET and label == LABEL:
            old.append(other)
        else:
            require(dev != NET and not net.overlaps(other.network))
    try:
        guard_ssh()
    except (Refused, OSError, subprocess.SubprocessError):
        if old:
            clear_lease()
        raise
    if old and old != [ip]:
        clear_lease()
    line = (f"addr replace {ip} dev {NET} label {LABEL} metric 2048 "
            f"valid_lft {seconds} preferred_lft {seconds}\n")
    run("ip", "-batch", "-", data=line.encode())


def spawn(*args):
    return subprocess.Popen(args, stdin=NULL, stdout=NULL, stderr=NULL, env=ENV)


def terminate(child):
    if child and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=2)


def serve():
    # systemd supervises this process independently of the SSH connection.
    require(os.environ.get("INVOCATION_ID"))
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    radio = dhcp = None
    changed = False
    previous = None
    try:
        owned()
        require(not any(dev == NET for dev, _, _ in addresses()))
        require(not (int((SYS / "flags").read_text(), 0) & 1))
        require(not OTHER.exists())
        guard_ssh(install=True)
        if NO6.exists():
            previous = NO6.read_text().strip()
            require(previous in ("0", "1"))
            NO6.write_text("1\n")
            changed = True
            require(NO6.read_text().strip() == "1")
        changed = True
        run("ip", "link", "set", "dev", NET, "up")
        require(b"type managed" in [l.strip() for l in run("iw", "dev", NET, "info").splitlines()])
        wait_us_domain()
        radio = spawn("wpa_supplicant", "-qq", "-Dnl80211", "-i", NET, "-c", str(CONFIG))
        while not stopping:
            owned()
            require(radio.poll() is None)
            if CONFIG.exists() and (CONTROL / NET).is_socket():
                CONFIG.unlink()
            if associated():
                if not dhcp:
                    guard_ssh()
                    dhcp = spawn("busybox", "udhcpc", "-f", "-R", "-i", NET,
                                 "-o", "-O", "subnet", "-O", "lease", "-s", SELF)
                require(dhcp.poll() is None)
            elif dhcp:
                terminate(dhcp)
                dhcp = None
                clear_lease()
            time.sleep(1)
    finally:
        CONFIG.unlink(missing_ok=True)
        for process in (dhcp, radio):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                terminate(process)
        if changed:
            owned()
            try:
                clear_lease()
            finally:
                owned()
                run("ip", "link", "set", "dev", NET, "down")
                if previous == "0":
                    NO6.write_text("0\n")


def active():
    state = run("systemctl", "show", "--value", "-p", "ActiveState", UNIT).strip()
    require(state in (b"inactive", b"active", b"failed"))
    return state == b"active"


def stop():
    if active():
        require(INDEX.is_file())
        run("systemctl", "stop", UNIT, timeout=24)
    require(not active())
    CONFIG.unlink(missing_ok=True)
    INDEX.unlink(missing_ok=True)


def wait_for(check, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        require(active())
        owned()
        if check():
            return
        time.sleep(1)
    raise Refused


def ready():
    return associated() and len(mine()) == 1


def launch(profile):
    config = validate(profile)
    require(not active() and not INDEX.exists() and not CONFIG.exists())
    index = identity()
    require(any(dev == "usb0" for dev, _, _ in addresses()))
    try:
        with INDEX.open("x") as f:
            f.write(str(index))
        with CONFIG.open("xb") as f:
            f.write(config)
        run("systemd-run", "--unit=" + UNIT, "--quiet", "--collect",
            "--service-type=exec", "--property=StandardOutput=null",
            "--property=StandardError=null", "--property=UMask=0077",
            "--property=LimitCORE=0", "--property=KillMode=mixed",
            "--property=TimeoutStopSec=20s", "--property=RuntimeMaxSec=30min",
            SELF, "_serve", timeout=15)
        wait_for(ready, 60)
    except BaseException:
        stop()
        raise
    finally:
        CONFIG.unlink(missing_ok=True)


def reconnect():
    owned()
    require(active() and ready())
    require(ctl(b"DISCONNECT").strip() == b"OK")
    wait_for(lambda: not associated() and not mine(), 15)
    guard_ssh(install=True)
    require(ctl(b"RECONNECT").strip() == b"OK")
    wait_for(ready, 60)


def traffic(data):
    # The peer must be directly on the radio's IPv4 link.
    peer = ipaddress.IPv4Address(data.decode("ascii").strip())
    values = {}
    for direction, flag in (("tx", []), ("rx", ["-R"])):
        owned()
        require(active() and associated())
        local, = mine()
        net = local.network
        require(peer in net and peer not in (local.ip, net.network_address,
                                             net.broadcast_address))
        result = json.loads(run("iperf3", "-4", "-B", f"{local.ip}%{NET}",
                                "-c", str(peer), "-t", "4", "--connect-timeout",
                                "3000", "-J", *flag, timeout=15))
        require("error" not in result)
        received = result["end"]["sum_received"]
        for field in ("bytes", "bits_per_second"):
            n = received[field]
            require(type(n) in (float, int) and 0 < n < 2**53)
            values[direction + "_" + field] = int(n)
    return values


def status():
    result = {"active": active(), "associated": False, "ipv4": False}
    if result["active"]:
        owned()
        result["associated"] = associated()
        result["ipv4"] = len(mine()) == 1
        for field in ("rx_bytes", "tx_bytes", "rx_errors", "tx_errors"):
            result[field] = int((SYS / "statistics" / field).read_text())
    return result


def execute(action, stream):
    if action in ("launch", "traffic"):
        require(not stream.isatty())
        data = stream.read(512)
        require(0 < len(data) < 512)
    if action == "launch":
        launch(data)
    elif action == "stop":
        stop()
    elif action == "reconnect":
        reconnect()
    elif action == "traffic":
        return traffic(data)
    else:
        require(action == "status")
    return status()


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    require(len(sys.argv) == 2)
    action = sys.argv[1]
    if action == "--help":
        print("shiba-station launch|status|reconnect|traffic|stop")
        print("Use stdin for the decoded launch profile or the IPv4 traffic peer.")
        return
    runtime()
    if action == "_serve":
        serve()
    elif action in ("bound", "renew", "nak", "deconfig", "leasefail"):
        lease(action, os.environ)
    else:
        # A disconnected SSH caller must not strand a profile halfway
        # through service startup or interrupt a stop.
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        with (RUN / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = execute(action, sys.stdin.buffer)
        print(json.dumps(dict(ok=True, **result), sort_keys=True))


def entrypoint():
    try:
        main()
        return 0
    except (Exception, KeyboardInterrupt):
        print('{"ok": false}')
        return 1


if __name__ == "__main__":
    sys.exit(entrypoint())
