"""Selector Image recipe and local artifact guards; no kernel or target execution."""
import argparse
import hashlib
import gzip
import os
import runpy
import shlex
import stat
import struct
import tempfile
import zlib
import json
from pathlib import Path
import re
import sys
sys.dont_write_bytecode = True


def require(value, message):
    if not value:
        raise ValueError(message)


def check_recipe(text):
    require(re.search(r'^  kernel-bootloader-control = bootloaderControlImage;$', text, re.M),
            'Separate checked selector Image export is absent')
    matched = re.search(r'^  bootloaderControlImage =\n(.*?)^    \}\);$', text, re.M | re.S)
    require(matched is not None, 'Separate checked selector Image recipe is absent')
    recipe = matched[1]
    require('watchdogKernelFrom inputs.linux-shiba-selector-control ./pkgs/kernel-bootloader-control/config false' in recipe,
            'Image must use the separate reviewed source, requested config and full install')
    require('bootloaderControlAuditFlags' in recipe and 'bootloaderControlAuditInstall' in recipe,
            'Image must retain the complete object and source audit')
    require(re.search(r'V=1 Image\n', recipe) and recipe.count('make -j$NIX_BUILD_CORES') == 2 and
            'bootloaderControlAuditObjects' in recipe,
            'Image and all 14 audit objects require separate make calls')
    require('./pkgs/kernel-bootloader-control/verify-profile.py' in recipe,
            'Image profile admission is absent')
    return {'separate_image_export': True, 'explicit_audit_objects': 14}


OBJECTS = (
    'drivers/ufs/core/ufshcd', 'drivers/scsi/sd', 'drivers/scsi/scsi_ioctl',
    'drivers/soc/samsung/shiba-ufs-handoff', 'drivers/soc/samsung/shiba-watchdog-core',
    'drivers/watchdog/s3c2410_wdt', 'drivers/soc/samsung/shiba-usb-handoff',
    'drivers/clk/samsung/clk-shiba-peric1', 'drivers/power/reset/reboot-mode',
    'drivers/power/reset/syscon-reboot-mode', 'drivers/firmware/psci/psci',
    'drivers/soc/samsung/exynos-pmu', 'drivers/soc/samsung/gs101-pmu',
    'drivers/power/reset/shiba-bootloader-selector-test',
)
SOURCES = (
    'drivers/power/reset/shiba-bootloader-selector-test.c',
    'drivers/power/reset/shiba-bootloader-selector-core.h',
    'drivers/power/reset/Kconfig', 'drivers/power/reset/Makefile',
    'drivers/soc/samsung/exynos-pmu.c', 'drivers/soc/samsung/gs101-pmu.c',
    'include/linux/soc/samsung/exynos-pmu.h', 'drivers/soc/samsung/shiba-usb-handoff.c',
)
RELEASE = b'7.3.0-rc7-shiba-bootloader-control1\n'
LINKED = {'shiba_selector_probe', 'shiba_selector_driver', 'shiba_selector_state',
          'exynos_get_pmu_regmap_by_phandle'}
UNLINKED = {'syscon_reboot_mode_probe', 'syscon_reboot_mode_write',
            'reboot_mode_register', 'nvmem_reboot_mode_probe'}


