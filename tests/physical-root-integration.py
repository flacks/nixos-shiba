"""Evaluate the actual Shiba profile and exercise conditional Mobile hooks.

The supplied Mobile source must already have the complete patch stack applied.
These controls evaluate derivations but never realize ARM products.
"""

from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence', type=Path)
    parser.add_argument('--mobile-source', type=Path, required=True)
    parser.add_argument('--ram-source', type=Path, required=True)
    parser.add_argument('--dtb', type=Path, required=True)
    parser.add_argument('--authorized-key', type=Path, required=True)
    parser.add_argument('--ruby', type=Path, required=True)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    canonical = Path.home() / 'Sources/nixos-shiba'
    args.evidence.mkdir(mode=0o700)
    records = []

    def run(name, command):
        result = subprocess.run(['rtk', 'proxy', *map(str, command)], cwd=repo,
            capture_output=True, text=True, timeout=180,
            env={**os.environ, 'GEM_HOME': '', 'GEM_PATH': ''})
        record = dict(name=name, command=list(map(str, command)), exit=result.returncode,
                      stdout=result.stdout, stderr=result.stderr)
        records.append(record)
        with (args.evidence / (name + '.json')).open('x') as output:
            json.dump(record, output, indent=2)
            output.write('\n')
        if result.returncode:
            raise RuntimeError(name + ': ' + result.stderr[-4000:])
        return result.stdout

    def evaluate(name, expression):
        return json.loads(run(name, ['nix', 'eval', '--offline', '--impure', '--json',
            '--option', 'allow-import-from-derivation', 'false', '--expr', expression]))

    def profile(name, configuration='{ }', **values):
        extra = ' '.join(f'{key}={value};' for key, value in values.items())
        return evaluate('profile-' + name, f'''import {repo}/tests/mobile-physical-root.nix {{
          inputs=(builtins.getFlake "{canonical}").inputs; repository={repo};
          mobileSource={args.mobile_source.resolve()}; dtb={args.dtb.resolve()};
          authorizedKey={args.authorized_key.resolve()}; configuration={configuration}; {extra}
        }}''')

    valid = profile('valid', includeProducts='true')
    assert valid['enabled'] and not valid['ramRoot'] and not valid['discards'] and not valid['failures']
    assert valid['source'] == '/dev/disk/by-partlabel/nixos-root'
    assert valid['policy'] == dict(enabled=True, layoutDigest='a' * 64, helperSeconds=15,
                                  kernelRelease='7.3.0-rc7-shiba-mobile-root1')
    assert any(path.endswith('/shiba-physical-root-task.rb') for path in valid['tasks'])
    assert not any(path.endswith('/ram-root-task.rb') for path in valid['tasks'])
    invalid = {
      'ram-enabled': ('mobile.boot.stage-1.ramRoot.enable=lib.mkOverride 0 true;', 'RAM delivery disabled'),
      'wrong-source': ('boot.initrd.luks.devices.mobile-root.device=lib.mkOverride 0 "/unbound";', 'without discards'),
      'discards': ('boot.initrd.luks.devices.mobile-root.allowDiscards=lib.mkOverride 0 true;', 'without discards'),
      'unowned-ssh': ('mobile.boot.stage-1.ssh.retireWithCgroup=lib.mkOverride 0 false;', 'owned session retirement'),
      'automatic-key': ('mobile.boot.stage-1.luks.unlockProviders.mobile-root.command=[ "/no-auto" ];', 'qualified hardware unlock provider'),
      'no-watchdog': ('mobile.boot.stage-1.shibaWatchdog.enable=lib.mkOverride 0 false;', 'PID 1 watchdog handoff'),
      'no-digest': ('mobile.boot.stage-1.shibaPhysicalRoot.layoutDigest=lib.mkOverride 0 null;', 'reviewed GPT layout digest'),
      'automatic-resize': ('fileSystems."/".autoResize=lib.mkOverride 0 true;', 'without automatic formatting or resizing'),
      'automatic-format': ('fileSystems."/".autoFormat=lib.mkOverride 0 true;', 'without automatic formatting or resizing'),
      'gui': ('mobile.boot.stage-1.gui.enable=lib.mkOverride 0 true;', 'headless SSH unlock'),
    }
    for name, (settings, message) in invalid.items():
        value = profile(name, '({ lib, ... }: { ' + settings + ' })')
        assert any(message in failure for failure in value['failures']), (name, value['failures'])

    identities = evaluate('existing-identities', f'''
      let inputs=(builtins.getFlake "{canonical}").inputs;
          old=import {canonical}/packages.nix {{ inherit inputs; }};
          new=import {repo}/packages.nix {{ inherit inputs; }};
          ids=p: builtins.mapAttrs (_: v: {{ drv=v.drvPath; out=v.outPath; }}) p;
          system=repository: let e=import (repository+"/nix/evaluate-shiba.nix") {{
            inherit inputs; authorizedKeys=[(builtins.readFile {args.authorized_key.resolve()})];
            mobileSource={args.ram_source.resolve()};
            dtb={args.dtb.resolve()};
          }}; c=e.config; in {{ kernel=c.mobile.boot.stage-1.kernel.package.drvPath;
            system=c.system.build.toplevel.drvPath; initrd=c.system.build.initialRamdisk.drvPath;
            root=c.mobile.outputs.generatedFilesystems.rootfs.drvPath; }};
      in {{ old=ids old; new=ids new; oldRam=system {canonical}; newRam=system {repo}; }}
    ''')
    assert set(identities['new']) - set(identities['old']) == {'mobile-physical-root-source'}
    assert all(identities['new'][name] == value for name, value in identities['old'].items())
    assert identities['oldRam'] == identities['newRam'], 'Qualified RAM product identities changed'
    assert valid['kernel'] == identities['new']['kernel-root-mobile']['drv']
    for mode in ['valid', 'refused', 'disabled']:
        run('hooks-' + mode, [args.ruby, repo / 'tests/physical-root-hooks.rb', args.mobile_source, mode])
    run('legacy-headless-luks', [args.ruby, '-r', args.mobile_source / 'boot/init/lib/shiba_watchdog.rb',
        repo / 'tests/mobile-headless-luks.rb', args.mobile_source])
    run('legacy-switch-root', [args.ruby, repo / 'tests/mobile-device-switch-root.rb',
        args.mobile_source / 'boot/init/tasks/switch_root.rb'])
    summary = dict(accepted=True, controls=len(records), physical=valid, existing_ram=identities['newRam'],
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        scope='Host source/module/derivation evaluation; no ARM realization or physical device operation.')
    with (args.evidence / 'summary.json').open('x') as output:
        json.dump(summary, output, indent=2)
        output.write('\n')
    print(json.dumps(dict(accepted=True, controls=len(records), existing_ram_unchanged=True)))


if __name__ == '__main__':
    main()
