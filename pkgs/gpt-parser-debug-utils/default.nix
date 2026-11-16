{ callPackage, stdenv, dropbear, python3, patchelf, binutils,
  mobileNixosSrc, ufsGptWorker, gptOriginalReceiver, gptParserLoop }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

let
  mkExtraUtils = callPackage (mobileNixosSrc + "/overlay/lib/extra-utils.nix") { };
in
(mkExtraUtils {
  name = "shiba-gpt-parser-debug";
  packages = [
    { package = dropbear; binaries = [ "dropbear" "dropbearkey" ]; }
    { package = ufsGptWorker; binaries = [ "shiba-ufs-gpt" ]; }
    { package = gptOriginalReceiver; binaries = [ "shiba-gpt-receive" ]; }
    { package = gptParserLoop; binaries = [ "shiba-gpt-parser-loop" ]; }
  ];
}).overrideAttrs (old: {
  nativeBuildInputs = (old.nativeBuildInputs or [ ]) ++ [ python3 patchelf binutils ];
  buildCommand = old.buildCommand + ''
    for script in gpt-debug-runtime ram-debug-runtime watchdog-runtime; do
      install -m644 ${gptOriginalReceiver}/lib/$script.sh "$out/lib/$script.sh"
    done
    mkdir -p "$out/libexec"
    for script in gpt-debug-init ram-debug-sshd; do
      install -m644 ${gptOriginalReceiver}/libexec/$script.sh "$out/libexec/$script.sh"
    done
    install -m644 ${ufsGptWorker}/libexec/ufs-gpt-preflight.sh "$out/libexec/ufs-gpt-preflight.sh"
    python3 ${./verify.py} "$out"
  '';
})
