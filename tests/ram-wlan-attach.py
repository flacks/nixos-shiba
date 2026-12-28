#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Challenge the RAM DHD checker with edits to a private serial capture."""

from functools import partial
from pathlib import Path
import runpy


checker = runpy.run_path(str(Path(__file__).with_name("ram-sleep.py")))


def regroup(lines, spans, steps):
    """Move complete WLAN restarts after the requested UFS checks."""
    changed = lines.copy()
    for begin, end in reversed(spans):
        del changed[begin:end]
    for step, (begin, end) in reversed(list(zip(steps, spans, strict=True))):
        marker = f"shiba-ram-init: ufs step={step} ".encode()
        pos = next(i for i, line in enumerate(changed) if line.startswith(marker)) + 1
        changed[pos:pos] = lines[begin:end]
    # Keep the reload sequence intact so a bad schedule cannot be rejected
    # just because its watchdog sequence numbers were moved out of order.
    ping = b"SHIBA_WDT_PING_WRITE "
    ordered = iter(line for line in lines if ping in line)
    return [next(ordered) if ping in line else line for line in changed]


def check(capture, installed_release=checker["INSTALLED_RELEASES"][0]):
    report = partial(checker["report"], installed_release=installed_release)
    result = report(capture)
    lines = capture.splitlines(keepends=True)
    # A complete capture also contains normal station activation on B.
    first, last = [i for i, line in enumerate(lines) if line.startswith(b"Linux version ")]
    spare = b"-shiba-ram-sleep15 " in lines[first]
    compare = b"-shiba-ram-sleep14 " in lines[first] or spare
    joined = b"-shiba-ram-sleep18 " in lines[first]
    depart = b"-shiba-ram-sleep17 " in lines[first] or joined
    interleave = b"-shiba-ram-sleep16 " in lines[first] or depart
    repeat = b"-shiba-ram-sleep13 " in lines[first] or interleave or compare
    cycles = 8 if repeat else 2
    if result.get("wlan_client_releases") != cycles or result.get("wlan_client_attaches") != cycles:
        raise ValueError("Wrong DHD attachment or release count")
    reloads = cycles if interleave else cycles - 1
    if result.get("wlan_reloads") != (reloads if repeat else None):
        raise ValueError("Wrong WLAN reload count")
    station = b"-shiba-ram-sleep12 " in lines[first] or repeat
    radio = b"-shiba-ram-sleep11 " in lines[first] or station
    for key, count in (("wlan_associations", cycles), ("wlan_disconnects", cycles),
                       ("wlan_udp_echoes", cycles * 8)):
        if result.get(key) != (count if station else None):
            raise ValueError(f"Unexpected {key} count")
    for key in ("wlan_firmware_cycles", "wlan_irq_cycles", "wlan_dma_drains"):
        if result.get(key) != (cycles if radio else None):
            raise ValueError(f"Unexpected {key} count")
    indices = [i for i in range(first, last) if lines[i].startswith(
        (b"shiba wlan: ", b"shiba-ram-init: attach cycle=", b"shiba-ram-init: radio cycle=",
         b"shiba-ram-init: station cycle=", b"shiba-ram-init: joined cycle="))
        or b"13120000.pcie: radio cycle=" in lines[i]]
    width = 7 + int(station) + int(depart) + int(joined)
    if len(indices) != cycles * width:
        raise ValueError("Wrong number of DHD events")

    def reject(modified):
        try:
            report(b"".join(modified))
        except ValueError:
            return
        raise AssertionError("Accepted an invalid DHD sequence")

    count = 0
    if joined:
        waits = [i for i in indices if lines[i].startswith(b"shiba-ram-init: joined ")]
        if len(waits) != cycles or result["wlan_join_wait_ms"] != [
                int(lines[i].split(b"wait_ms=")[1]) for i in waits]:
            raise ValueError("Wrong join wait measurements")
        for i in waits:
            reject(lines[:i] + [lines[i].split(b"wait_ms=")[0] + b"wait_ms=1001\n"] + lines[i+1:])
            count += 1
        traces = [i for i in indices if lines[i].startswith(b"shiba wlan: depart ")]
        for i, row in zip(traces, result["departures"], strict=True):
            for changes in (dict(joined_us=0), dict(joined_us=row["call_us"] + 1),
                            dict(timeout_us=row["ret_us"]), dict(event=0, status=4, reason=0)):
                fields = " ".join(f"{key}={value}" for key, value in (row | changes).items())
                reject(lines[:i] + [f"shiba wlan: depart {fields}\n".encode()] + lines[i+1:])
                count += 1
    elif "wlan_join_wait_ms" in result:
        raise ValueError("Unexpected join waits")
    if depart:
        rows = result["departures"]
        if ([row["cycle"] for row in rows] != list(range(1, cycles + 1)) or
                result["departure_timeouts"] != sum(bool(row["timeout_us"]) for row in rows) or
                result["departure_set_ssid_failures"] != sum(row["event"] == 0 and row["status"] != 0
                                                             for row in rows) or
                result["departure_firmware_events"] != sum(bool(row["fw_us"]) for row in rows)):
            raise ValueError("Wrong departure measurements")
        changed = lines.copy()
        before, after = (b"-sleep18 ", b"-sleep17 ") if joined else (b"-sleep17 ", b"-sleep16 ")
        changed[first] = changed[first].replace(before, after)
        reject(changed)
        count += 1
        for i in indices:
            if lines[i].startswith(b"shiba wlan: depart "):
                for bad in (lines[i].replace(b"bad=0", b"bad=1"),
                            lines[i].replace(b"rc=0", b"rc=-1"),
                            lines[i].replace(b"joined_us=", b"joined_us=-"),
                            lines[i].replace(b"status=", b"status=-"),
                            lines[i].rstrip() + b" unexpected\n",
                            lines[i] + b"shiba wlan: station timeout\n"):
                    reject(lines[:i] + [bad] + lines[i+1:])
                    count += 1
    elif "departures" in result:
        raise ValueError("Unexpected departure measurements")
    if compare:
        if (len(result["unix_samples"]) != 20 or len(result["tcp_samples"]) != 8 or
                len(result["task_freezer_ms"]) != 7 or result["wlan_pm_checks"]):
            raise ValueError("Wrong comparison workload")
        for i in range(first, last):
            line = lines[i]
            if line.startswith(b"shiba-ram-init: unix "):
                bad = line.replace(b"sendmsg=8192", b"sendmsg=8191")
            elif line.startswith(b"shiba-ram-init: tcp "):
                bad = line.replace(b"out_bytes=", b"out_bytes=0")
            elif line.startswith(b"shiba-ram-init: compare "):
                bad = line.split(b"elapsed_ms=")[0] + b"elapsed_ms=1000\n"
            elif line.startswith(b"shiba-ram-init: spare "):
                bad = line.replace(b"bad=0", b"bad=1")
            else:
                continue
            for changed in (b"", line * 2, bad):
                reject(lines[:i] + [changed] + lines[i+1:])
                count += 1
        for fault in (b"BUG: Bad page state\n", b"PM: suspend entry (s2idle)\n",
                      b"Kernel panic - not syncing\n"):
            reject(lines[:indices[0]] + [fault] + lines[indices[0]:])
            count += 1
    if spare:
        for fault in (b"PLL sample=0 control=0/1\n", b"PHY PLL split source=33 status=0/3\n",
                      b"PHY input split source=33 gate=4/7\n", b"restart PLL selector readback=3\n",
                      b"PLL source selection failed (-11)\n", b"PHY gate restore retry, previous result=0\n"):
            reject(lines[:indices[0]] + [fault] + lines[indices[0]:])
            count += 1
        snapshots = [i for i in range(first, last) if lines[i].startswith(b"shiba-ram-init: spare ")]
        if len(snapshots) != cycles + 2 or len(result["spare_samples"]) != len(snapshots):
            raise ValueError("Wrong spare sample count")

        def row(cycle, saved, checked, flush, objects):
            return (f"shiba-ram-init: spare cycle={cycle} saved={saved} checked={checked} "
                    f"flush={flush} objects={objects} bad=0\n").encode()

        baseline = lines.copy()
        for n, i in enumerate(snapshots):
            sample = result["spare_samples"][n]
            if sample["cycle"] != n or lines[i].rstrip() != row(**sample).rstrip():
                raise ValueError("Wrong spare sample")
            # Zero at startup and occasional plateaus are valid.
            k = n // 2
            baseline[i] = row(n, 4 * k, 3 * k, k, 2 * k)
        report(b"".join(baseline))
        i = snapshots[3]
        for bad in (row(3, 4, 5, 1, 2), row(3, 4, 3, 4, 4), row(3, 4, 3, 2, 1),
                    row(3, 3, 3, 1, 2), row(3, 4, 2, 1, 2), row(3, 4, 3, 0, 2),
                    row(3, 4, 3, 1, 1), row(2, 4, 3, 1, 2)):
            reject(baseline[:i] + [bad] + baseline[i+1:])
            count += 1
        i = snapshots[-1]
        reject(baseline[:i] + [row(9, 2**64, 15, 5, 10)] + baseline[i+1:])
        reject(baseline[:i] + [b"shiba spare: invalid object\n"] + baseline[i:])
        count += 2
        for no_flush in (False, True):
            stalled = lines.copy()
            for n, i in enumerate(snapshots):
                stalled[i] = row(n, n, n, 0 if no_flush else n, n if no_flush else len(snapshots))
            reject(stalled)
            count += 1
        changed = lines.copy()
        changed[first] = changed[first].replace(b"7.3.11-", b"7.3.0-rc7-")
        reject(changed)
        count += 1
    # A quiet endpoint and an acknowledged PME must both pass. Exercise
    # both paths even when the private capture only contains one of them.
    prefix = b"shiba-wlan-pcie: station endpoint PME acknowledged cycle="
    actual = sum(line.startswith(prefix) for line in lines[first:last])
    if result.get("wlan_pme_acks", 0) != actual:
        raise ValueError("Wrong endpoint PME count")
    if repeat:
        quiet = [line for line in lines[first:last] if not line.startswith(prefix)]
        clean = lines[:first] + quiet + lines[last:]
        if report(b"".join(clean)).get("wlan_pme_acks", 0):
            raise AssertionError("Unexpected PME on a quiet stop")
        acknowledged = clean.copy()
        stops = [i for i, line in enumerate(quiet, first)
                 if line.startswith(b"shiba-ram-init: station cycle=")]
        assert len(stops) == cycles
        for n, i in reversed(list(enumerate(stops, 1))):
            ack = prefix + str(n).encode() + b"\n"
            acknowledged.insert(i + 1, ack)
            for bad in (ack * 2, prefix + b"0\n", prefix + str(n % cycles + 1).encode() + b"\n",
                        ack.rstrip() + b" extra\n", ack.removeprefix(b"shiba-wlan-pcie: "),
                        ack.replace(b"acknowledged", b"check failed")):
                reject(clean[:i+1] + [bad] + clean[i+1:])
                count += 1
            # An acknowledgement before disconnect or after driver release
            # cannot establish which client owned the endpoint.
            for pos in (i, i + 2):
                reject(clean[:pos] + [ack] + clean[pos:])
                count += 1
        if report(b"".join(acknowledged)).get("wlan_pme_acks") != cycles:
            raise AssertionError("Lost a PME acknowledgement")
    else:
        i = next(i for i in indices if b"echoes=" in lines[i]) if station else indices[0]
        reject(lines[:i+1] + [prefix + b"1\n"] + lines[i+1:])
        count += 1
    for i in indices:
        line = lines[i]
        changes = [b"", line * 2, line + b"shiba wlan: starting firmware\n",
                   line + b"shiba wlan: activation complete\n",
                   line + b"shiba wlan: preflight IRQ or command readback failed\n"]
        if b"cycle=" in line:
            changes.append(line.replace(b"cycle=", b"cycle=1"))
            for name in (b"released", b"master", b"down", b"irq", b"drained", b"restored",
                         b"associated", b"disconnected"):
                if name + b"=" in line:
                    before, after = (b"0", b"1") if name == b"master" else (b"1", b"0")
                    changes.append(line.replace(name + b"=" + before, name + b"=" + after))
        if b"echoes=" in line:
            changes.append(line.replace(b"echoes=8", b"echoes=7"))
        if radio:
            changes += [line + b"shiba wlan: preflight bus attached\n",
                        line + b"WLAN pinned until reboot: idle=1 drained=0 reset=0\n",
                        line + b"DMA: fault\n"]
        if station and b"echoes=" in line:
            changes += [line + b"station stop failed stage=bridge-close error=-5\n",
                        line + b"shiba-wlan-pcie: station link stop failed stage=eq error=-5\n",
                        line + b"shiba-wlan-pcie: station runtime restore failed offset=4 changed=1\n",
                        line + b"shiba-wlan-pcie: station config verification failed bus=1 offset=4\n"]
        if repeat and b"echoes=" in line:
            changes += [line + b"shiba-wlan-pcie: station config failed stage=pme bus=1\n",
                        line + b"shiba-wlan-pcie: station config failed stage=dropped bus=1 offset=4c\n"]
        for changed in changes:
            reject(lines[:i] + [changed] + lines[i+1:])
            count += 1
    for i, j in zip(indices, indices[1:]):
        changed = lines.copy()
        changed[i], changed[j] = lines[j], lines[i]
        reject(changed)
        count += 1
    if radio:
        for i in indices[width - 1::width]:
            stopped = next(j for j in range(i - 1, first, -1) if b"MSI receiver stopped" in lines[j])
            # The host can report a clean drain only after receiver teardown.
            changed = lines.copy()
            changed[stopped], changed[i] = lines[i], lines[stopped]
            reject(changed)
            count += 1
    if repeat:
        starts = [i for i in range(first, last) if lines[i].startswith(b"shiba-ram-init: repeat cycle=")]
        assert len(starts) == cycles - 1
        spans = []
        for cycle, i in enumerate(starts, 2):
            # Both the ping and its live counter sample must precede each train.
            sample = next(k for k in range(i - 1, first, -1) if b"SHIBA_WDT_SAMPLE " in lines[k])
            ping = next(k for k in range(sample - 1, first, -1) if b"SHIBA_WDT_PING_WRITE " in lines[k])
            if interleave and cycle <= 4:
                idle = f"shiba-ram-init: wlan cycle={cycle} ".encode()
                end = next(k for k in range(i, last) if lines[k].startswith(idle))
                spans.append((ping, end + 1))
            for k in (i, sample, ping):
                reject(lines[:k] + lines[k+1:])
                count += 1
            reject(lines[:i] + [lines[i].replace(b"cycle=", b"cycle=9")] + lines[i+1:])
            count += 1
        # Whole cycles can never be silently lost or repeated.
        for begin, end in zip(starts, starts[1:] + [indices[-1] + 1]):
            reject(lines[:begin] + lines[end:])
            reject(lines[:begin] + lines[begin:end] + lines[begin:])
            count += 2
        if interleave:
            if (result["wlan_pm_checks"] != 5 or len(result["timer_ms"]) != 3 or
                    result["ufs_reads"] != 7 or "tcp_samples" in result or "spare_samples" in result):
                raise ValueError("Wrong interleaved station workload")
            marker = next(i for i in range(first, last)
                          if lines[i].rstrip() == b"shiba-ram-init: interleave")
            reject(lines[:marker] + lines[marker+1:])
            reject(lines[:marker+1] + lines[marker:])
            count += 2
            for token in (b"SHIBA_WDT_PING_WRITE ", b"SHIBA_WDT_SAMPLE "):
                k = next(i for i in range(marker + 1, indices[0]) if token in lines[i])
                reject(lines[:k] + lines[k+1:])
                count += 1
            # Cycles 2, 3, 4 follow steps 4, 5, 6. Challenge both boundaries,
            # swap two complete cycles and try profile 13's single final group.
            if report(b"".join(regroup(lines, spans, (4, 5, 6)))) != result:
                raise AssertionError("Unexpected measurement change after regrouping")
            for steps in ((3, 5, 6), (5, 5, 6), (4, 4, 6), (4, 6, 6),
                          (4, 5, 5), (5, 4, 6), (6, 6, 6)):
                reject(regroup(lines, spans, steps))
                count += 1
    reject(lines[:indices[-1]] + [lines[indices[width - 1]]] + lines[indices[-1]+1:])
    print(f"Rejected {count + 1} damaged DHD captures")


if __name__ == "__main__":
    args = checker["capture_parser"](__doc__).parse_args()
    check(args.capture.read_bytes(), args.installed_release)
