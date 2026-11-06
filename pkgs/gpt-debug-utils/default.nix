{ callPackage, stdenv, dropbear, python3, patchelf, binutils,
  mobileNixosSrc, ufsGptWorker, gptOriginalReceiver }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

let
  mkExtraUtils = callPackage (mobileNixosSrc + "/overlay/lib/extra-utils.nix") { };
in
(mkExtraUtils {
  name = "shiba-gpt-debug";
  packages = [
    { package = dropbear; binaries = [ "dropbear" "dropbearkey" ]; }
    { package = ufsGptWorker; binaries = [ "shiba-ufs-gpt" ]; }
    {
      package = gptOriginalReceiver;
      binaries = [ "shiba-gpt-receive" ];
    }
  ];
}).overrideAttrs (old: {
  nativeBuildInputs = (old.nativeBuildInputs or [ ]) ++ [ python3 patchelf binutils ];
  buildCommand = old.buildCommand + ''
    # Add shell modules after the upstream ELF-only relocation pass.
    cp -a ${gptOriginalReceiver}/lib/. "$out/lib/"
    mkdir -p "$out/libexec"
    cp -a ${gptOriginalReceiver}/libexec/. "$out/libexec/"
    cp ${ufsGptWorker}/libexec/ufs-gpt-preflight.sh "$out/libexec/ufs-gpt-preflight.sh"
    python3 ${./verify.py} "$out"
  '';
})
