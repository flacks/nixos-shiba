{ lib, stdenv, python3, busybox }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-ufs-filesystem-worker";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-ufs-fs-flush.c
      ../../tools/ufs-filesystem-worker.sh
      ../../tools/ufs-filesystem-preflight.sh
      ../../tools/ufs-filesystem-policy.sh
      ../../tools/ufs-filesystem-transaction.sh
      ../../tools/ufs-filesystem-device.sh
      ../../tests/ufs-filesystem-flush.py
      ../../tests/ufs-filesystem-flush.c
      ../../tests/ufs-filesystem-entry.py
      ../../tests/ufs-filesystem-preconditions.py
      ../../tests/ufs-filesystem-admission.py
      ../../tests/ufs-filesystem-preflight.py
      ../../tests/ufs-filesystem-metadata.py
      ../../tests/ufs-filesystem-device.py
      ../../tests/ufs-filesystem-hash.py
      ../../tests/ufs-filesystem-prepare.py
      ../../tests/ufs-filesystem-transaction.py
      ../../tests/ufs-filesystem-worker.py
      ../../tests/ufs-filesystem-integrated.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  dontConfigure = true;
  dontPatchShebangs = true;
  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -Wall -Wextra -Werror -O2 tools/shiba-ufs-fs-flush.c \
      -o shiba-ufs-fs-flush
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ulimit -c 0
    python3 tests/ufs-filesystem-flush.py
    for name in entry preconditions admission preflight metadata device hash prepare transaction worker integrated; do
      python3 tests/ufs-filesystem-$name.py --busybox ${busybox}/bin/busybox
    done
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-ufs-fs-flush "$out/bin/shiba-ufs-fs-flush"
    for name in worker preflight; do
      install -Dm644 tools/ufs-filesystem-$name.sh "$out/libexec/ufs-filesystem-$name.sh"
    done
    for name in policy transaction device; do
      install -Dm644 tools/ufs-filesystem-$name.sh "$out/lib/ufs-filesystem-$name.sh"
    done
    runHook postInstall
  '';
  meta = {
    description = "Fixed encrypted UFS filesystem fixture for the Shiba diagnostic initramfs";
    platforms = [ "aarch64-linux" ];
  };
}
