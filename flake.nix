{
  description = "Pixel 8 (Shiba/Zuma) Mobile NixOS driver bring-up";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/a5fc1be5b6c2d0c934143b57363aef9a15cce508";
    # Share the tested Phosh keyboard recipe without evaluating another phone's system.
    instantnoodle-ui = {
      url = "git+https://git.4ray.co/jean/nixos-instantnoodle.git?ref=refs/heads/master&rev=d9a9c04a883ebe47b1ca26b42561c72f968c018e&shallow=1";
      flake = false;
    };
    wvkbd = {
      url = "git+https://git.4ray.co/jean/wvkbd.git?ref=refs/heads/master&rev=51e77396e70098fe45d7d3ad1183e90807ddd786";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    linux-shiba = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba/bringup&shallow=1";
      flake = false;
    };
    # Includes the board drivers and fixes through Linux 7.3.11.
    linux-shiba-stable = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba-stable&rev=5490a12460faa427fb20f8640ef6d7c9b79ad9f9&shallow=1";
      flake = false;
    };
    # Display-console slice: the handoff probe, the bounded trigger unmask and
    # the Kconfig that admits DRM beside the probe. Kept separate from
    # `linux-shiba` so the qualified root input does not move.
    linux-shiba-display = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba/display-handoff-probe&rev=09ac6006529185153917d191df04bb463337e522&shallow=1";
      flake = false;
    };
    linux-shiba-root = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba/bringup&rev=537cbff09c2b88ca5301ec82b6b6bcdc2b01a4bd&shallow=1";
      flake = false;
    };
    linux-shiba-gpt = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba/bringup&rev=2f4e509e7de57bdc30f55d68fb8fd2c6267e1cd0&shallow=1";
      flake = false;
    };
    linux-shiba-gpt-repair = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba/bringup&rev=ae98a265d982994ad617b705ecdfa863327c5b6a&shallow=1";
      flake = false;
    };
    linux-shiba-gpt-rollback = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba/bringup&rev=05d5e077f3e2624cd8b78b33c0585e897b8dc937&shallow=1";
      flake = false;
    };
    linux-shiba-gpt-header-first = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba/bringup&rev=d508f3cebfe295d9dc6323f861d4f2903e216d43&shallow=1";
      flake = false;
    };
    linux-shiba-gpt-primary-header-pilot = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba/bringup&rev=72831449e55b4dacab07d9f0860f59783f1b96ba&shallow=1";
      flake = false;
    };
    linux-shiba-reboot = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba/bringup&rev=ae98a265d982994ad617b705ecdfa863327c5b6a&shallow=1";
      flake = false;
    };
    linux-shiba-selector-control = {
      url = "git+https://git.4ray.co/jean/linux-shiba.git?ref=refs/heads/shiba/bringup&rev=c1b5014b49cba224e34f26d0bf0fa20f5f002315&shallow=1";
      flake = false;
    };
    mobile-nixos = {
      url = "git+https://git.4ray.co/jean/mobile-nixos.git?ref=refs/heads/master&rev=b9bc743005dc255246268bac25fcd6d0bd627e9e";
      flake = false;
    };
  };
  outputs = inputs@{ nixpkgs, ... }: {
    packages = nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ] (system:
      let
        pkgs = import nixpkgs { inherit system; };
        # RAM outputs contain only public DHD sources. Private inputs are
        # handled separately by the workstation RAM image builder.
        ramDriver = name: patches: pkgs.runCommand name {
          nativeBuildInputs = [ pkgs.patch ];
        } ((import ./pkgs/bcm4398/source.nix {
          inherit (pkgs) fetchzip;
          runtime = true;
          target = "$out";
        }) + ''
          ${nixpkgs.lib.concatMapStringsSep "\n" (p: "patch -d \"$out\" -p1 --fuzz=0 < ${p}") patches}
        '');
      in
      nixpkgs.lib.optionalAttrs (system == "aarch64-linux") (import ./packages.nix { inherit inputs; }) // {
        bcm4398-ram-source = ramDriver "shiba-bcm4398-ram-source" [ ./pkgs/bcm4398/shiba-ram-attach.patch ];
        bcm4398-ram-radio = ramDriver "shiba-bcm4398-ram-radio" [ ./pkgs/bcm4398/shiba-ram-radio.patch ];
        bcm4398-ram-station = ramDriver "shiba-bcm4398-ram-station" [
          ./pkgs/bcm4398/shiba-ram-radio.patch
          ./pkgs/bcm4398/shiba-ram-carrier.patch
        ];
        shiba-stock-boot-audit = pkgs.writeShellApplication {
          name = "shiba-stock-boot-audit";
          runtimeInputs = with pkgs; [ android-tools dtc openssh openssl python3 ];
          text = ''exec python3 -I -B ${./tools/shiba-stock-boot-audit.py} "$@"'';
        };
        shiba-v4-platform-ramdisk = pkgs.writeShellApplication {
          name = "shiba-v4-platform-ramdisk";
          runtimeInputs = with pkgs; [ android-tools coreutils lz4 python3 ];
          text = let
            source = pkgs.linkFarm "shiba-v4-platform-ramdisk-source" [
              { name = "__main__.py"; path = ./tools/shiba-v4-platform-ramdisk.py; }
              { name = "shiba_mobile_ramdisk.py"; path = ./tools/shiba_mobile_ramdisk.py; }
            ];
          in ''exec python3 -I -B ${source} "$@"'';
        };
      });
    checks.x86_64-linux = let
      pkgs = nixpkgs.legacyPackages.x86_64-linux;
      tests = inputs.instantnoodle-ui + "/system/mobile/tests";
    in {
      phosh-keyboard-visibility = import (tests + "/phosh-keyboard-visibility.nix") { inherit inputs pkgs; };
      phosh-entry-im = import (tests + "/phosh-entry-im-test.nix") {
        pkgs = pkgs // { wvkbd = (import ./nix/phosh-keyboard.nix { inherit inputs pkgs; }).keyboard; };
      };
    };
    devShells = nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ] (system:
      let pkgs = import nixpkgs { inherit system; }; in {
        default = pkgs.mkShell { packages = with pkgs; [ android-tools dtc lz4 python3 git ]; };
        firmware-analysis = pkgs.mkShell {
          packages = [ (pkgs.python3.withPackages (p: [ p.unicorn p.capstone ])) ];
        };
      });
  };
}
