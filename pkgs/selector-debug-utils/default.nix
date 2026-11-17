{ lib, callPackage, stdenv, dropbear, python3, patchelf, binutils, busybox,
  mobileNixosSrc, selectorControlHelper }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

let
  mkExtraUtils = callPackage (mobileNixosSrc + "/overlay/lib/extra-utils.nix") { };
  initTestSource = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/selector-debug-init.sh
      ../../tools/ram-debug-runtime.sh
      ../../tools/watchdog-runtime.sh
      ../../tools/ram-debug-sshd.sh
      ../../tests/selector-debug-init.py
    ];
  };
in
(mkExtraUtils {
  name = "shiba-selector-debug";
  packages = [
    { package = dropbear; binaries = [ "dropbear" "dropbearkey" ]; }
    { package = selectorControlHelper; binaries = [ "shiba-selector-control" ]; }
  ];
}).overrideAttrs (old: {
  nativeBuildInputs = (old.nativeBuildInputs or [ ]) ++ [ python3 patchelf binutils ];
  buildCommand = old.buildCommand + ''
    mkdir -p "$out/lib" "$out/libexec"
    install -m644 ${../../tools/ram-debug-runtime.sh} "$out/lib/ram-debug-runtime.sh"
    install -m644 ${../../tools/watchdog-runtime.sh} "$out/lib/watchdog-runtime.sh"
    install -m644 ${../../tools/ram-debug-sshd.sh} "$out/libexec/ram-debug-sshd.sh"
    install -m644 ${../../tools/selector-debug-init.sh} "$out/libexec/selector-debug-init.sh"
    mkdir -p "$out/share/shiba-selector-debug"
    python3 -I -B ${initTestSource}/tests/selector-debug-init.py \
      --busybox ${busybox}/bin/busybox --evidence "$TMPDIR/init-model.json"
    python3 - <<'PY'
    import json, os
    from pathlib import Path
    value = json.loads((Path(os.environ['TMPDIR']) / 'init-model.json').read_bytes())
    del value['busybox']['path']
    value['busybox']['provenance'] = 'absolute tool path recorded in native build log'
    target = Path(os.environ['out']) / 'share/shiba-selector-debug/init-model.json'
    target.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    PY
    python3 ${./verify.py} "$out" > "$out/share/shiba-selector-debug/native-entry.json"
  '';
})
