{ inputs }:
let
  pkgs = import inputs.nixpkgs {
    system = "aarch64-linux";
    overlays = [ (import ./nix/kernel-ccache-overlay.nix { }) ];
  };
  watchdogKernel = configOnly:
    (pkgs.callPackage ./pkgs/kernel {
      kernelSrc = inputs.linux-shiba;
      inherit configOnly;
      configFile = ./pkgs/kernel/config-watchdog-core;
    }).overrideAttrs (old: {
      postConfigure = (old.postConfigure or "") + ''
        python3 ${./pkgs/kernel/verify-watchdog-core-config.py} .config
      '';
    });
in {
  kernel-config = pkgs.callPackage ./pkgs/kernel { kernelSrc = inputs.linux-shiba; };
  kernel = pkgs.callPackage ./pkgs/kernel {
    kernelSrc = inputs.linux-shiba;
    configOnly = false;
  };
  kernel-watchdog-core-config = watchdogKernel true;
  kernel-watchdog-core = watchdogKernel false;
}
