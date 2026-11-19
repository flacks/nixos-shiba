{ lib, stdenv, openssl, python3, kernelSrc, primaryHeaderPilot ? false, primaryCrcPilot ? false }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";
assert builtins.isBool primaryCrcPilot && (!primaryCrcPilot || primaryHeaderPilot);

stdenv.mkDerivation {
  pname = if primaryCrcPilot then "shiba-gpt-primary-crc-pilot-check"
    else if primaryHeaderPilot then "shiba-gpt-primary-header-pilot-check" else "shiba-gpt-header-first-check";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-ufs-gpt-core.h
      ../../tools/shiba-ufs-gpt-repair-core.h
      ../../tools/shiba-ufs-gpt-rollback-core.h
      ../../tools/shiba-ufs-gpt-forward-core.h
      ../../tools/shiba_gpt_fixtures.py
      ../../tests/ufs-gpt-forward.c
      ../../tests/ufs-gpt-forward.py
      ../../tests/ufs-gpt-rollback.py
      ../../tests/gpt-repair-fixtures.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  buildInputs = [ openssl ];
  dontConfigure = true;
  dontBuild = true;
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    python3 -I -B tests/ufs-gpt-forward.py --kernel ${kernelSrc} \
      --openssl-dev ${openssl.dev} --openssl-lib ${lib.getLib openssl} \
      ${lib.optionalString primaryHeaderPilot "--primary-header-pilot"} \
      ${lib.optionalString primaryCrcPilot "--primary-crc-pilot"} > forward-check.json
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm644 forward-check.json "$out/share/shiba-gpt-header-first-check/forward-check.json"
    runHook postInstall
  '';
  meta = {
    description = "RAM-only checks for the Shiba header-first GPT transaction";
    platforms = [ "aarch64-linux" ];
  };
}
