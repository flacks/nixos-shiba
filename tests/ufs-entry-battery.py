"""Exercise the real entry battery gate before any bootloader submission."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from shiba_ufs_live import LiveIO, ANDROID


class CaptureReached(Exception):
    pass


cases = [
    (9, 263, False), (10, 263, True), (49, 263, True),
    (50, 263, True), (100, 263, True),
    (10, 399, True), (10, 400, False),
]
for level, temperature, expected in cases:
    with tempfile.TemporaryDirectory(prefix='shiba-entry-battery-') as folder:
        calls = []
        def runner(argv, timeout, **kwargs):
            calls.append(argv)
            assert argv == ['adb', '-s', 'PUBLICSHIBA123', 'shell', '-T', 'dumpsys', 'battery']
            body = f'level: {level}\ntemperature: {temperature}\n'.encode()
            return subprocess.CompletedProcess(argv, 0, body, b'')
        io = LiveIO(Path(folder), {}, 'a' * 64, 'enter', None, runner=runner)
        io.android = lambda: ('PUBLICSHIBA123', ANDROID)
        def capture(minimum_remaining=0):
            assert minimum_remaining == 4000
            raise CaptureReached
        io.capture = capture
        try:
            io.enter()
        except CaptureReached:
            accepted = True
        except ValueError as error:
            assert str(error) == 'Battery/temperature entry gate failed'
            accepted = False
        else:
            raise AssertionError('Entry returned before the next capture gate')
        assert accepted is expected, (level, temperature, expected, accepted)
        assert len(calls) == 1, 'Battery test must never submit a reboot'
print(json.dumps(dict(accepted=True, cases=len(cases), scope='actual battery gate; modeled read response and next gate, no device effects')))
