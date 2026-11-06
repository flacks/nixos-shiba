{ lib, stdenv, openssl, python3, busybox, kernelSrc }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-ufs-gpt-worker";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-ufs-gpt.c
      ../../tools/shiba-ufs-gpt-core.h
      ../../tools/ufs-gpt-preflight.sh
      ../../tests/ufs-gpt-transaction.py
      ../../tests/ufs-gpt-transaction.c
      ../../tests/ufs-gpt-adapter.py
      ../../tests/ufs-gpt-adapter.c
      ../../tests/ufs-gpt-preflight.py
      ../../tests/ufs-gpt-deadline.py
      ../../tests/fixtures/shiba-storage-256gb.json
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  buildInputs = [ openssl ];
  dontConfigure = true;
  dontPatchShebangs = true;
  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -Wall -Wextra -Werror -O2 tools/shiba-ufs-gpt.c -lcrypto -o shiba-ufs-gpt
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ulimit -c 0
    python3 tests/ufs-gpt-transaction.py --kernel ${kernelSrc} \
      --openssl-dev ${openssl.dev} --openssl-lib ${lib.getLib openssl}
    python3 tests/ufs-gpt-adapter.py \
      --openssl-dev ${openssl.dev} --openssl-lib ${lib.getLib openssl}
    python3 tests/ufs-gpt-preflight.py --busybox ${busybox}/bin/busybox
    python3 tests/ufs-gpt-deadline.py
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-ufs-gpt "$out/bin/shiba-ufs-gpt"
    install -Dm644 tools/ufs-gpt-preflight.sh "$out/libexec/ufs-gpt-preflight.sh"
    runHook postInstall
  '';
  meta = {
    description = "Bounded synchronous original GPT worker for the Shiba RAM diagnostic";
    platforms = [ "aarch64-linux" ];
  };
}
