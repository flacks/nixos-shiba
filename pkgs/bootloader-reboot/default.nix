{ lib, stdenv, python3 }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

stdenv.mkDerivation {
  pname = "shiba-bootloader-reboot";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../tools/shiba-reboot-bootloader.c
      ../../tests/reboot-bootloader-helper.c
      ../../tests/reboot-bootloader-helper.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ python3 ];
  dontConfigure = true;
  dontPatchShebangs = true;
  buildPhase = ''
    runHook preBuild
    $CC -std=c11 -O2 -Wall -Wextra -Wformat=2 -Werror \
      tools/shiba-reboot-bootloader.c -o shiba-reboot-bootloader
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    ulimit -c 0
    python3 -I -B tests/reboot-bootloader-helper.py --evidence syscall-model.json
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 shiba-reboot-bootloader "$out/bin/shiba-reboot-bootloader"
    install -Dm644 syscall-model.json "$out/share/shiba-bootloader-reboot/syscall-model.json"
    runHook postInstall
  '';
  postFixup = ''
    python3 ${./verify.py} "$out" > "$out/share/shiba-bootloader-reboot/native-entry.json"
  '';
  meta = {
    description = "Fixed manual Shiba RESTART2 bootloader request for the read-only RAM trial";
    mainProgram = "shiba-reboot-bootloader";
    platforms = [ "aarch64-linux" ];
  };
}
