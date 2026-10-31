{ lib, stdenv, openssl, python3, busybox }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-ufs-image-restore-worker";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-ufs-image-core.h
      ../../tools/shiba-ufs-image-restore.c
      ../../tools/ufs-image-restore-preflight.sh
      ../../tests/ufs-image-restore.c
      ../../tests/ufs-image-no-kernel.c
      ../../tests/ufs-image-io.c
      ../../tests/ufs-image-preflight.py
      ../../tests/ufs-image-cancel.c
      ../../tests/ufs-image-admission.c
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 busybox ];
  buildInputs = [ openssl ];
  dontConfigure = true;
  # The script belongs to the fixed /bin layout of the diagnostic initramfs.
  dontPatchShebangs = true;
  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -Wall -Wextra -Werror -O2 tools/shiba-ufs-image-restore.c \
      -lcrypto -o shiba-ufs-image-restore
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ulimit -c 0
    $CC -std=c11 -Wall -Wextra -Werror -O2 -DIMAGE_NATIVE_MODEL \
      tests/ufs-image-restore.c tests/ufs-image-no-kernel.c -lcrypto -o restore-test
    ./restore-test
    $CC -std=c11 -Wall -Wextra -Werror -O2 tests/ufs-image-io.c -lcrypto -o io-test
    ./io-test
    $CC -std=c11 -Wall -Wextra -Werror -O2 tests/ufs-image-cancel.c -lcrypto -o cancel-test
    ./cancel-test
    $CC -std=c11 -Wall -Wextra -Werror -O2 tests/ufs-image-admission.c -lcrypto -o admission-test
    ./admission-test
    python3 tests/ufs-image-preflight.py --busybox ${busybox}/bin/busybox
    if SHIBA_DEBUG_TRIAL= ./shiba-ufs-image-restore > refusal.json; then
      exit 1
    else
      test "$?" = 1
    fi
    grep -q '"gate":"cohort"' refusal.json
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-ufs-image-restore "$out/bin/shiba-ufs-image-restore"
    install -Dm644 tools/ufs-image-restore-preflight.sh \
      "$out/libexec/ufs-image-restore-preflight.sh"
    runHook postInstall
  '';
  meta = {
    description = "Fixed boot_a restore worker for the Shiba diagnostic initramfs";
    platforms = [ "aarch64-linux" ];
  };
}
