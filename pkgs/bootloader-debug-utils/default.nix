{ lib, callPackage, stdenv, dropbear, python3, patchelf, binutils, busybox,
  mobileNixosSrc, bootloaderReboot }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

let
  mkExtraUtils = callPackage (mobileNixosSrc + "/overlay/lib/extra-utils.nix") { };
  initTestSource = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/bootloader-debug-init.sh
      ../../tools/ram-debug-runtime.sh
      ../../tools/watchdog-runtime.sh
      ../../tools/ram-debug-sshd.sh
      ../../tests/bootloader-debug-init.py
    ];
  };
in
(mkExtraUtils {
  name = "shiba-bootloader-debug";
  packages = [
    { package = dropbear; binaries = [ "dropbear" "dropbearkey" ]; }
    { package = bootloaderReboot; binaries = [ "shiba-reboot-bootloader" ]; }
  ];
}).overrideAttrs (old: {
  nativeBuildInputs = (old.nativeBuildInputs or [ ]) ++ [ python3 patchelf binutils ];
  buildCommand = old.buildCommand + ''
    # Install scripts after the ELF relocation pass, without copying store modes.
    mkdir -p "$out/lib" "$out/libexec"
    install -m644 ${../../tools/ram-debug-runtime.sh} "$out/lib/ram-debug-runtime.sh"
    install -m644 ${../../tools/watchdog-runtime.sh} "$out/lib/watchdog-runtime.sh"
    install -m644 ${../../tools/ram-debug-sshd.sh} "$out/libexec/ram-debug-sshd.sh"
    install -m644 ${../../tools/bootloader-debug-init.sh} "$out/libexec/bootloader-debug-init.sh"
    mkdir -p "$out/share/shiba-bootloader-debug"
    python3 -I -B ${initTestSource}/tests/bootloader-debug-init.py \
      --busybox ${busybox}/bin/busybox \
      --evidence "$TMPDIR/init-model.json"
    # Keep the complete tool path in the native log, and its byte digest in
    # the compact report. A build-only BusyBox must not become a runtime ref.
    python3 - <<'PY'
    import json, os
    from pathlib import Path
    value = json.loads((Path(os.environ['TMPDIR']) / 'init-model.json').read_bytes())
    del value['busybox']['path']
    value['busybox']['provenance'] = 'absolute tool path recorded in native build log'
    target = Path(os.environ['out']) / 'share/shiba-bootloader-debug/init-model.json'
    target.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    PY
    python3 ${./verify.py} "$out"
  '';
})
