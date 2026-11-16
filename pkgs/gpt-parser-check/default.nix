{ lib, stdenv, python3, kernelSrc }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-gpt-parser-check";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba_gpt_fixtures.py
      ../../tests/gpt-parser-fixtures.py
      ../../tests/gpt-linux-parser.c
      ../../tests/gpt-parser-kernel-shim.h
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
    ulimit -c 0
    python3 tests/gpt-parser-fixtures.py --kernel ${kernelSrc} \
      --binary-output gpt-linux-parser-control --evidence source-check.json \
      > source-check.log
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 gpt-linux-parser-control "$out/bin/shiba-gpt-parser-control"
    install -Dm644 source-check.json "$out/share/shiba-gpt-parser-check/source-check.json"
    runHook postInstall
  '';
  postFixup = ''
    python3 tests/gpt-parser-fixtures.py --kernel ${kernelSrc} \
      --parser "$out/bin/shiba-gpt-parser-control" \
      --evidence "$out/share/shiba-gpt-parser-check/native-installed.json" \
      > installed-check.log
  '';
  meta = {
    description = "Synthetic RAM controls for the exact pinned Linux EFI parser";
    platforms = [ "aarch64-linux" ];
  };
}
