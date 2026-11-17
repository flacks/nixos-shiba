{ lib, stdenv, python3 }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-selector-control-helper";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-selector-control.c
      ../../tests/selector-control-helper.c
      ../../tests/selector-control-helper.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  dontConfigure = true;
  dontPatchShebangs = true;
  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -O2 -Wall -Wextra -Wformat=2 -Werror \
      tools/shiba-selector-control.c -o shiba-selector-control
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ulimit -c 0
    python3 -I -B tests/selector-control-helper.py --cc "$CC" --evidence helper-model.json
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-selector-control "$out/bin/shiba-selector-control"
    install -Dm644 helper-model.json "$out/share/shiba-selector-control/helper-model.json"
    runHook postInstall
  '';
  meta = {
    description = "Fixed one-arm and one-clear Shiba selector qualification helper";
    mainProgram = "shiba-selector-control";
    platforms = [ "aarch64-linux" ];
  };
}