def check_output(output, kernel_source, validator):
    def bounded(path, limit):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_size <= limit, 'Output is not a bounded regular file')
            value = stream.read(limit + 1)
        require(len(value) <= limit, 'Output exceeds its bound')
        return value
    sha = lambda value: hashlib.sha256(value).hexdigest()
    config = bounded(output / 'config', 2 * 1024 * 1024)
    runpy.run_path(str(validator))['verify'](config.decode())
    require(bounded(output / 'kernelrelease', 256) == RELEASE, 'Checked selector release differs')
    image = bounded(output / 'Image', 128 * 1024 * 1024)
    require(len(image) >= 64 and image[56:60] == b'ARM\x64', 'ARM64 Image header differs')
    image_size, flags = struct.unpack_from('<QQ', image, 16)
    require(image_size >= 64 and flags & 1 == 0 and (flags >> 1) & 3 == 1,
            'Image must declare nonzero size and little-endian 4 KiB pages')
    require(image.count(b'IKCFG_ST') == image.count(b'IKCFG_ED') == 1, 'Embedded configuration markers differ')
    start, end = image.index(b'IKCFG_ST') + 8, image.index(b'IKCFG_ED')
    require(start < end, 'Embedded configuration order differs')
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        embedded = decoder.decompress(image[start:end], 2 * 1024 * 1024 + 1)
    except zlib.error as error:
        raise ValueError('Embedded configuration gzip differs') from error
    require(len(embedded) <= 2 * 1024 * 1024 and decoder.eof and not decoder.unconsumed_tail and
            not decoder.unused_data and embedded == config, 'Image and normalized configuration differ')
    def arm_elf(value, kind):
        require(len(value) >= 64 and value[:7] == b'\x7fELF\x02\x01\x01' and
                struct.unpack_from('<HH', value, 16) == (kind, 183), 'AArch64 ELF type differs')
    vmlinux = bounded(output / 'vmlinux', 512 * 1024 * 1024)
    arm_elf(vmlinux, 2)
    system_map = bounded(output / 'System.map', 32 * 1024 * 1024)
    symbols = {line.split()[-1] for line in system_map.decode().splitlines() if len(line.split()) == 3}
    require(LINKED <= symbols and not (UNLINKED & symbols), 'System.map selector or generic writer symbols differ')
    expected, objects, copied, compilers = set(), {}, {}, set()
    for stem in OBJECTS:
        object_name = stem + '.o'
        relative = Path(stem)
        command_name = str(relative.parent / ('.' + relative.name + '.o.cmd'))
        expected.update((object_name, command_name))
        value = bounded(output / 'audit' / object_name, 64 * 1024 * 1024)
        arm_elf(value, 1)
        command = bounded(output / 'audit' / command_name, 2 * 1024 * 1024)
        prefix = 'savedcmd_' + object_name + ' := '
        lines = [line[len(prefix):] for line in command.decode().splitlines() if line.startswith(prefix)]
        require(len(lines) == 1, 'Saved object compiler command differs')
        argv = shlex.split(lines[0])
        require(argv and argv[0].startswith('/nix/store/') and
                re.fullmatch(r'/nix/store/[a-z0-9]{32}-[^/]*ccache-links-wrapper[^/]*/bin/cc', argv[0]) and
                '-Werror' in argv and not any(item == '-Wno-error' or item.startswith('-Wno-error=') for item in argv) and
                '-c' in argv and '-o' in argv and
                argv[argv.index('-o') + 1] == object_name and argv[-1] == stem + '.c',
                'Audit requires an exact cached compiler, standalone -Werror and matching source/target')
        compilers.add(argv[0])
        objects[object_name] = {'sha256': sha(value), 'command_sha256': sha(command), 'elf_type': 1, 'machine': 183}
    require(len(compilers) == 1, 'Audit object compilers differ')
    for name in SOURCES:
        relative = 'sources/' + name
        expected.add(relative)
        value = bounded(output / 'audit' / relative, 4 * 1024 * 1024)
        original = bounded(kernel_source / name, 4 * 1024 * 1024)
        require(value == original, 'Audit source differs from the provided kernel input')
        copied[name] = sha(value)
    actual = set()
    for path in (output / 'audit').rglob('*'):
        require(not path.is_symlink(), 'Audit symlinks are refused')
        if path.is_file():
            actual.add(path.relative_to(output / 'audit').as_posix())
    require(actual - {'selector-image-profile.json'} == expected, 'Audit membership differs')
    return {'kernelrelease': RELEASE.decode().strip(), 'audit_objects': len(objects), 'copied_sources': len(copied),
            'compiler': next(iter(compilers)), 'objects': objects, 'source_sha256': copied,
            'output_sha256': {name: sha(value) for name, value in (
                ('Image', image), ('vmlinux', vmlinux), ('System.map', system_map), ('config', config))},
            'image_bytes': len(image), 'declared_image_size': image_size,
            'image_embedded_config_matches': True, 'system_map_selector_symbols': sorted(LINKED),
            'generic_mode_writer_symbols_absent': True, 'provided_source_bytes_match': True,
            'limits': 'File metadata and compiled artifacts only. No live driver, PMU, reset or cache-sandbox observation.'}


