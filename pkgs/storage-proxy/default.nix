# SPDX-License-Identifier: GPL-2.0-only
{ lib, stdenv, python3 }:

assert stdenv.hostPlatform.system == "aarch64-linux";
stdenv.mkDerivation {
  pname = "shiba-storage-proxy-test";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-storage-model.h
      ../../tools/shiba-storage-model.c
      ../../tools/shiba-storage-proxy-test.c
      ../../tests/keymint-reference/simulator.py
    ];
  };
  strictDeps = true;
  buildInputs = [ stdenv.cc.libc.static ];
  nativeCheckInputs = [ python3 ];
  dontConfigure = true;
  dontPatchELF = true;
  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -O2 -Wall -Wextra -Wformat=2 -Werror -static \
      tools/shiba-storage-model.c tools/shiba-storage-proxy-test.c -o shiba-storage-proxy-test
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    SHIBA_STORAGE_SIMULATOR="$PWD/shiba-storage-proxy-test" python3 -B tests/keymint-reference/simulator.py
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-storage-proxy-test "$out/bin/shiba-storage-proxy-test"
    runHook postInstall
  '';
}
