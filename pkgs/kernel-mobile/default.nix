{
  lib,
  kernel,
  kernelCcacheStdenv,
  kmod,
  python3,
  randstructSeed ? "",
  kernelPatches ? [ ],
  features ? { },
}:

assert lib.assertMsg (randstructSeed == "") "The fixed Shiba kernel profile does not implement a randstruct seed override.";
assert lib.assertMsg (kernelPatches == [ ]) "Apply Shiba kernel patches through the reviewed kernel source/profile, not the package interface.";
assert lib.assertMsg (features == { }) "The fixed Shiba kernel profile does not implement additional NixOS feature requests.";

let
  moduleVersion = "7.3.0-rc7-shiba-stage2-ro1";
  # stdenv otherwise embeds $out/lib into the vDSO's shared ELF. Keep a
  # separately qualified reference and adapter independent of output naming.
  referenceKernel = kernel.overrideAttrs {
    pname = "pixel8-kernel-stage2-reference";
    NIX_NO_SELF_RPATH = "1";
    NIX_OUTPATH_USED_AS_RANDOM_SEED = "${kernel}";
  };
in referenceKernel.overrideAttrs (old: {
  pname = "pixel8-kernel-stage2-mobile";
  postInstall = (old.postInstall or "") + ''
    # Keep genuine Kbuild metadata even with CONFIG_MODULES=n. Module lookup
    # must distinguish built-in drivers from absent drivers in both stages.
    grep -Fx '# CONFIG_MODULES is not set' "$out/config"
    test -s modules.builtin
    test -s modules.builtin.modinfo
    mkdir -p "$out/lib/modules/${moduleVersion}"
    cp modules.builtin modules.builtin.modinfo "$out/lib/modules/${moduleVersion}/"
    # There can be no loadable-module ordering with CONFIG_MODULES=n.
    touch "$out/lib/modules/${moduleVersion}/modules.order"
    ${kmod}/bin/depmod -b "$out" -a ${moduleVersion}
    ${python3}/bin/python3 ${./check-builtins.py} \
      --kernel "$out" --baseline ${referenceKernel} --kmod ${kmod}/bin/modprobe \
      --expected-config ${./normalized.config}
  '';
  passthru = (old.passthru or { }) // {
    inherit features;
    config = import ./config.nix { inherit lib; };
    configfile = ./normalized.config;
    nixosModule = ./nixos.nix;
    shibaMobileKernelInterface = true;
    shibaReferenceKernel = referenceKernel;
    stdenv = kernelCcacheStdenv;
    file = "Image";
    buildDTBs = false;
    modDirVersion = moduleVersion;
    baseVersion = "7.3";
    isLTS = false;
    isZen = false;
    kernelOlder = lib.versionOlder old.version;
    kernelAtLeast = lib.versionAtLeast old.version;
    commonMakeFlags = old.makeFlags;
  };
})
