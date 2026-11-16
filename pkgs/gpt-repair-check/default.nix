{ lib, stdenv, openssl, python3 }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-gpt-repair-check";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-ufs-gpt-core.h
      ../../tools/shiba-ufs-gpt-repair-core.h
      ../../tools/shiba_gpt_fixtures.py
      ../../tests/ufs-gpt-repair.c
      ../../tests/ufs-gpt-repair.py
      ../../tests/gpt-repair-fixtures.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  buildInputs = [ openssl ];
  dontConfigure = true;
  dontBuild = true;
  dontPatchShebangs = true;
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ulimit -c 0
    python3 tests/ufs-gpt-repair.py \
      --openssl-dev ${openssl.dev} --openssl-lib ${lib.getLib openssl} \
      --evidence repair-check.json > repair-check.log
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm644 repair-check.json "$out/share/shiba-gpt-repair-check/repair-check.json"
    install -Dm644 repair-check.log "$out/share/shiba-gpt-repair-check/repair-check.log"
    runHook postInstall
  '';
  meta = {
    description = "Public RAM model checks for original-layout surviving-copy GPT repair";
    platforms = [ "aarch64-linux" ];
  };
}
