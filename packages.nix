{ inputs }:
let
  pkgs = import inputs.nixpkgs {
    system = "aarch64-linux";
    overlays = [ (import ./nix/kernel-ccache-overlay.nix { }) ];
  };
  watchdogKernel = configFile: configOnly:
    (pkgs.callPackage ./pkgs/kernel {
      kernelSrc = inputs.linux-shiba;
      inherit configOnly configFile;
    }).overrideAttrs (old: {
      postConfigure = (old.postConfigure or "") + ''
        python3 ${./pkgs/kernel/verify-watchdog-core-config.py} .config
      '';
    });
in {
  ufs-image-receiver = pkgs.callPackage ./pkgs/ufs-image-receiver { };
  ufs-filesystem-worker = pkgs.callPackage ./pkgs/ufs-filesystem-worker { };
  ufs-image-restore-worker = pkgs.callPackage ./pkgs/ufs-image-restore-worker { };
  crypto-debug-utils = pkgs.callPackage ./pkgs/crypto-debug-utils {
    mobileNixosSrc = inputs.mobile-nixos;
  };
  kernel-config = pkgs.callPackage ./pkgs/kernel { kernelSrc = inputs.linux-shiba; };
  kernel = pkgs.callPackage ./pkgs/kernel {
    kernelSrc = inputs.linux-shiba;
    configOnly = false;
  };
  kernel-watchdog-core-config = watchdogKernel ./pkgs/kernel/config-watchdog-core true;
  kernel-watchdog-core = watchdogKernel ./pkgs/kernel/config-watchdog-core false;
  kernel-watchdog-trace-config = watchdogKernel ./pkgs/kernel/config-watchdog-trace true;
  kernel-watchdog-trace = watchdogKernel ./pkgs/kernel/config-watchdog-trace false;
  kernel-crypto-ram-config = watchdogKernel ./pkgs/kernel/config-crypto-ram true;
  kernel-crypto-ram = watchdogKernel ./pkgs/kernel/config-crypto-ram false;
}
