"""Exercise the two-message display marker without a device."""

from pathlib import Path
import os
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "profiles/shiba-display-messages.sh"


def run(target):
    environment = {**os.environ, "SHIBA_DISPLAY_TTY": str(target)}
    started = time.monotonic()
    result = subprocess.run(
        [str(SCRIPT)], env=environment, capture_output=True, text=True, timeout=10
    )
    return result, time.monotonic() - started


def main():
    assert SCRIPT.is_file(), "The display marker script is missing"
    with tempfile.TemporaryDirectory(prefix="shiba-display-messages-") as directory:
        target = Path(directory) / "tty0"
        target.touch()
        result, elapsed = run(target)
        assert result.returncode == 0, result.stderr
        text = target.read_text()
        first = "SHIBA DISPLAY 1/2: early panel marker"
        second = "SHIBA DISPLAY 2/2: second marker before LUKS"
        assert text.count(first) == 1 and text.count(second) == 1, text
        assert text.index(first) < text.index(second)
        assert elapsed < 8, elapsed
        missing = Path(directory) / "absent"
        result, _ = run(missing)
        assert result.returncode == 0 and not missing.exists()
    print("PASS two distinct bounded display markers and absent-target no-op")


if __name__ == "__main__":
    main()
