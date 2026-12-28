{ config, lib, pkgs, ... }:
let
  stage1 = config.mobile.boot.stage-1;
  cfg = stage1.shibaPhysicalRoot;
  devices = config.boot.initrd.luks.devices;
  kernel = stage1.kernel.package;
  touchUnlock = stage1.luks.passwordInput == "gui-or-ssh";
  source = "/dev/disk/by-partlabel/nixos-root";
  legacy = "7.3.0-rc7-shiba-mobile-root1";
  stable = touchUnlock && cfg.developmentUnlock && kernel.version == "7.3.11";
  release = if stable then "7.3.11-shiba-mobile-root1" else legacy;
  task = ./stage-1/tasks/shiba-physical-root-task.rb;
in {
  options.mobile.boot.stage-1.shibaPhysicalRoot = {
    developmentUnlock = lib.mkEnableOption "development-only KeyMint root unlock with passphrase recovery";
    enable = lib.mkEnableOption "reviewed Shiba GPT verification before physical LUKS root unlock";
    layoutDigest = lib.mkOption {
      type = lib.types.nullOr (lib.types.strMatching "[0-9a-f]{64}");
      default = null;
      description = "Canonical fingerprint of separately validated and reviewed proposed GPT copies.";
    };
    helperSeconds = lib.mkOption {
      type = lib.types.ints.between 1 30;
      default = 15;
      description = "Maximum lifetime of each owned metadata or grant helper while PID 1 feeds the watchdog.";
    };
  };
  config = lib.mkIf cfg.enable {
    # A built-in-only kernel has no /proc/sys/kernel/modprobe. Keep kmod
    # and the built-in metadata available for userspace driver lookup.
    system.activationScripts.modprobe.text =
      lib.mkIf (kernel.config.isNo "MODULES") (lib.mkForce "");

    assertions = [
      {
        assertion = config.mobile.device.name == "google-shiba" && stage1.enable &&
          stage1.stage == 1 && !stage1.standaloneRecovery;
        message = "Physical Shiba root requires google-shiba stage 1 system boot.";
      }
      {
        assertion = !stage1.ramRoot.enable &&
          (if touchUnlock then stage1.gui.enable
           else !stage1.gui.enable && stage1.luks.passwordInput == "ssh");
        message = "Physical Shiba root requires SSH or on-screen unlock with authenticated SSH fallback.";
      }
      {
        assertion = if !cfg.developmentUnlock then !(stage1.luks.unlockProviders ? mobile-root)
          else touchUnlock && builtins.attrNames devices == [ "mobile-root" ] &&
            devices.mobile-root.fallbackToPassword && !devices.mobile-root.bypassWorkqueues &&
            (stage1.bootConfig.shibaDevelopmentRoot.enabled or false) &&
            stage1.bootConfig.luksUnlockProviders == {
              mobile-root = {
                command = [ "/bin/sh" "/etc/boot/shiba-keymint-root.sh" "open" ];
                mounts = [ ];
              };
            };
        message = "Shiba does not yet have a qualified hardware unlock provider.";
      }
      {
        assertion = stage1.ssh.enable && stage1.ssh.authorizedKeys != [ ] &&
          !stage1.ssh.allowUnauthenticated && stage1.ssh.retireWithCgroup;
        message = "Physical Shiba root requires authenticated SSH with owned session retirement.";
      }
      {
        assertion = stage1.shibaWatchdog.enable;
        message = "Physical Shiba root requires the qualified PID 1 watchdog handoff.";
      }
      {
        assertion = cfg.layoutDigest != null;
        message = "Physical Shiba root requires a reviewed GPT layout digest.";
      }
      {
        assertion = devices ? mobile-root && devices.mobile-root.device == source &&
          !devices.mobile-root.allowDiscards;
        message = "Physical Shiba root requires mobile-root from nixos-root without discards.";
      }
      {
        assertion = config.fileSystems."/".device == "/dev/mapper/mobile-root" &&
          config.fileSystems."/".fsType == "ext4" && !config.fileSystems."/".autoFormat &&
          !config.fileSystems."/".autoResize && !config.boot.growPartition;
        message = "Physical Shiba root requires the fixed mobile-root ext4 filesystem without automatic formatting or resizing.";
      }
      {
        assertion = kernel.modDirVersion == release && kernel.config.isYes "SHIBA_UFS_ROOT_WRITE" &&
          !(kernel.config.isYes "SHIBA_UFS_READ_ONLY");
        message = "Physical Shiba root requires its reviewed provisioned-root kernel.";
      }
      {
        assertion = !touchUnlock ||
          lib.all kernel.config.isYes [
            "DRM_SIMPLEDRM" "SHIBA_DISPLAY_TRIGGER_UNMASK" "INPUT_EVDEV"
            "TOUCHSCREEN_GOODIX_BERLIN_SPI" "REGULATOR_S2MPG14"
            "SHIBA_SPI_ADAPTER" "SHIBA_DSIM_BRIGHTNESS"
          ];
        message = "Shiba on-screen unlock requires the built-in display, touch and power drivers.";
      }
    ];
    mobile.boot.stage-1 = {
      # Embed a single permitted release in each variant of the root task.
      tasks = [ (if stable then pkgs.writeText "shiba-physical-root-task.rb"
        (builtins.replaceStrings [ legacy ] [ release ] (builtins.readFile task))
        else task) ];
      bootConfig.shibaPhysicalRoot = {
        enabled = true;
        inherit (cfg) layoutDigest helperSeconds;
        kernelRelease = release;
      };
    };
  };
}
