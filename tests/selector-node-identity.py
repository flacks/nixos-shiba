#!/usr/bin/env python3
"""Compile actual driver identity functions against modeled, read-only OF APIs."""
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


def functions(source):
    # Mask comments and literals without moving source positions, then balance
    # the actual function bodies. No source statement is rewritten.
    mask = re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                  lambda match: ' ' * len(match[0]), source, flags=re.S)
    names = ('shiba_selector_exact_string', 'shiba_selector_exact_cell',
             'shiba_selector_exact_path', 'shiba_selector_identity')
    output = []
    for name in names:
        found = re.search(r'^static\s+(?:bool|int)\s+' + name + r'\(', mask, re.M)
        if found is None and name == 'shiba_selector_exact_path':
            continue  # The old implementation must reproduce the behavior RED.
        if found is None:
            raise ValueError('Missing actual identity function: ' + name)
        start = mask.index('{', found.start())
        depth = 1
        end = start + 1
        while depth and end < len(mask):
            depth += (mask[end] == '{') - (mask[end] == '}')
            end += 1
        if depth:
            raise ValueError('Unbalanced identity function')
        output.append(source[found.start():end])
    defines = re.findall(r'^#define SHIBA_SELECTOR_(?:PARENT|CHILD|COMPAT|OFFSET) .+$', source, re.M)
    if len(defines) != 4:
        raise ValueError('Actual fixed driver identity constants required')
    return '\n\n'.join(defines + output) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--linux-source', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--cc', default=os.environ.get('CC', 'cc'))
    parser.add_argument('--sanitize', action='store_true')
    parser.add_argument('--ndebug', action='store_true')
    args = parser.parse_args()
    driver = args.linux_source / 'drivers/power/reset/shiba-bootloader-selector-test.c'
    raw = driver.read_bytes()
    if not 1 <= len(raw) <= 131072:
        raise ValueError('Bounded actual driver source required')
    extracted = functions(raw.decode())
    fixture = Path(__file__).with_suffix('.c')
    flags = ['-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wno-sign-compare']
    if args.sanitize:
        flags += ['-fsanitize=undefined', '-fno-sanitize-recover=all']
    if args.ndebug:
        flags += ['-DNDEBUG']
    with tempfile.TemporaryDirectory(prefix='selector-node-identity-') as temporary:
        temporary = Path(temporary)
        header = temporary / 'selector-node-identity-under-test.h'
        header.write_text(extracted)
        binary = temporary / 'check'
        argv = shlex.split(args.cc) + flags + ['-I', str(temporary), str(fixture), '-o', str(binary)]
        compiled = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10) if compiled.returncode == 0 else None
        match = re.fullmatch(r'selector node identity: ([0-9]+) cases?, ([0-9]+) checks passed\n',
                             result.stdout if result else '')
        record = dict(kind='selector-node-identity-host-model-v1', machine=platform.machine(),
            driver_source=dict(path=str(driver), sha256=hashlib.sha256(raw).hexdigest()),
            source_files={str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in (Path(__file__), fixture)},
            actual_functions_sha256=hashlib.sha256(extracted.encode()).hexdigest(),
            compiler_argv=[value.replace(str(temporary), '<private-test>') for value in argv],
            compile=dict(returncode=compiled.returncode, stdout=compiled.stdout, stderr=compiled.stderr),
            run=None if result is None else dict(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr),
            cases=int(match[1]) if match else None, checks=int(match[2]) if match else None,
            accepted=bool(compiled.returncode == 0 and not compiled.stderr and result and
                          result.returncode == 0 and not result.stderr and match),
            limits='Actual C identity functions with modeled OF APIs and realistic leaf names; no live kernel, root, device, native ARM or selector I/O. Native kernel build and hardware remain separate.')
    fd = os.open(args.evidence, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(fd, 'w') as stream:
        json.dump(record, stream, indent=2, sort_keys=True)
        stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
    print(json.dumps({'accepted': record['accepted'], 'compile': record['compile'], 'run': record['run']}))
    return 0 if record['accepted'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
