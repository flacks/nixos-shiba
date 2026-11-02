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
in kernel.overrideAttrs (old: {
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
      --kernel "$out" --baseline ${kernel} --kmod ${kmod}/bin/modprobe \
      --expected-config ${./normalized.config}
  '';
  passthru = (old.passthru or { }) // {
    inherit features;
    config = import ./config.nix { inherit lib; };
    nixosModule = ./nixos.nix;
    shibaMobileKernelInterface = true;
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
