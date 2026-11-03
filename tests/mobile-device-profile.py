"""Reconstruct the Mobile patch and exercise real Ruby/module/evaluator boundaries.

This performs evaluation only. ARM products are never realized locally.
Pass the qualified stock DTB and an authorized public-key file explicitly.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess


NIXPKGS = Path('/nix/store/q2n6j7zr3dj0487amp5r11rail9bcmgn-source')
BASE = Path('/nix/store/v9y22pldn3cndv29zcb1s7683p49ml5h-mobile-nixos-shiba-static-network')
CANONICAL = Path('/home/jean/Sources/nixos-shiba')
BASELINE_REVISION = 'b4100e1d065fd40d8799aae29b56718aec08a03b'
RUBY = '/nix/store/x5y7r23d2j2g0rq7dqfvka9zqc3qfhz8-ruby-3.3.10/bin/ruby'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence', type=Path, help='Fresh directory to retain reconstruction and results')
    parser.add_argument('--dtb', required=True, type=Path)
    parser.add_argument('--authorized-key', required=True, type=Path)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    args.evidence.mkdir(mode=0o700)
    evidence = args.evidence.resolve()
    records = []

    def run(name, command, *, cwd=None):
        result = subprocess.run(['rtk', 'proxy', *command], cwd=cwd, capture_output=True,
                                text=True, timeout=180, env={**os.environ, 'GEM_HOME': '', 'GEM_PATH': ''})
        record = dict(name=name, command=command, exit=result.returncode,
                      stdout=result.stdout, stderr=result.stderr)
        records.append(record)
        (evidence / (name + '.json')).write_text(json.dumps(record, indent=2) + '\n')
        if result.returncode:
            raise RuntimeError(name + ': ' + result.stderr[-6000:])
        return result.stdout

    def evaluate(name, expression):
        return json.loads(run(name, ['nix', 'eval', '--offline', '--impure', '--json',
                                    '--option', 'allow-import-from-derivation', 'false', '--expr', expression]))

    source = evidence / 'source'
    shutil.copytree(BASE, source, symlinks=True)
    for root, dirs, files in os.walk(source):
        Path(root).chmod(0o700)
        for name in files:
            path = Path(root) / name
            if not path.is_symlink():
                path.chmod(path.stat().st_mode | 0o200)
    patch = repo / 'patches/mobile-device-controls.patch'
    run('reconstruction', ['patch', '--batch', '--forward', '--fuzz=0', '-p1', '-i', str(patch)], cwd=source)
    run('gadget', [RUBY, '--disable-gems', str(repo / 'tests/mobile-device-gadget.rb'), str(source)])
    old_events = run('legacy-gadget-base', [RUBY, '--disable-gems', str(repo / 'tests/mobile-device-gadget.rb'), str(BASE), 'legacy'])
    new_events = run('legacy-gadget-candidate', [RUBY, '--disable-gems', str(repo / 'tests/mobile-device-gadget.rb'), str(source), 'legacy'])
    assert old_events == new_events, 'Legacy gadget behavior changed'
    run('ssh-owner', [RUBY, '--disable-gems', str(repo / 'tests/mobile-device-ssh.rb'),
                      str(source / 'modules/stage-1/tasks/dropbear-sshd-task.rb')])
    run('switch-root', [RUBY, '--disable-gems', str(repo / 'tests/mobile-device-switch-root.rb'),
                       str(source / 'boot/init/tasks/switch_root.rb')])
    run('native-controller-timeout', ['python3', '-B', str(repo / 'tests/mobile-device-ssh-timeout.py')])
    run('raw-kernel-interface', ['python3', '-B', str(repo / 'tests/mobile-kernel-interface.py')])
    k = evaluate('kernel-requirements', f'import {repo}/tests/mobile-device-kernel.nix {{ nixpkgs = {NIXPKGS}; repository = {CANONICAL}; mobileSource = {source}; }}')
    assert k['hasOption'] and not k['valid']['failures'] and k['valid']['requirements'] > 0
    assert k['legacy']['requirements'] == 0 and k['legacy']['failures']
    assert any('BLK_DEV_BSG' in x for x in k['incompatible']['failures'])
    u = evaluate('usb-options', f'import {repo}/tests/mobile-device-usb.nix {{ nixpkgs = {NIXPKGS}; mobileSource = {source}; }}')
    assert u['hasOptions'] and not u['valid']['failures']
    assert all(u[x]['failures'] for x in ['halfPair', 'equalPair', 'wrongFunction'])
    assert not u['invalidControllerAccepted'] and not u['bindDescriptorAccepted']
    for scoped in [False, True]:
        ssh = evaluate('ssh-module-' + str(scoped).lower(), f'''
          import {repo}/tests/mobile-device-ssh.nix {{ nixpkgs={NIXPKGS}; mobileSource={source};
            retireWithCgroup={'true' if scoped else 'false'}; }}''')
        assert ssh['bootConfig']['ssh']['retireWithCgroup'] == scoped
        marker = '"$$" > /sys/fs/cgroup/mobile-stage1-ssh/cgroup.procs'
        script = ssh['startScript']
        if scoped:
            assert ssh['specialFileSystems']['/sys/fs/cgroup']['fsType'] == 'cgroup2'
            assert script.index(marker) < script.index('exec dropbear')
        else:
            assert '/sys/fs/cgroup' not in ssh['specialFileSystems'] and marker not in script
    packages = evaluate('package-identities', f'''
      let inputs = (builtins.getFlake "{CANONICAL}").inputs;
          old = (builtins.getFlake "git+file://{CANONICAL}?rev={BASELINE_REVISION}").packages.aarch64-linux;
          new = import {repo}/packages.nix {{ inherit inputs; }};
          ids = p: builtins.mapAttrs (_: v: {{ drv=v.drvPath; out=v.outPath; }}) p;
      in {{ old=ids old; new=ids new; }}''')
    assert set(packages['new']) - set(packages['old']) == {'mobile-device-source'}
    assert all(packages['new'][name] == value for name, value in packages['old'].items()), 'Existing package derivations changed'
    products = evaluate('full-products', f'''
      let e = import {repo}/nix/evaluate-shiba.nix {{
        inputs = (builtins.getFlake "{CANONICAL}").inputs;
        mobileSource = {source};
        authorizedKeys = [ (builtins.readFile {args.authorized_key.resolve()}) ];
        dtb = {args.dtb.resolve()};
      }}; c=e.config;
      in {{ failures=map (v: v.message) (builtins.filter (v: !v.assertion) c.assertions);
        requirements=builtins.length c.system.requiredKernelConfig;
        stage1Kernel=c.mobile.boot.stage-1.kernel.package.drvPath;
        kernel=c.boot.kernelPackages.kernel.drvPath;
        initrd={{drv=c.system.build.initialRamdisk.drvPath;out=c.system.build.initialRamdisk.outPath;system=c.system.build.initialRamdisk.system;}};
        system={{drv=c.system.build.toplevel.drvPath;out=c.system.build.toplevel.outPath;system=c.system.build.toplevel.system;}};
        bootConfig=c.mobile.boot.stage-1.bootConfig;
        root=c.fileSystems."/";
        cgroup=c.boot.specialFileSystems."/sys/fs/cgroup";
        initrdFile=c.mobile.outputs.initrd;
      }}''')
    assert not products['failures'] and products['requirements'] > 0
    assert products['kernel'] == products['stage1Kernel'] == packages['old']['kernel-stage2-mobile']['drv']
    assert all(products[x]['system'] == 'aarch64-linux' for x in ['initrd', 'system'])
    assert products['cgroup']['fsType'] == 'cgroup2'
    assert products['bootConfig']['ssh']['retireWithCgroup'] is True
    assert products['root']['device'] == '/dev/mapper/mobile-root'
    summary = dict(accepted=True, patch_sha256=hashlib.sha256(patch.read_bytes()).hexdigest(),
                   cases=len(records), preserved_packages=len(packages['old']),
                   products=products, native_realizations=0, phone_mutations=0,
                   limitations='Source/module/evaluator proof only; RAM payload delivery, actual cgroup runtime, full image/root and hardware handoff still need qualification.')
    (evidence / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps({k: summary[k] for k in ['accepted', 'cases', 'preserved_packages', 'native_realizations', 'phone_mutations']}))


if __name__ == '__main__':
    main()
