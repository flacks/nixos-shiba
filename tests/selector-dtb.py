"""Check the actual selector transformation using synthetic and pinned public DTBs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import types


ROOT = Path(__file__).resolve().parents[1]
OLD_SHA256 = 'fa7b1f40c9b2b1d33ee62822a34fa313306ea8d699ba3ec94f07cd41002284f3'
CHILD = '/system-controller@15460000/reboot-mode'
COMPATIBLE = b'google,shiba-bootloader-selector-test\0'
CHECKS = 0


def check(value, message):
    global CHECKS
    CHECKS += 1
    if not value:
        raise AssertionError(message)


def load(path, name):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


def fixture():
    """Small public synthetic tree; it contains no captured handset data."""
    strings = b'compatible\0reg\0marker\0'

    def node(name):
        raw = name.encode() + b'\0'
        return struct.pack('>I', 1) + raw + bytes(-len(raw) % 4)

    def prop(name, value):
        offset = strings.index(name.encode() + b'\0')
        return struct.pack('>3I', 3, len(value), offset) + value + bytes(-len(value) % 4)

    end = struct.pack('>I', 2)
    tree = (node('') + prop('compatible', b'google,zuma\0') +
            node('system-controller@15460000') +
            prop('compatible', b'samsung,gs101-pmu\0syscon\0') +
            prop('reg', struct.pack('>3I', 0, 0x15460000, 0x10000)) + end +
            node('unrelated') + prop('marker', b'synthetic\0preserve\xff') + end +
            end + struct.pack('>I', 9))
    offset = 56 + len(tree)
    return (struct.pack('>10I', 0xd00dfeed, offset + len(strings), 56, offset,
                        40, 17, 16, 0, len(strings), len(tree)) +
            bytes(16) + tree + strings)


def rewrite(old, start, stop, data, qualified, added_names=b''):
    header = qualified.inspect(old)['header'].copy()
    names = old[header[3]:] + added_names
    delta = len(data) - (stop - start)
    body = old[40:start] + data + old[stop:header[3]] + names
    header[1] = 40 + len(body)
    header[3] += delta
    header[8] = len(names)
    header[9] += delta
    return struct.pack('>10I', *header) + body


def property_change(blob, path, name, value, qualified, duplicate=False):
    parsed = qualified.inspect(blob)
    original = parsed['nodes'][path][name]
    offset = blob[parsed['header'][3]:].index(name.encode() + b'\0')
    old = (struct.pack('>3I', 3, len(original), offset) +
           original + bytes(-len(original) % 4))
    new = struct.pack('>3I', 3, len(value), offset) + value + bytes(-len(value) % 4)
    position = blob.index(old, 56, parsed['header'][3])
    check(blob.find(old, position + 1, parsed['header'][3]) == -1,
          'Test mutation must identify one actual property')
    return rewrite(blob, position, position if duplicate else position + len(old),
                   new, qualified)


def refused(call, message):
    global CHECKS
    CHECKS += 1
    try:
        call()
    except (ValueError, UnicodeError, struct.error):
        return
    raise AssertionError(message)


def preserved(generic, output, qualified):
    a, b = qualified.inspect(generic), qualified.inspect(output)
    old, new = b'syscon-reboot-mode\0', COMPATIBLE
    position = generic.index(old, 56, a['header'][3])
    check(output.index(new, 56, b['header'][3]) == position,
          'Compatible replacement moved preceding structure bytes')
    old_size, new_size = (len(old) + 3) & ~3, (len(new) + 3) & ~3
    check(generic[40:position - 12] == output[40:position - 12],
          'Bytes before the replaced property changed')
    check(generic[position - 12:position - 8] == output[position - 12:position - 8] and
          generic[position - 4:position] == output[position - 4:position],
          'Property token or name offset changed')
    check(generic[position + old_size:] == output[position + new_size:],
          'Bytes after the replaced property changed')
    delta = new_size - old_size
    check(all(b['header'][i] == value + (delta if i in (1, 3, 9) else 0)
              for i, value in enumerate(a['header'])), 'Unexpected header-word change')
    check(generic[a['header'][3]:] == output[b['header'][3]:],
          'Property-name string table changed')


def strict_controls(selector, qualified, generic, output):
    cases = [
        ('wrong offset', property_change(generic, CHILD, 'offset', struct.pack('>I', 0x814), qualified)),
        ('wrong mask', property_change(generic, CHILD, 'mask', struct.pack('>I', 0xff), qualified)),
        ('wrong value', property_change(generic, CHILD, 'mode-bootloader', struct.pack('>I', 1), qualified)),
        ('multi-cell offset', property_change(generic, CHILD, 'offset', bytes(8), qualified)),
        ('wrong root', property_change(generic, '/', 'compatible', b'google,other\0', qualified)),
        ('wrong PMU', property_change(generic, qualified.PMU, 'compatible', b'google,zuma-pmu\0', qualified)),
        ('wrong resource', property_change(generic, qualified.PMU, 'reg', struct.pack('>3I', 0, 0x15460000, 0x20000), qualified)),
        ('wrong generic compatible', property_change(generic, CHILD, 'compatible', b'example,other\0', qualified)),
        ('duplicate property', property_change(generic, CHILD, 'offset', struct.pack('>I', 0x810), qualified, duplicate=True)),
    ]
    parsed = qualified.inspect(generic)
    position = parsed['ends'][CHILD]
    name = b'mode-extra\0'
    prop = struct.pack('>3I', 3, 4, len(generic[parsed['header'][3]:])) + bytes(4)
    cases.append(('extra mode property', rewrite(generic, position, position, prop, qualified, name)))
    child = struct.pack('>I', 1) + b'extra\0\0\0' + struct.pack('>I', 2)
    cases.append(('nested child', rewrite(generic, position, position, child, qualified)))
    marker = struct.pack('>I', 1) + b'reboot-mode\0'
    begin = generic.index(marker, 56, position)
    cases.append(('duplicate child', rewrite(generic, position + 4, position + 4,
                                             generic[begin:position + 4], qualified)))
    for label, data in cases:
        refused(lambda data=data: selector._selector_mode(data), 'Admitted ' + label)
    refused(lambda: selector._selector_mode(output), 'Already-custom child was reapplied')
    for data in (generic[:-1], generic + b'\0', b'', bytes(56)):
        refused(lambda data=data: selector._selector_mode(data), 'Malformed DTB admitted')
    refused(lambda: selector.patch_bundle(fixture()), 'Unpinned synthetic bundle admitted')
    with tempfile.TemporaryDirectory(prefix='selector-dtb-source-') as directory:
        copied = Path(directory) / 'shiba_selector_dtb.py'
        copied.write_bytes((ROOT / 'tools/shiba_selector_dtb.py').read_bytes())
        dependency = Path(directory) / 'shiba_reboot_dtb.py'
        dependency.write_bytes((ROOT / 'tools/shiba_reboot_dtb.py').read_bytes() +
                               b'\nraise RuntimeError("Unpinned source must not execute")\n')
        changed = load(copied, 'changed_selector_dependency_test')
        refused(lambda: changed._selector_mode(generic), 'Changed qualified source executed')


def public_controls(selector, qualified, bundle_path, record):
    raw = bundle_path.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == qualified.BUNDLE_SHA256,
          'Public fixture does not match the accepted bundle')
    parts = qualified.split_bundle(raw)
    check(len(parts) == 4, 'Pinned public fixture does not contain four DTBs')
    generic = qualified.patch_bundle(raw)
    output = selector.patch_bundle(raw)
    outputs = qualified.split_bundle(output)
    check(len(outputs) == 4, 'Output does not contain four DTBs')
    for original, old, new in zip(parts, qualified.split_bundle(generic), outputs):
        before = qualified.inspect(original)['nodes']
        after = qualified.inspect(new)['nodes']
        expected = {'compatible': COMPATIBLE, 'offset': struct.pack('>I', 0x810),
                    'mask': struct.pack('>I', 0xffffffff),
                    'mode-bootloader': struct.pack('>I', 0xfc)}
        check(after[CHILD] == expected, 'A public selector child differs')
        check({k: v for k, v in after.items() if k != CHILD} == before,
              'A public DTB has unrelated semantic changes')
        preserved(old, new, qualified)
    for data in (raw[:-1], raw + b'\0', parts[0] * 3, raw + parts[0], output):
        refused(lambda data=data: selector.patch_bundle(data), 'Wrong public bundle admitted')
    with tempfile.TemporaryDirectory(prefix='selector-dtb-') as directory:
        target = Path(directory) / 'selector.dtb'
        argv = [sys.executable, '-I', '-B', str(ROOT / 'tools/shiba_selector_dtb.py'),
                str(bundle_path), '--output', str(target)]
        run = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        check(run.returncode == 0 and not run.stderr, 'Actual constructor CLI failed')
        check(target.read_bytes() == output, 'CLI bytes differ from library output')
        info = json.loads(run.stdout)
        check(info['dtbs'] == 4 and info['hardware_tested'] is False and
              info['sha256'] == hashlib.sha256(output).hexdigest(), 'CLI metadata differs')
        run = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        check(run.returncode != 0 and target.read_bytes() == output,
              'Exclusive output was overwritten')
    record.update(public_bundle_tested=True, public_bundle_sha256=hashlib.sha256(raw).hexdigest(),
                  output_sha256=hashlib.sha256(output).hexdigest(), output_bytes=len(output),
                  input_parts_sha256=[hashlib.sha256(x).hexdigest() for x in parts],
                  output_parts_sha256=[hashlib.sha256(x).hexdigest() for x in outputs])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--legacy-red', action='store_true')
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    old_path = ROOT / 'tools/shiba_reboot_dtb.py'
    new_path = ROOT / 'tools/shiba_selector_dtb.py'
    record = {'kind': 'shiba-selector-dtb-controls-v1', 'passed': False,
              'expected_red': args.legacy_red, 'public_bundle_tested': False,
              'device_actions': 0, 'kernel_builds': 0}
    try:
        check(hashlib.sha256(old_path.read_bytes()).hexdigest() == OLD_SHA256,
              'Qualified old constructor source changed')
        old = load(old_path, 'qualified_old_dtb_test')
        generic = old.add_bootloader_mode(fixture())
        if args.legacy_red:
            if args.bundle:
                raw = args.bundle.read_bytes()
                generic_parts = old.split_bundle(old.patch_bundle(raw))
                check(len(generic_parts) == 4, 'Legacy public bundle count differs')
                record['legacy_public_bundle_checked'] = True
                generic = generic_parts[0]
            actual = old.inspect(generic)['nodes'][CHILD]
            check(actual['compatible'] == COMPATIBLE,
                  'Actual old constructor emits generic compatible; custom selector is absent')
        else:
            selector = load(new_path, 'selector_dtb_test')
            output = selector._selector_mode(generic)
            before = old.inspect(generic)['nodes']
            after = old.inspect(output)['nodes']
            expected = dict(before[CHILD], compatible=COMPATIBLE)
            check(after[CHILD] == expected, 'Exact custom selector child differs')
            check({k: v for k, v in after.items() if k != CHILD} ==
                  {k: v for k, v in before.items() if k != CHILD},
                  'Unrelated DT semantics changed')
            preserved(generic, output, old)
            strict_controls(selector, old, generic, output)
            if args.bundle:
                public_controls(selector, old, args.bundle, record)
        record['passed'] = True
    except (AssertionError, OSError, ValueError, UnicodeError, struct.error) as error:
        record['failure'] = str(error)
    record['checks'] = CHECKS
    paths = [Path(__file__), old_path] + ([new_path] if new_path.is_file() else [])
    record['source_files'] = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                              for path in paths}
    if args.evidence:
        with args.evidence.open('x') as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
    print(json.dumps(record, sort_keys=True))
    return 0 if record['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
