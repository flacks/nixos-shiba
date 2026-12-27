#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise shiba-gauge.sh on fake sysfs, or verify a saved report offline."""
import argparse
from fractions import Fraction
from pathlib import Path
import re
import subprocess
import tempfile


def signed(word):
    return word if word < 32768 else word - 65536


def convert(rows, period):
    assert len(rows) == 9
    raw = {}
    for line in rows:
        assert re.fullmatch(r"[a-f0-9]{2}: [a-f0-9]{4}", line), line
        addr, value = line.split(": ")
        raw[int(addr, 16)] = int(value, 16)
    assert set(raw) == {0, 6, 8, 9, 10, 11, 0x21, 0x3c, 0x4d}
    assert raw[0x21] == 0x6200 and raw[0x3c] == period
    # The validated 5 mOhm shunt gives 312.5 uA per count. Match C
    # truncation toward zero for negative currents and temperatures.
    return dict(PRESENT=int(not (raw[0] & 8)), CAPACITY=raw[6] >> 8,
                TEMP=int(Fraction(signed(raw[8]) * 10, 256)),
                VOLTAGE_NOW=raw[9] * 625 // 8,
                CURRENT_NOW=int(Fraction(signed(raw[10]) * 625, 2)),
                CURRENT_AVG=int(Fraction(signed(raw[11]) * 625, 2)),
                CHARGE_COUNTER=signed(raw[0x4d]) * 1000 * (period // 0x1680))


def verify(report, registered=False):
    lines = report.splitlines()
    action = "retained" if registered else "removed"
    assert lines.pop() == f"client {action}, USB controller responsive"
    periods = {int(line[4:], 16) for line in lines if line.startswith("3c: ")}
    assert len(periods) == 1
    period = periods.pop()
    assert period in (0x1680, 0x2d00)
    checked = set()
    for n in range(1, 5):
        assert lines.pop(0) == f"sample {n}"
        before = convert(lines[:9], period)
        del lines[:9]
        assert lines.pop(0) == "DEVTYPE=power_supply"
        fields = {}
        while lines and lines[0].startswith("POWER_SUPPLY_"):
            key, value = lines.pop(0)[13:].split("=", 1)
            assert key not in fields or (key == "TYPE" and fields[key] == value)
            fields[key] = value
        after = convert(lines[:9], period)
        del lines[:9]
        assert fields.pop("NAME") == "shiba-battery"
        assert fields.pop("TYPE") == "Battery"
        assert fields.keys() == before.keys()
        values = {k: int(v) for k, v in fields.items()}
        assert values["PRESENT"] == 1 and 0 <= values["CAPACITY"] <= 100
        assert 2500000 <= values["VOLTAGE_NOW"] <= 4700000
        for key in before:
            if before[key] == after[key]:
                assert values[key] == before[key], (n, key, values[key], before[key])
                checked.add(key)
    assert not lines and checked == set(before), checked
    print("All seven battery properties matched stable register pairs.")


def simulate(root, mode):
    def file(relative, data):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)

    bus = "sys/bus/i2c/devices/i2c-20/"
    port = "sys/bus/i2c/devices/20-0025/"
    node = "sys/firmware/devicetree/base/"
    source = node + "hsi2c@10CB0000/max77759fg@36/"
    file(bus + "name", "zuma-hsi2c-adapter-only")
    adapter = root / node / "usi@10cb00c0/i2c@10cb0000"
    adapter.mkdir(parents=True)
    (root / bus / "of_node").symlink_to(adapter)
    file(source + "status", "disabled\0")
    file(source + "compatible", "maxim,max77759\0")
    file(port + "link", f"armed irq=93 enabled=1 threads=0 errors={int(mode == 'fault')} faulted=0\n")
    file(port + "status", "cc=0x13 power=0x0d detect=1 present=1\n")
    file(port + "data_path", "switch=0x09 role=0x0a\n")
    file("sys/class/net/usb0/carrier", "1")
    driver = root / "sys/bus/i2c/drivers/max17042"
    driver.mkdir(parents=True)
    client = root / "sys/bus/i2c/devices/20-0036"
    if mode == "occupied":
        client.mkdir()
    file("device/name", "shiba-max77759-ro")
    if mode != "unbound":
        (root / "device/driver").symlink_to(driver)
    raw = "00: 0082\n06: 5000\n08: 1900\n09: c800\n0a: fffd\n0b: 0003\n21: 6200\n3c: 1680\n4d: fffe\n"
    file("registers", raw)
    values = dict(PRESENT=1, CAPACITY=80, TEMP=250, VOLTAGE_NOW=4000000,
                  CURRENT_NOW=-937, CURRENT_AVG=937, CHARGE_COUNTER=-2000)
    for name, value in values.items():
        prop = "supply/" + name.lower()
        file(prop, str(value))
        (root / prop).chmod(0o444)
    if mode not in ("read-error", "registered-error"):
        file("supply/uevent", "DEVTYPE=power_supply\nPOWER_SUPPLY_NAME=shiba-battery\nPOWER_SUPPLY_TYPE=Battery\n" +
             "".join(f"POWER_SUPPLY_{k}={v}\n" for k, v in values.items()) + "POWER_SUPPLY_TYPE=Battery\n")
    (root / "supply/device").symlink_to(client)
    for path in ("sys/class/power_supply", "sys/kernel/debug/regmap/20-0036"):
        (root / path).mkdir(parents=True)

    registered = mode.startswith("registered")
    exists = registered and mode != "registered-missing"
    if exists:
        if mode == "registered-wrong":
            file("device/name", "another-gauge")
        (root / "device").rename(client)
        (root / "supply").rename(root / "sys/class/power_supply/shiba-battery")
        (root / "registers").rename(root / "sys/kernel/debug/regmap/20-0036/registers")

    script = (Path(__file__).resolve().parents[1] / "tools/shiba-gauge.sh").read_text()
    script = script.replace("/sys/", "./sys/").replace(
        '= ./sys/firmware/', '= "$PWD"/sys/firmware/')
    script = script.replace('> "$bus/new_device"', '''> "$bus/new_device"
mv device "$client"
mv supply "$supply"
mv registers "$regs"''').replace('> "$bus/delete_device"', '''> "$bus/delete_device"
    mv "$client" device
    mv "$supply" supply
    mv "$regs" registers''')
    command = ["sh", "-s", "--", "--registered"] if registered else ["sh", "-s"]
    proc = subprocess.run(command, cwd=root, input=script, text=True,
                          capture_output=True, timeout=10)
    assert (proc.returncode == 0) == (mode in ("normal", "registered")), (mode, proc.stderr)
    assert client.exists() == (exists or mode == "occupied")
    if registered or mode in ("occupied", "fault"):
        assert not (root / bus / "new_device").exists()
        assert not (root / bus / "delete_device").exists()
    else:
        assert (root / bus / "new_device").read_text() == "shiba-max77759-ro 0x36\n"
        assert (root / bus / "delete_device").read_text() == "0x36\n"
    if mode == "registered":
        verify(proc.stdout, registered=True)
        try:
            verify(proc.stdout)
        except AssertionError:
            pass
        else:
            raise AssertionError("accepted a retained client as temporary")
    if mode == "normal":
        verify(proc.stdout)
        double = proc.stdout.replace("3c: 1680", "3c: 2d00")
        verify(double.replace("CHARGE_COUNTER=-2000", "CHARGE_COUNTER=-4000"))
        mixed = proc.stdout.replace("3c: 1680", "3c: 2d00", 1)
        for invalid in (double, mixed, proc.stdout.replace("3c: 1680", "3c: 1234")):
            try:
                verify(invalid)
            except AssertionError:
                continue
            raise AssertionError("accepted wrong task period or charge conversion")
        for bad in ["CURRENT_NOW=-937", "21: 6200", "08: 1900", "sample 4"]:
            try:
                verify(proc.stdout.replace(bad, bad + "1"))
            except (AssertionError, ValueError):
                continue
            raise AssertionError(bad)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--registered", action="store_true")
    args = parser.parse_args()
    if args.report:
        verify(args.report.read_text(), args.registered)
    else:
        for case in ("normal", "occupied", "fault", "unbound", "read-error",
                     "registered", "registered-error", "registered-wrong", "registered-missing"):
            with tempfile.TemporaryDirectory() as tmp:
                simulate(Path(tmp), case)
        print("Gauge sampler passed nine registration and cleanup controls.")
