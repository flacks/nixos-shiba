# SPDX-License-Identifier: GPL-2.0-only
{ lib, stdenv }:

assert stdenv.hostPlatform.system == "aarch64-linux";
stdenv.mkDerivation {
  pname = "shiba-keymint-info";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-keymint-info.c
      ../../tests/shiba-keymint-info.c
    ];
  };
  strictDeps = true;
  buildInputs = [ stdenv.cc.libc.static ];
  dontConfigure = true;
  buildPhase = ''
    runHook preBuild
    flags="-std=c11 -O2 -Wall -Wextra -Wformat=2 -Werror -static"
    $CC $flags tools/shiba-keymint-info.c -o shiba-keymint-info
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    $CC $flags -UNDEBUG tests/shiba-keymint-info.c -o test-info
    ./test-info
    result=0
    ./shiba-keymint-info --unknown 2>/dev/null || result=$?
    test "$result" = 2
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-keymint-info "$out/bin/shiba-keymint-info"
    runHook postInstall
  '';
}
