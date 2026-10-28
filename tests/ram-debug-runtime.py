"""A blocked outbound probe must not block the real debug supervisor."""
from pathlib import Path
import os
import signal
import subprocess
import tempfile

root = Path(__file__).parents[1]
helper = root / "tools/ram-debug-runtime.sh"
assert helper.exists(), "No independent RAM debug probe supervisor exists"
with tempfile.TemporaryDirectory(prefix="shiba-debug-runtime-") as tmp:
    tmp = Path(tmp)
    # Only the packet-command boundary is replaced. It deliberately never
    # returns, even when its nominal timeout is reached.
    script = r'''
        . "$1"
        trial=test
        netif=usb0
        log=$2
        debug_run=$3
        emit() { printf '%s\n' "$*" >>"$log"; }
        bb() {
            if [ "$1" = timeout ]; then
                printf 'blocked\n' >>"$log"
                sleep 30
            else
                command "$@"
            fi
        }
        start_host_probe
        for count in 1 2 3; do
            emit "heartbeat=$count"
            sleep .05
        done
        emit supervisor-complete
    '''
    proc = subprocess.Popen(["sh", "-c", script, "test", str(helper), str(tmp / "log"), str(tmp)],
                            start_new_session=True, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE)
    try:
        proc.wait(timeout=2)
        assert proc.returncode == 0
        log = (tmp / "log").read_text()
        assert "blocked" in log, log
        assert all(f"heartbeat={n}" in log for n in (1, 2, 3)), log
        assert "supervisor-complete" in log, log
        assert "phase=begin" in log and "phase=end" not in log, log
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=2)
        proc.stderr.close()
print("Blocked probe leaves three supervisor heartbeats runnable; no target/kernel proof")
