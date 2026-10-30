{
  lib,
  kernelCcacheStdenv,
  bison,
  flex,
  bc,
  openssl,
  perl,
  python3,
  kernelSrc,
  configOnly ? true,
  configFile ? ./config,
}:

assert kernelCcacheStdenv.buildPlatform.system == "aarch64-linux";
assert kernelCcacheStdenv.hostPlatform.system == "aarch64-linux";

kernelCcacheStdenv.mkDerivation {
  pname = if configOnly then "pixel8-kernel-bootstrap-config" else "pixel8-kernel-bootstrap";
  version = "7.3-rc7";
  src = kernelSrc;
  nativeBuildInputs = [
    bison
    flex
    bc
    openssl
    perl
    python3
  ];
  enableParallelBuilding = true;
  hardeningDisable = [ "all" ];
  dontFixup = true;
  makeFlags = [
    "ARCH=arm64"
    "CC=${kernelCcacheStdenv.cc}/bin/cc"
    "HOSTCC=${kernelCcacheStdenv.cc}/bin/cc"
    "KBUILD_BUILD_USER=nix"
    "KBUILD_BUILD_HOST=builder"
    "KBUILD_BUILD_VERSION=1"
    "KBUILD_BUILD_TIMESTAMP=1970-01-01"
  ];
  configurePhase = ''
    runHook preConfigure
    read -r -a kernelMakeFlags <<< "$makeFlags"
    make "''${kernelMakeFlags[@]}" KCONFIG_ALLCONFIG=${configFile} allnoconfig
    # Kconfig must retain every explicitly requested setting. Never silently
    # drop a USB/logging dependency because a parent option was omitted.
    python3 ${./verify-config.py} ${configFile} .config
    cp .config normalized.config
    make "''${kernelMakeFlags[@]}" olddefconfig
    cmp normalized.config .config
    runHook postConfigure
  '';
  buildPhase =
    if configOnly then
      "true"
    else
      ''
        runHook preBuild
      make -j$NIX_BUILD_CORES "''${kernelMakeFlags[@]}" Image
        runHook postBuild
      '';
  installPhase = ''
    runHook preInstall
    mkdir -p $out
    cp .config $out/config
    make -s "''${kernelMakeFlags[@]}" kernelrelease > $out/kernelrelease
    ${lib.optionalString (!configOnly) ''
      cp arch/arm64/boot/Image vmlinux System.map $out/
    ''}
    runHook postInstall
  '';
  meta = {
    description = "Native cached mainline compilation scaffold for Pixel 8 bring-up";
    license = lib.licenses.gpl2Only;
    platforms = [ "aarch64-linux" ];
  };
}
