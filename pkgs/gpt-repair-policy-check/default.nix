{ lib, stdenv, openssl, python3, kernelSrc }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-gpt-repair-policy-check";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-ufs-gpt-core.h
      ../../tools/shiba-ufs-gpt-repair-core.h
      ../../tools/shiba_gpt_fixtures.py
      ../../tests/gpt-repair-fixtures.py
      ../../tests/ufs-gpt-repair-policy.c
      ../../tests/ufs-gpt-repair-policy.py
      ../../tests/ufs-gpt-repair-grant.c
      ../../tests/ufs-gpt-repair-grant.py
      ../../tests/ufs-gpt-repair-routing.c
      ../../tests/ufs-gpt-repair-routing.py
      ../../tests/ufs-gpt-repair-kernel-transaction.c
      ../../tests/ufs-gpt-repair-kernel-transaction.py
      ../../tests/ufs-gpt-repair-config.py
      ../../pkgs/kernel-gpt-repair/verify-profile.py
      ../../pkgs/kernel-gpt/verify-profile.py
      ../../pkgs/kernel/verify-ufs-profile.py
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
    mkdir reports
    for control in policy grant routing; do
      python3 -B "tests/ufs-gpt-repair-$control.py" --kernel ${kernelSrc} \
        --evidence "reports/$control.json" > "reports/$control.log"
    done
    python3 -B tests/ufs-gpt-repair-kernel-transaction.py --kernel ${kernelSrc} \
      --openssl-dev ${openssl.dev} --openssl-lib ${lib.getLib openssl} \
      --evidence reports/transaction.json > reports/transaction.log
    python3 -B tests/ufs-gpt-repair-config.py \
      --evidence reports/profile.json > reports/profile.log
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/share/shiba-gpt-repair-policy-check"
    cp reports/* "$out/share/shiba-gpt-repair-policy-check/"
    runHook postInstall
  '';
  meta = {
    description = "Actual C repair-role admission and RAM transport controls";
    platforms = [ "aarch64-linux" ];
  };
}