def model_checks(root):
    """Small synthetic output tree; this neither compiles nor models live hardware."""
    controls = 0
    with tempfile.TemporaryDirectory(prefix='selector-image-profile-') as temporary:
        temporary = Path(temporary)
        output, kernel = temporary / 'output', temporary / 'kernel'
        output.mkdir(); kernel.mkdir()
        config = (root / 'pkgs/kernel-bootloader-control/config').read_bytes()
        validator = root / 'pkgs/kernel-bootloader-control/verify-profile.py'
        def put(name, data):
            path = output / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return path
        def elf(kind):
            value = bytearray(64)
            value[:7] = b'\x7fELF\x02\x01\x01'
            struct.pack_into('<HHI', value, 16, kind, 183, 1)
            return bytes(value)
        header = bytearray(64)
        struct.pack_into('<Q', header, 16, 4096)
        struct.pack_into('<Q', header, 24, 2)
        header[56:60] = b'ARM\x64'
        image = bytes(header) + b'IKCFG_ST' + gzip.compress(config, mtime=0) + b'IKCFG_ED'
        put('Image', image); put('vmlinux', elf(2)); put('config', config); put('kernelrelease', RELEASE)
        system_map = ''.join('ffff000000000000 T ' + name + '\n' for name in sorted(LINKED)).encode()
        put('System.map', system_map)
        for stem in OBJECTS:
            put('audit/' + stem + '.o', elf(1))
            relative = Path(stem)
            command = ('savedcmd_' + stem + '.o := /nix/store/' + 'a' * 32 +
                       '-ccache-links-wrapper/bin/cc -Werror -c -o ' + stem + '.o ' + stem + '.c\n')
            put('audit/' + str(relative.parent / ('.' + relative.name + '.o.cmd')), command.encode())
        for name in SOURCES:
            data = ('Synthetic public source ' + name + '\n').encode()
            put('audit/sources/' + name, data)
            path = kernel / name
            path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
        value = check_output(output, kernel, validator)
        require(value['audit_objects'] == 14 and value['copied_sources'] == 8, 'Positive model counts differ')
        controls += 1
        def rejected(name, data):
            nonlocal controls
            path = output / name
            old = path.read_bytes()
            path.write_bytes(data)
            try:
                try: check_output(output, kernel, validator)
                except ValueError: controls += 1
                else: raise AssertionError('Malformed output admitted: ' + name)
            finally:
                path.write_bytes(old)
        rejected('kernelrelease', b'7.3.0-rc7-shiba-bootloader1\n')
        rejected('config', config.replace(b'CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST=y', b'# CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST is not set'))
        rejected('config', config + b'CONFIG_SYSCON_REBOOT_MODE=y\n')
        rejected('Image', image[:56] + b'BAD!' + image[60:])
        rejected('Image', bytes(header) + b'IKCFG_ST' + gzip.compress(config + b'# mismatch\n', mtime=0) + b'IKCFG_ED')
        rejected('Image', image + b'IKCFG_ST')
        rejected('vmlinux', elf(1))
        rejected('System.map', system_map + b'ffff000000000000 T syscon_reboot_mode_probe\n')
        rejected('System.map', b'ffff000000000000 T irrelevant\n')
        rejected('audit/' + OBJECTS[0] + '.o', elf(2))
        command_path = 'audit/drivers/ufs/core/.ufshcd.o.cmd'
        command = (output / command_path).read_bytes()
        rejected(command_path, command.replace(b' -Werror ', b' '))
        rejected(command_path, command.replace(b' -Werror ', b' -Werror -Wno-error '))
        rejected(command_path, command.replace(b' -Werror ', b' -Werror -Wno-error=unused-variable '))
        rejected(command_path, command.replace(b'ccache-links-wrapper', b'ordinary-gcc-wrapper'))
        rejected(command_path, command.replace(b'ufshcd.c', b'foreign.c'))
        rejected('audit/sources/' + SOURCES[0], b'changed source')
        extra = put('audit/extra', b'unexpected')
        try:
            try: check_output(output, kernel, validator)
            except ValueError: controls += 1
            else: raise AssertionError('Unexpected audit member admitted')
        finally: extra.unlink()
        path = output / 'kernelrelease'
        path.unlink(); path.symlink_to(kernel / 'missing')
        try:
            try: check_output(output, kernel, validator)
            except (ValueError, OSError): controls += 1
            else: raise AssertionError('Symlink output admitted')
        finally: path.unlink(); path.write_bytes(RELEASE)
    return controls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-check', type=Path)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--kernel-source', type=Path)
    parser.add_argument('--validator', type=Path)
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    require(sum((args.source_check is not None, args.self_test, args.output is not None)) == 1,
            'Choose exactly one check mode')
    report = {'kind': 'shiba-selector-image-profile-v1', 'passed': False,
              'kernel_builds': 0, 'device_actions': 0, 'kernel_booted': False}
    try:
        if args.source_check:
            report.update(check_recipe(args.source_check.read_text()))
            report['scope'] = 'Recipe source guard only; no Nix evaluation or realized Image checked'
        elif args.self_test:
            report['controls'] = model_checks(Path(__file__).resolve().parents[1])
            report['scope'] = 'Synthetic local metadata controls; no real Image, compiler or hardware'
        else:
            require(args.kernel_source is not None and args.validator is not None, 'Kernel source and validator are required')
            report.update(check_output(args.output, args.kernel_source, args.validator))
            report['scope'] = 'Local output bytes and provided source equality; no execution or live hardware'
        report['passed'] = True
    except (ValueError, OSError, AssertionError) as error:
        report['failure'] = str(error)
    report['test_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    if args.evidence:
        with args.evidence.open('x') as stream:
            json.dump(report, stream, indent=2, sort_keys=True); stream.write('\n')
    print(json.dumps(report, sort_keys=True))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
