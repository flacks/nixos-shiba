# SPDX-License-Identifier: GPL-2.0-only
{ lib, stdenv, disposable ? false, developmentRoot ? false }:

assert stdenv.hostPlatform.system == "aarch64-linux";
assert !(disposable && developmentRoot);
let
  name = if developmentRoot then "shiba-keymint-root"
    else if disposable then "shiba-keymint-test" else "shiba-keymint-info";
in
stdenv.mkDerivation {
  pname = name;
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions ([
      ../../tools/${name}.c
      ../../tests/${name}.c
    ] ++ lib.optional (disposable || developmentRoot) ../../tools/shiba-keymint-wire.h);
  };
  strictDeps = true;
  buildInputs = [ stdenv.cc.libc.static ];
  dontConfigure = true;
  buildPhase = ''
    runHook preBuild
    flags="-std=c11 -O2 -Wall -Wextra -Wformat=2 -Werror -static"
    $CC $flags tools/${name}.c -o ${name}
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    $CC $flags -UNDEBUG tests/${name}.c -o test-client
    ./test-client
    result=0
    ./${name} --unknown 2>/dev/null || result=$?
    test "$result" = 2
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 ${name} "$out/bin/${name}"
    runHook postInstall
  '';
}
