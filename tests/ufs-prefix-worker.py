"""Actual supervisor sequencing, failures, replay and signal lifetime controls."""
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import tempfile
import time

normal_block = sys.argv[1:] == ["--normal-block"]
assert not sys.argv[1:] or normal_block
profile = "block" if normal_block else "prefix"
trial = "mainline-ufs-block-write-75" if normal_block else "mainline-ufs-bounded-write-73"
path = Path(os.environ.get("SHIBA_PREFIX_WORKER_SOURCE", str(Path(__file__).resolve().parents[1] / f"tools/ufs-{profile}-worker.sh")))
assert path.exists(), "Missing PID1-owned prefix restoration supervisor"
source = path.read_text()
busybox = os.environ.get("SHIBA_BACKUP_BUSYBOX")
results = []
for case in ("success", "before-fails", "transaction-fails", "after-fails", "signal"):
    with tempfile.TemporaryDirectory(prefix="shiba-prefix-worker-", dir=os.environ.get("SHIBA_BACKUP_TEST_TMPDIR")) as tmp:
        p = Path(tmp)
        (p / "run").mkdir()
        preflight = p / "preflight"
        preflight.write_text('''#!/bin/sh
printf '%s\\n' "$1" >>"$MODEL/calls"
if [ "$1" = before ] && [ "$CASE" = before-fails ]; then exit 1; fi
if [ "$1" = after ] && [ "$CASE" = after-fails ]; then exit 1; fi
printf 'SHIBA_UFS_PREFIX_HASH phase=%s fixture=1\\n' "$1"
''')
        producer = p / "producer"
        producer.write_text('''#!/bin/sh
printf 'transaction\\n' >>"$MODEL/calls"
touch "$MODEL/started"
if [ "$CASE" = signal ]; then
    while [ ! -e "$MODEL/release" ]; do sleep 0.01; done
fi
touch "$MODEL/restored"
printf '{"kind":"transaction","accepted":true}\\n'
if [ "$CASE" = transaction-fails ]; then exit 1; fi
''')
        producer.chmod(0o755)
        code = source.replace("export PATH=/bin", 'export PATH="$SHIBA_TEST_PATH"')
        for before, after in {"/run/": str(p / "run") + "/", "/dev/kmsg": str(p / "kmsg"), f"/libexec/ufs-{profile}-preflight.sh": str(preflight), f"/bin/shiba-ufs-{profile}": str(producer)}.items(): code = code.replace(before, after)
        bb = shlex.quote(busybox) if busybox else "command"
        code = code.replace('bb() { /bin/busybox "$@"; }', 'bb() { ' + bb + ' "$@"; }')
        shell = [busybox, "sh"] if busybox else ["sh"]
        env = {**os.environ, "SHIBA_TEST_PATH": os.environ["PATH"], "CASE": case, "MODEL": str(p), "SHIBA_DEBUG_TRIAL": trial}
        child = subprocess.Popen(shell + ["-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        if case == "signal":
            deadline = time.monotonic() + 3
            while not (p / "started").exists() and time.monotonic() < deadline: time.sleep(0.01)
            assert (p / "started").exists(), "producer did not start"
            child.send_signal(signal.SIGTERM)
            time.sleep(0.05)
            assert child.poll() is None and not (p / f"run/ufs-{profile}/result.json").exists(), "supervisor published completion before producer retirement"
            (p / "release").touch()
        stdout, stderr = child.communicate(timeout=5)
        result = json.loads((p / f"run/ufs-{profile}/result.json").read_text())
        calls = (p / "calls").read_text().splitlines()
        accepted = case in ("success", "signal")
        assert result["accepted"] is accepted and (child.returncode == 0) is accepted, (case, result, stdout, stderr)
        assert calls == (["before"] if case == "before-fails" else ["before", "transaction", "after"]), calls
        assert (p / "restored").exists() is (case != "before-fails")
        replay = subprocess.run(shell + ["-c", code], capture_output=True, text=True, env=env)
        assert replay.returncode != 0 and (p / "calls").read_text().splitlines() == calls
        results.append(dict(case=case, accepted=accepted, calls=calls, replay_rejected=True))
print(json.dumps(dict(cases=results, busybox=busybox, scope="actual supervisor with modeled external preflight/producer"), indent=2))
