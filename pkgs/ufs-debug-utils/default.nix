{
  stdenv,
  python3,
  patchelf,
  binutils,
  cryptoDebugUtils,
  ufsFilesystemWorker,
  ufsImageRestoreWorker,
  ufsImageReceiver,
}:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

(cryptoDebugUtils.override {
  name = "shiba-ufs-debug";
  extraPackages = [
    { package = ufsFilesystemWorker; binaries = [ "shiba-ufs-fs-flush" ]; }
    { package = ufsImageRestoreWorker; binaries = [ "shiba-ufs-image-restore" ]; }
    {
      package = ufsImageReceiver;
      binaries = [ "shiba-ufs-image-receive" ];
      extraCommand = ''
        for binary in shiba-ufs-fs-flush shiba-ufs-image-restore shiba-ufs-image-receive; do
          test -x "$out/bin/$binary" || exit 1
        done
      '';
    }
  ];
}).overrideAttrs (old: {
  nativeBuildInputs = (old.nativeBuildInputs or [ ]) ++ [ python3 patchelf binutils ];
  buildCommand = old.buildCommand + ''
    python3 ${./verify.py} "$out"
  '';
})
