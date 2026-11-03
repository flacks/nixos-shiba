{ nixpkgs, repository, mobileSource }:
let
  pkgs = import nixpkgs {
    system = "aarch64-linux";
    overlays = [ (import (repository + "/nix/kernel-ccache-overlay.nix") { }) ];
  };
  inherit (pkgs) lib;
  kernel = (builtins.getFlake (toString repository)).packages.aarch64-linux.kernel-stage2-mobile;
  option = type: default: lib.mkOption { inherit type default; };
  boundary.options.mobile = {
    enable = option lib.types.bool true;
    quirks.supportsStage-0 = option lib.types.bool false;
    rootfs.shared.enabled = option lib.types.bool false;
    hardware.screen.width = option lib.types.int 1080;
    hardware.screen.height = option lib.types.int 2400;
    boot.stage-1 = {
      firmware = option (lib.types.listOf lib.types.package) [ ];
      contents = option (lib.types.listOf lib.types.anything) [ ];
    };
  };
  evaluate = extra: import (nixpkgs + "/nixos/lib/eval-config.nix") {
    system = "aarch64-linux";
    modules = [ boundary (mobileSource + "/modules/initrd-kernel.nix") kernel.nixosModule {
      nixpkgs.pkgs = pkgs;
      mobile.boot.stage-1.kernel = {
        package = kernel;
        modular = false;
        logo.logo = /nix/store/v9y22pldn3cndv29zcb1s7683p49ml5h-mobile-nixos-shiba-static-network/artwork/boot-logo.svg;
      };
      fileSystems."/" = { device = "none"; fsType = "tmpfs"; };
      boot.loader.grub.enable = false;
      system.stateVersion = "26.05";
    } ] ++ extra;
  };
  legacy = evaluate [ ];
  hasOption = legacy.options.mobile.boot.stage-1.kernel ? preserveNixOSRequirements;
  summarize = result: {
    requirements = builtins.length result.config.system.requiredKernelConfig;
    failures = map (entry: entry.message) (lib.filter (entry: !entry.assertion) result.config.assertions);
    modular = result.config.mobile.boot.stage-1.kernel.modular;
    kernel = result.config.boot.kernelPackages.kernel.drvPath;
  };
  preserved = { mobile.boot.stage-1.kernel.preserveNixOSRequirements = true; };
in {
  inherit hasOption;
  legacy = summarize legacy;
} // lib.optionalAttrs hasOption {
  valid = summarize (evaluate [ preserved ]);
  incompatible = summarize (evaluate [ preserved ({ config, ... }: {
    system.requiredKernelConfig = [ (config.lib.kernelConfig.isYes "BLK_DEV_BSG") ];
  }) ]);
}
