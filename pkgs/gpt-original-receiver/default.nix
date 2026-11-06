{ lib, stdenv, openssl, python3, busybox }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-gpt-original-receiver";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-gpt-receive.c
      ../../tools/shiba-ufs-gpt.c
      ../../tools/gpt-debug-init.sh
      ../../tools/gpt-debug-runtime.sh
      ../../tools/ram-debug-runtime.sh
      ../../tools/ram-debug-sshd.sh
      ../../tools/watchdog-runtime.sh
      ../../tests/gpt-receive.py
      ../../tests/gpt-receive.c
      ../../tests/gpt-receive-deadline.c
      ../../tests/gpt-debug-runtime.py
      ../../tests/gpt-debug-init.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  buildInputs = [ openssl ];
  dontConfigure = true;
  dontPatchShebangs = true;
  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -Wall -Wextra -Werror -O2 tools/shiba-gpt-receive.c -lcrypto -o shiba-gpt-receive
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ulimit -c 0
    python3 tests/gpt-receive.py --openssl-dev ${openssl.dev} --openssl-lib ${lib.getLib openssl}
    python3 tests/gpt-debug-runtime.py --busybox ${busybox}/bin/busybox
    python3 tests/gpt-debug-init.py --busybox ${busybox}/bin/busybox
    for script in gpt-debug-init gpt-debug-runtime; do
      ${busybox}/bin/busybox sh -n tools/$script.sh
    done
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-gpt-receive "$out/bin/shiba-gpt-receive"
    for script in gpt-debug-init ram-debug-sshd; do
      install -Dm644 tools/$script.sh "$out/libexec/$script.sh"
    done
    for script in gpt-debug-runtime ram-debug-runtime watchdog-runtime; do
      install -Dm644 tools/$script.sh "$out/lib/$script.sh"
    done
    runHook postInstall
  '';
  meta = {
    description = "Fixed private RAM GPT receiver and diagnostic runtime without automatic writes";
    platforms = [ "aarch64-linux" ];
  };
}
