#!/usr/bin/env python3
"""Compile and execute only syscall-adapted helper C in a private test directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--cc', default=os.environ.get('CC', 'cc'))
    parser.add_argument('--sanitize', action='store_true')
    parser.add_argument('--ndebug', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    sources = ['tests/selector-control-helper.c', 'tests/selector-control-helper.py',
               'tools/shiba-selector-control.c']
    hashes = {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
              if (root / name).exists() else None for name in sources}
    with tempfile.TemporaryDirectory(prefix='shiba-selector-helper-') as temporary:
        binary = Path(temporary) / 'check'
        flags = [
            '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
            '-D_FORTIFY_SOURCE=3']
        if args.sanitize:
            flags += ['-fsanitize=undefined', '-fno-sanitize-recover=all']
        if args.ndebug:
            flags += ['-DNDEBUG']
        command = shlex.split(args.cc) + flags + [str(root / sources[0]), '-o', str(binary)]
        compiled = subprocess.run(command, capture_output=True, text=True, timeout=60)
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10) if compiled.returncode == 0 else None
        production_command = shlex.split(args.cc) + flags + [
            '-c', str(root / sources[2]), '-o', str(Path(temporary) / 'production.o')]
        production = subprocess.run(production_command, capture_output=True, text=True, timeout=60)
        match = re.fullmatch(r'selector helper: ([0-9]+) cases, ([0-9]+) checks passed\n',
                             result.stdout if result is not None else '')
        record = {'kind': 'selector-control-helper-host-model-v1', 'source_files': hashes,
                  'machine': platform.machine(),
                  'model_elf_sha256': hashlib.sha256(binary.read_bytes()).hexdigest() if binary.exists() else None,
                  'compiler_command': [part.replace(temporary, '<private-test>') for part in command],
                  'compile': {'returncode': compiled.returncode, 'stdout': compiled.stdout, 'stderr': compiled.stderr},
                  'production_compile_command': [part.replace(temporary, '<private-test>') for part in production_command],
                  'production_compile': {'returncode': production.returncode, 'stdout': production.stdout, 'stderr': production.stderr},
                  'run': None if result is None else {'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr},
                  'cases': int(match[1]) if match else None,
                  'checks': int(match[2]) if match else None,
                  'accepted': bool(match and result.returncode == 0 and not result.stderr and
                                   compiled.returncode == 0 and not compiled.stderr and
                                   production.returncode == 0 and not production.stderr),
                  'limits': 'Actual helper C with modeled sysfs and syscall boundaries; no device or live-kernel action.'}
    fd = os.open(args.evidence, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(fd, 'w') as stream:
        json.dump(record, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({'accepted': record['accepted'], 'run': record['run']}))
    return 0 if record['accepted'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
