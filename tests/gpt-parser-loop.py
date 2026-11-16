"""Adapt actual helper C syscalls only; never execute production main or a real loop."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--evidence', type=Path)
args = parser.parse_args()
if args.evidence and (args.evidence.exists() or args.evidence.is_symlink()):
    raise FileExistsError(args.evidence)
root = Path(__file__).resolve().parents[1]
source = root / 'tools/shiba-gpt-parser-loop.c'
test = root / 'tests/gpt-parser-loop.c'
emitter = root / 'tools/shiba_gpt_parser_cases.py'
generator = root / 'tools/shiba_gpt_fixtures.py'
compiler = shlex.split(os.environ.get('CC', 'cc'))
flags = ['-std=c11', '-O2', '-Wall', '-Wextra', '-Wformat=2', '-Werror']


def run(command, *, check=True):
    result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    if check and result.returncode:
        raise AssertionError({'argv': command, 'returncode': result.returncode,
                              'stdout': result.stdout, 'stderr': result.stderr})
    return result


def emit(program, output, *, check=True):
    return run([sys.executable, '-I', '-B', str(program), '--output', str(output)], check=check)


def load_generator(path):
    spec = importlib.util.spec_from_file_location('_loop_fixture_check', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mutations = (
    ('non-ram-parent', 'fs.f_type != TMPFS_MAGIC || os_mkdirat', 'false || os_mkdirat'),
    ('file-hardlinks', 'st->st_nlink == 1 && (st->st_mode', 'true && (st->st_mode'),
    ('readonly-flags', '#define LOOP_FLAGS (LO_FLAGS_READ_ONLY | LO_FLAGS_PARTSCAN | LO_FLAGS_AUTOCLEAR)',
     '#define LOOP_FLAGS (LO_FLAGS_PARTSCAN | LO_FLAGS_AUTOCLEAR)'),
    ('readonly-proof', 'readonly != 1', 'false'),
    ('logical-sector-proof', 'sector_size != 4096', 'false'),
    ('byte-geometry-proof', 'bytes != SYNTHETIC_IMAGE_BYTES', 'false'),
    ('partition-result', 'test->parts[number - 1].start != start ||', 'false ||'),
    ('foreign-detach', 'if (!backing_matches(s) || os_ioctl(s->loop, LOOP_CLR_FD, NULL) ||',
     'if (false || os_ioctl(s->loop, LOOP_CLR_FD, NULL) ||'),
    ('stale-partitions', 'scan_partitions(s, NULL, NULL) || close_fd(&observer)',
     'false || close_fd(&observer)'),
    ('cooperative-cancel', 'return !interrupted && os_clock_gettime', 'return true && os_clock_gettime'),
    ('unknown-json', 'if (s.uncertain)\n        goto unknown;', 'if (false)\n        goto unknown;'),
    ('loop-major', 'major(st->st_rdev) == 7 && minor(st->st_rdev) == index',
     'true && minor(st->st_rdev) == index'),
    ('device-output', 'static bool output_stream(int fd)\n{',
     'static bool output_stream(int fd)\n{\n    return true;'),
    ('control-before-open', '!control_metadata(&before))', 'false)'),
    ('loop-before-open', '!loop_metadata(&before, s->index))', 'false)'),
    ('observer-before-open', '!loop_metadata(&before, s->index) || !same_identity(&before, &s->loop_id))',
     'false)'),
    ('control-after-open', '!same_identity(&before, &st))', 'false)'),
    ('loop-after-open', '!same_identity(&before, &s->loop_id))\n        return -1;',
     'false)\n        return -1;'),
    ('observer-after-open', '!same_identity(&st, &before) || !same_identity(&st, &s->loop_id))',
     'false)'),
)

with tempfile.TemporaryDirectory(prefix='shiba-gpt-loop-boundaries-') as temporary:
    temporary = Path(temporary)
    header = temporary / 'shiba-gpt-parser-cases.h'
    emitted = emit(emitter, header)
    manifest = json.loads(emitted.stdout)
    assert len(manifest['cases']) == 6, 'Emitter must bind the six fixed synthetic images'
    assert manifest['generator_sha256'] == hashlib.sha256(generator.read_bytes()).hexdigest()
    assert manifest['header_sha256'] == hashlib.sha256(header.read_bytes()).hexdigest()
    assert manifest['logical_bytes_total'] == 6291456
    assert manifest['sparse_pwrite_bytes_total'] == 248832
    text = header.read_text()
    arrays = {name: bytes(int(byte, 16) for byte in re.findall(r'0x([0-9a-f]{2})', data))
              for name, data in re.findall(
                  r'static const unsigned char (synthetic_bytes_\d+)\[\] = \{(.*?)\};', text, re.S)}
    fixtures = load_generator(generator)
    for index, case in enumerate(manifest['cases']):
        body = re.search(rf'synthetic_spans_{index}\[\] = \{{(.*?)\}};', text, re.S).group(1)
        spans = re.findall(r'\{(\d+)U,(\d+)U,(synthetic_bytes_\d+)\}', body)
        assert len(spans) == 5
        image = bytearray(1048576)
        for start, length, name in spans:
            assert len(arrays[name]) == int(length)
            image[int(start):int(start) + int(length)] = arrays[name]
        assert hashlib.sha256(image).hexdigest() == case['image_sha256']
        assert image == fixtures.make_fixture(damage=case['name']).image
        if case['name'] == 'both-bad-headers':
            assert case['partitions'] == []
        else:
            assert len(case['partitions']) == 35
            assert case['partitions'][-1] == {'number': 35, 'start': 832, 'size': 1112}
    # Same exclusive output and a dangling symlink are both refused without replacement.
    before = header.read_bytes()
    assert emit(emitter, header, check=False).returncode != 0
    assert header.read_bytes() == before
    link = temporary / 'dangling-header'
    link.symlink_to('absent-header-target')
    assert emit(emitter, link, check=False).returncode != 0
    assert link.is_symlink() and not (temporary / 'absent-header-target').exists()
    emitter_controls = []
    for name, changed_emitter, changed_generator, refusal in (
        ('source-pin', None, generator.read_text() + '\n', 'generator source pin mismatch'),
        ('omitted-data', emitter.read_text().replace('(0, 512)', '(0, 511)', 1), None,
         'Omitted synthetic bytes'),
        ('full-image-pin', emitter.read_text().replace(
            'a2cd04f568c93e6935223b913b1844065aae85ea2e20a76442549bce793da639', '0' * 64, 1),
         None, 'full-image pin mismatch'),
    ):
        directory = temporary / name
        directory.mkdir()
        program = directory / emitter.name
        program.write_text(changed_emitter if changed_emitter is not None else emitter.read_text())
        (directory / generator.name).write_text(changed_generator if changed_generator is not None else generator.read_text())
        output = directory / 'cases.h'
        refused = emit(program, output, check=False)
        assert refused.returncode != 0 and refusal in refused.stderr and not output.exists(), name
        emitter_controls.append(name)
    binary = temporary / 'adapted-boundaries'
    adapted_command = compiler + flags + ['-fsanitize=undefined', '-fno-sanitize-recover=all',
                                        '-I', str(temporary), str(test), '-o', str(binary)]
    run(adapted_command)
    green = run([str(binary)])
    assert green.stderr == '', green.stderr
    # Compile the genuine entrypoint too, but do not execute it on any architecture.
    production_binary = temporary / 'production-never-executed'
    production_command = compiler + flags + ['-U_FORTIFY_SOURCE', '-D_FORTIFY_SOURCE=3',
                                            '-I', str(temporary), str(source),
                                            '-o', str(production_binary)]
    run(production_command)
    rejected = []
    original = source.read_text()
    for name, old, new in mutations:
        assert original.count(old) == 1, (name, 'mutation must bind one actual source boundary')
        directory = temporary / ('mutation-' + name)
        (directory / 'tools').mkdir(parents=True)
        (directory / 'tests').mkdir()
        (directory / 'tools' / source.name).write_text(original.replace(old, new, 1))
        copied_test = directory / 'tests' / test.name
        shutil.copyfile(test, copied_test)
        mutant = directory / 'control'
        run(compiler + flags + ['-I', str(temporary), str(copied_test), '-o', str(mutant)])
        red = run([str(mutant)], check=False)
        assert red.returncode != 0 and 'FAIL:' in red.stderr, (name, red.stdout, red.stderr)
        rejected.append({'name': name, 'returncode': red.returncode,
                         'assertion': red.stderr.strip().splitlines()[-1]})
    evidence = {
        'kind': 'shiba-gpt-parser-loop-adapted-C-check', 'schema': 1,
        'platform': platform.machine(), 'uid': os.getuid(),
        'sources': {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in (source, test, Path(__file__).resolve(), emitter, generator)},
        'compiler_argv': adapted_command, 'adapted_binary_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(),
        'production_compiler_argv': production_command,
        'production_compile_only_sha256': hashlib.sha256(production_binary.read_bytes()).hexdigest(),
        'adapted_result': green.stdout.strip(), 'emitter_manifest': manifest,
        'emitter_negative_controls': ['exclusive-existing-output', 'exclusive-dangling-symlink'] + emitter_controls,
        'unsafe_actual_C_controls': rejected,
        'limits': 'Host/native CPU execution of actual C through wholly modeled syscall boundaries. '
                  'No real loop, mount, namespace, ARM emulation or production entrypoint execution. '
                  'Modeled ioctl completion/partition publication/retirement is not kernel or phone acceptance.',
    }
    if args.evidence:
        with args.evidence.open('x') as stream:
            json.dump(evidence, stream, indent=2, sort_keys=True)
            stream.write('\n')
    print(green.stdout.strip())
    print(f"6 full-image emitter roundtrips; 5 emitter refusal controls; {len(rejected)} unsafe actual-C RED controls rejected")
