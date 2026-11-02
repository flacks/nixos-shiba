{ lib, stdenvNoCC, python3, busybox }:

assert stdenvNoCC.buildPlatform.system == "aarch64-linux";
assert stdenvNoCC.hostPlatform.system == "aarch64-linux";

stdenvNoCC.mkDerivation {
  pname = "shiba-ufs-reopen-worker";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/ufs-reopen-worker.sh
      ../../tools/ufs-reopen-device.sh
      ../../tools/ufs-reopen-policy.sh
      ../../tools/ufs-reopen-transaction.sh
      ../../tests/ufs-reopen-entry.py
      ../../tests/ufs-reopen-worker.py
      ../../tests/ufs-reopen-policy.py
      ../../tests/ufs-reopen-transaction.py
      ../../tests/ufs-reopen-prepare.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  dontConfigure = true;
  dontBuild = true;
  dontPatchShebangs = true;
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    for name in entry worker policy transaction prepare; do
      python3 tests/ufs-reopen-$name.py --busybox ${busybox}/bin/busybox
    done
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm644 tools/ufs-reopen-worker.sh "$out/libexec/ufs-reopen-worker.sh"
    for name in policy transaction device; do
      install -Dm644 tools/ufs-reopen-$name.sh "$out/lib/ufs-reopen-$name.sh"
    done
    runHook postInstall
  '';
  meta = {
    description = "Read-only cold reopen of the fixed Shiba encrypted UFS fixture";
    platforms = [ "aarch64-linux" ];
  };
}
