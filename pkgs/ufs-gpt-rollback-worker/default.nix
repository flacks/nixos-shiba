{ lib, stdenv, openssl, python3, kernelSrc, archiveDigests ? null, backupMarkerPilot ? false }:

let
  digestNames = {
    GPT_ROLLBACK_ORIGINAL_PRIMARY_SHA256 = "originalPrimary";
    GPT_ROLLBACK_ORIGINAL_BACKUP_SHA256 = "originalBackup";
    GPT_ROLLBACK_PROPOSED_PRIMARY_SHA256 = "proposedPrimary";
    GPT_ROLLBACK_PROPOSED_BACKUP_SHA256 = "proposedBackup";
  };
  bound = archiveDigests != null;
  validDigest = value:
    builtins.isString value && builtins.match "[0-9a-f]{64}" value != null
    && builtins.match "0+" value == null;
  digestFlags = lib.optionals bound (lib.mapAttrsToList
    (macro: name: "-D${macro}=\"${archiveDigests.${name}}\"")
    digestNames);
in
assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";
assert builtins.isBool backupMarkerPilot && (!backupMarkerPilot || bound);
assert !bound || (builtins.attrNames archiveDigests == lib.sort builtins.lessThan (builtins.attrValues digestNames)
  && lib.all validDigest (builtins.attrValues archiveDigests));

stdenv.mkDerivation {
  pname = if backupMarkerPilot then "shiba-gpt-backup-marker-worker" else "shiba-ufs-gpt-rollback-worker";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-ufs-gpt-core.h
      ../../tools/shiba-ufs-gpt-repair-core.h
      ../../tools/shiba-ufs-gpt-rollback-core.h
      ../../tools/shiba-ufs-gpt-rollback.c
      ../../tools/shiba_gpt_fixtures.py
      ../../tests/gpt-repair-fixtures.py
      ../../tests/ufs-gpt-repair-policy.py
      ../../tests/ufs-gpt-rollback.c
      ../../tests/ufs-gpt-rollback.py
      ../../tests/ufs-gpt-rollback-device.c
      ../../tests/ufs-gpt-rollback-device.py
      ../../tests/ufs-gpt-rollback-grant.c
      ../../tests/ufs-gpt-rollback-grant.py
      ../../tests/ufs-gpt-rollback-policy.c
      ../../tests/ufs-gpt-rollback-policy.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  buildInputs = [ openssl ];
  dontConfigure = true;
  dontPatchShebangs = true;
  doCheck = true;
  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -O2 -Wall -Wextra -Werror \
      ${lib.escapeShellArgs digestFlags} \
      ${lib.optionalString backupMarkerPilot "-DGPT_ROLLBACK_BACKUP_MARKER_PILOT"} \
      tools/shiba-ufs-gpt-rollback.c -lcrypto -o shiba-ufs-gpt-rollback
    runHook postBuild
  '';
  checkPhase = ''
    runHook preCheck
    python3 -I -B tests/ufs-gpt-rollback.py \
      --openssl-dev ${openssl.dev} --openssl-lib ${lib.getLib openssl} \
      --kernel ${kernelSrc} --evidence rollback-check.json
    python3 -I -B tests/ufs-gpt-rollback-device.py \
      --openssl-dev ${openssl.dev} --openssl-lib ${lib.getLib openssl} \
      ${lib.optionalString backupMarkerPilot "--backup-marker-pilot"} \
      --evidence rollback-device-check.json
    for case in grant policy; do
      python3 -I -B "tests/ufs-gpt-rollback-$case.py" --kernel ${kernelSrc} \
        --evidence "rollback-$case-check.json"
    done
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-ufs-gpt-rollback "$out/bin/shiba-ufs-gpt-rollback"
    for report in rollback-check.json rollback-device-check.json rollback-grant-check.json rollback-policy-check.json; do
      install -Dm644 "$report" "$out/share/shiba-ufs-gpt-rollback-worker/$report"
    done
    runHook postInstall
  '';
  meta = {
    description = "Restore one original Shiba GPT copy from checked archives";
    platforms = [ "aarch64-linux" ];
  };
}
