{ nixpkgs, repository, adapter }:
let
  pkgs = import nixpkgs {
    system = "aarch64-linux";
    overlays = [ (import (repository + "/nix/kernel-ccache-overlay.nix") { }) ];
  };
  base = (builtins.getFlake (toString repository)).packages.aarch64-linux.kernel-stage2-readonly;
  kernel = pkgs.callPackage adapter {
    kernel = base;
    # callPackage otherwise supplies nixpkgs' patch registry, not the default.
    kernelPatches = [ ];
    features = { };
    randstructSeed = "";
  };
  normal = kernel.override { randstructSeed = ""; kernelPatches = [ ]; features = { }; };
  attempt = args: (builtins.tryEval (kernel.override args).drvPath).success;
  evaluate = extraModules: import (nixpkgs + "/nixos/lib/eval-config.nix") {
    system = "aarch64-linux";
    modules = pkgs.lib.optional (kernel ? nixosModule) kernel.nixosModule ++ [ {
      nixpkgs.pkgs = pkgs;
      boot.kernelPackages = pkgs.linuxPackagesFor kernel;
      fileSystems."/" = { device = "none"; fsType = "tmpfs"; };
      boot.loader.grub.enable = false;
      system.stateVersion = "26.05";
    } ] ++ extraModules;
  };
  config = evaluate [ ];
  incompatible = evaluate [ ({ config, ... }: {
    system.requiredKernelConfig = [ (config.lib.kernelConfig.isYes "BLK_DEV_BSG") ];
  }) ];
  erased = evaluate [ ({ lib, ... }: {
    system.requiredKernelConfig = lib.mkForce [ ];
  }) ];
  fontRequired = evaluate [ ({ config, ... }: {
    system.requiredKernelConfig = [ (config.lib.kernelConfig.isYes "FONT_8x16") ];
  }) ];
  fontDisabled = evaluate [ ({ config, ... }: {
    system.requiredKernelConfig = [ (config.lib.kernelConfig.isDisabled "FONT_8x16") ];
  }) ];
  failures = result: map (entry: entry.message)
    (pkgs.lib.filter (entry: !entry.assertion) result.config.assertions);
in {
  system = kernel.system;
  file = kernel.file;
  modDirVersion = kernel.modDirVersion;
  stdenvSystem = kernel.stdenv.hostPlatform.system;
  features = kernel.features;
  kernelOlder72 = kernel.kernelOlder "7.2";
  kernelAtLeast72 = kernel.kernelAtLeast "7.2";
  inherit (kernel) isLTS isZen;
  normalOverridePreserved = normal.drvPath == kernel.drvPath;
  nixosOverridePreserved = config.config.boot.kernelPackages.kernel.drvPath == kernel.drvPath;
  rejectsFeatures = !attempt { features.unbuiltFeature = true; };
  rejectsPatches = !attempt { kernelPatches = [ { name = "unbuilt"; patch = null; } ]; };
  rejectsSeed = !attempt { randstructSeed = "unbuilt-seed"; };
  originalDrv = base.drvPath;
  drv = kernel.drvPath;
  out = kernel.outPath;
  rawConfigFile = if kernel ? configfile then builtins.readFile kernel.configfile else null;
  determinism = {
    noSelfRpath = kernel.NIX_NO_SELF_RPATH or null;
    seed = toString (kernel.NIX_OUTPATH_USED_AS_RANDOM_SEED or "");
    originalOut = base.outPath;
    reference = if kernel ? shibaReferenceKernel then {
      drv = kernel.shibaReferenceKernel.drvPath;
      out = kernel.shibaReferenceKernel.outPath;
      noSelfRpath = kernel.shibaReferenceKernel.NIX_NO_SELF_RPATH or null;
      seed = toString (kernel.shibaReferenceKernel.NIX_OUTPATH_USED_AS_RANDOM_SEED or "");
    } else null;
  };
  deviceTreeEnabled = config.config.hardware.deviceTree.enable;
  nixosAssertionFailures = failures config;
  incompatibleFailures = failures incompatible;
  erasedFailures = failures erased;
  fontRequiredFailures = failures fontRequired;
  fontDisabledFailures = failures fontDisabled;
  configValues = pkgs.lib.filterAttrs (name: _: pkgs.lib.hasPrefix "CONFIG_" name) kernel.config;
  actualConfig = {
    dmCryptBuiltin = kernel.config.isYes "DM_CRYPT";
    modulesDisabled = kernel.config.isNo "MODULES";
    bsgDisabled = kernel.config.isDisabled "BLK_DEV_BSG";
    bsgNotEnabled = !kernel.config.isEnabled "BLK_DEV_BSG";
    builtinNotModule = !kernel.config.isModule "DM_CRYPT";
    absentDisabled = kernel.config.isDisabled "SHIBA_ABSENT_TEST_OPTION";
  };
}
