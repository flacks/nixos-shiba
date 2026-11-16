{ lib, stdenv, python3 }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-gpt-parser-loop";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-gpt-parser-loop.c
      ../../tools/shiba_gpt_parser_cases.py
      ../../tools/shiba_gpt_fixtures.py
      ../../tests/gpt-parser-loop.c
      ../../tests/gpt-parser-loop.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  dontConfigure = true;
  dontPatchShebangs = true;
  buildPhase = ''
    runHook preBuild
    python3 -I -B tools/shiba_gpt_parser_cases.py \
      --output shiba-gpt-parser-cases.h > cases-manifest.json
    $CC -std=c11 -O2 -Wall -Wextra -Wformat=2 -Werror -I. \
      tools/shiba-gpt-parser-loop.c -o shiba-gpt-parser-loop
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ulimit -c 0
    python3 -I -B tests/gpt-parser-loop.py --evidence adapted-check.json
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-gpt-parser-loop "$out/bin/shiba-gpt-parser-loop"
    install -Dm644 cases-manifest.json "$out/share/shiba-gpt-parser-loop/cases-manifest.json"
    install -Dm644 adapted-check.json "$out/share/shiba-gpt-parser-loop/adapted-check.json"
    runHook postInstall
  '';
  postFixup = ''
    python3 ${./verify.py} "$out" \
      > "$out/share/shiba-gpt-parser-loop/native-entry.json"
  '';
  meta = {
    description = "Manual fixed synthetic RAM-loop GPT parser control for Shiba";
    mainProgram = "shiba-gpt-parser-loop";
    platforms = [ "aarch64-linux" ];
  };
}
