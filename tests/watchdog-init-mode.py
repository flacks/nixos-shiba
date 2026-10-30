"""Execute the actual mode guard and check its placement before old writers."""
from pathlib import Path
import re
import shlex
import subprocess

source = (Path(__file__).resolve().parents[1] / 'tools/ram-debug-init.sh').read_text()
match = re.search(r'watchdog_mode_allowed\(\) \{.*?\n\}', source, re.S)
assert match, 'watchdog mode guard is missing'
cases = []
for mode in ['', 'core78', 'core79', 'invalid']:
    for trial in ['mainline-ufs-read-only-71', 'mainline-ufs-bounded-write-73',
                  'mainline-ufs-block-write-75', 'invalid']:
        for pid in ['1', '2']:
            expected = mode == '' or (mode in ['core78', 'core79'] and trial == 'mainline-ufs-read-only-71' and pid == '1')
            command = match.group() + '\nwatchdog_mode_allowed ' + shlex.join([mode, trial, pid])
            r = subprocess.run(['/bin/sh', '-c', command], capture_output=True, text=True)
            assert r.returncode == (0 if expected else 1), (mode, trial, pid, r)
            cases.append((mode, trial, pid))
guard = source.index('if ! watchdog_mode_allowed "$watchdog_mode" "$trial" "$watchdog_init_pid"; then')
assert source.index('read -r watchdog_init_pid watchdog_init_stat </proc/self/stat') < guard
assert guard < source.index('if [ "$trial" = mainline-ufs-bounded-write-73 ]; then')
assert guard < source.index('if [ "$trial" = mainline-ufs-block-write-75 ]; then')
assert 'watchdog_begin /sys/class/watchdog/watchdog0 /dev/watchdog0 /run/watchdog "$uptime"' in source
assert 'watchdog_runtime_step "$uptime" || :' in source
step = re.search(r'watchdog_runtime_step\(\) \{.*?\n\}', source, re.S).group()
for mode, expected in [('', ''), ('core78', 'tick:900.00\n'),
                       ('core79', 'tick:900.00\nobserve:0\n'), ('invalid', '')]:
    stubs = 'watchdog_tick() { echo "tick:$1"; return 7; }\nwatchdog_observe_after_stop() { echo "observe:$#"; return 9; }\n'
    command = stubs+step+'\nwatchdog_mode='+shlex.quote(mode)+'\nwatchdog_runtime_step 900.00'
    r = subprocess.run(['/bin/sh', '-c', command], capture_output=True, text=True)
    assert r.stdout == expected and r.returncode == (0 if mode in ['core78', 'core79'] else 1), (mode, r)
print(f'actual init mode guard: {len(cases)} legacy/read-only/PID controls; guard precedes writers and PID1 loop owns watchdog calls')
