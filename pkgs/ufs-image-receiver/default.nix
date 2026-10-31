{ lib, stdenv, openssl, python3, busybox }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-ufs-image-receiver";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-ufs-receive-core.h
      ../../tools/shiba-ufs-receive-core.c
      ../../tools/shiba-ufs-image-receive.c
      ../../tools/ufs-debug-runtime.sh
      ../../tools/ufs-debug-init.sh
      ../../tools/ufs-filesystem-init.sh
      ../../tools/ufs-image-restore-init.sh
      ../../tools/ram-debug-runtime.sh
      ../../tools/watchdog-runtime.sh
      ../../tools/ram-debug-sshd.sh
      ../../tests/ufs-image-receive.c
      ../../tests/ufs-image-receive-assets.c
      ../../tests/ufs-image-receive-eof.c
      ../../tests/ufs-image-receive-entry.c
      ../../tests/ufs-image-receive-fixture.c
      ../../tests/ufs-image-receive.py
      ../../tests/ufs-image-receive-entry.py
      ../../tests/ufs-debug-runtime.py
      ../../tests/ufs-debug-prepare.py
      ../../tests/ufs-debug-init.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  buildInputs = [ openssl ];
  dontConfigure = true;
  dontPatchShebangs = true;
  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -Wall -Wextra -Werror -O2 tools/shiba-ufs-image-receive.c \
      tools/shiba-ufs-receive-core.c -lcrypto -o shiba-ufs-image-receive
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ulimit -c 0
    python3 tests/ufs-image-receive.py
    python3 tests/ufs-image-receive-entry.py
    python3 tests/ufs-debug-runtime.py --busybox ${busybox}/bin/busybox
    python3 tests/ufs-debug-prepare.py --busybox ${busybox}/bin/busybox
    python3 tests/ufs-debug-init.py --busybox ${busybox}/bin/busybox
    for name in ufs-debug-runtime ufs-debug-init ufs-filesystem-init ufs-image-restore-init; do
      ${busybox}/bin/busybox sh -n tools/$name.sh
    done
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-ufs-image-receive "$out/bin/shiba-ufs-image-receive"
    for name in ufs-debug-init ufs-filesystem-init ufs-image-restore-init ram-debug-sshd; do
      install -Dm644 tools/$name.sh "$out/libexec/$name.sh"
    done
    for name in ufs-debug-runtime ram-debug-runtime watchdog-runtime; do
      install -Dm644 tools/$name.sh "$out/lib/$name.sh"
    done
    runHook postInstall
  '';
  meta = {
    description = "Private-RAM Shiba restore receiver and one-shot diagnostic PID1 runtime";
    platforms = [ "aarch64-linux" ];
  };
}
