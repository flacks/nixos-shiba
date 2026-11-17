{ lib, stdenv, python3, kernelSrc, defaultOffConfig }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-bootloader-control-check";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tests/bootloader-selector-core.c
      ../../tests/bootloader-control-kernel-config.py
      ../../tests/selector-node-identity.c
      ../../tests/selector-node-identity.py
      ../../pkgs/kernel-bootloader-control/config
      ../../pkgs/kernel-bootloader-control/verify-profile.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  dontConfigure = true;
  dontBuild = true;
  dontPatchShebangs = true;
  dontFixup = true;
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ulimit -c 0
    mkdir reports
    $CC -std=c11 -O2 -Wall -Wextra -Werror \
      -I${kernelSrc}/drivers/power/reset \
      tests/bootloader-selector-core.c -o selector-core-check
    ./selector-core-check > reports/core.json
    python3 -I -B tests/bootloader-control-kernel-config.py \
      --evidence reports/profile.json > reports/profile.log
    python3 -I -B tests/selector-node-identity.py \
      --linux-source ${kernelSrc} --cc "$CC" \
      --evidence reports/node-identity.json > reports/node-identity.log
    python3 -I -B tests/selector-node-identity.py \
      --linux-source ${kernelSrc} --cc "$CC" --sanitize --ndebug \
      --evidence reports/node-identity-sanitized.json > reports/node-identity-sanitized.log
    python3 -I -B pkgs/kernel-bootloader-control/verify-profile.py \
      --default-off ${defaultOffConfig}/config > reports/default-off.log
    python3 -I -B - <<'PY_CHECK'
    import hashlib, json, platform, struct
    from pathlib import Path
    assert platform.machine() == 'aarch64'
    core = json.loads(Path('reports/core.json').read_bytes())
    assert set(core) == {'checks', 'scenarios'}
    assert all(type(value) is int and value > 0 for value in core.values())
    profile = json.loads(Path('reports/profile.json').read_bytes())
    assert profile['passed'] is True and profile['native_normalization'] is False
    executable = Path('selector-core-check').read_bytes()
    assert executable[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<H', executable, 18)[0] == 183
    config = Path('${defaultOffConfig}/config').read_bytes()
    release = Path('${defaultOffConfig}/kernelrelease').read_text()
    assert release == '7.3.0-rc7-shiba-bootloader-control1\n'
    sources = ['drivers/power/reset/shiba-bootloader-selector-test.c',
               'drivers/power/reset/shiba-bootloader-selector-core.h',
               'drivers/power/reset/Kconfig', 'drivers/power/reset/Makefile',
               'drivers/soc/samsung/exynos-pmu.c', 'drivers/soc/samsung/gs101-pmu.c',
               'include/linux/soc/samsung/exynos-pmu.h',
               'drivers/soc/samsung/shiba-usb-handoff.c']
    sha = lambda raw: hashlib.sha256(raw).hexdigest()
    identities = {name: json.loads(Path('reports/' + filename).read_bytes()) for name, filename in
                  (('normal', 'node-identity.json'), ('sanitized', 'node-identity-sanitized.json'))}
    for identity in identities.values():
        assert identity['accepted'] is True and identity['machine'] == 'aarch64'
        assert identity['cases'] == 24 and identity['checks'] == 49
        assert identity['compile']['returncode'] == identity['run']['returncode'] == 0
        assert identity['compile']['stderr'] == identity['run']['stderr'] == ""
        assert identity['driver_source']['path'] == '${kernelSrc}/drivers/power/reset/shiba-bootloader-selector-test.c'
        assert identity['driver_source']['sha256'] == sha((Path('${kernelSrc}') / sources[0]).read_bytes())
    proof = {'kind': 'shiba-bootloader-control-native-check-v1', 'system': 'aarch64-linux',
             'actual_c_execution': True, 'core': core, 'profile_controls': profile['controls'],
             'node_identity': identities,
             'binary': {'sha256': sha(executable), 'bytes': len(executable), 'machine': 183},
             'default_off': {'output': '${defaultOffConfig}', 'config_sha256': sha(config),
                             'kernelrelease': release.rstrip('\n'), 'selector': 'n'},
             'source_hashes': {name: sha((Path('${kernelSrc}') / name).read_bytes()) for name in sources},
             'test_sha256': sha(Path('tests/bootloader-selector-core.c').read_bytes()),
             'kernel_images_built': 0, 'kernel_booted': False, 'device_actions': 0,
             'limits': 'Actual native userspace C core and extracted identity controls with modeled I/O/OF APIs; native default-off Kconfig proof. No live driver, PMU or reset execution.'}
    Path('reports/native-proof.json').write_text(json.dumps(proof, indent=2, sort_keys=True) + '\n')
    PY_CHECK
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/share/shiba-bootloader-control-check"
    cp reports/* "$out/share/shiba-bootloader-control-check/"
    install -Dm644 ${defaultOffConfig}/config "$out/share/shiba-bootloader-control-check/default-off.config"
    install -Dm644 ${defaultOffConfig}/kernelrelease "$out/share/shiba-bootloader-control-check/default-off.kernelrelease"
    install -Dm755 selector-core-check "$out/audit/selector-core-check"
    runHook postInstall
  '';
  passthru = { inherit defaultOffConfig; };
  meta = {
    description = "Actual-C checked selector controls and native default-off configuration proof";
    platforms = [ "aarch64-linux" ];
  };
}
