# SPDX-License-Identifier: GPL-2.0-only
{ config, lib, pkgs, shibaPhoshKeyboard, ... }:
let
  cfg = config.mobile.shiba.phosh;
  account = "handset";
  userEnv = {
    PHOSH_DEBUG = "fake-builtin";
    GSK_RENDERER = "cairo";
  };
  # The Phosh unit starts a session directly. Require a private password
  # file and an account with password authentication available.
  checkPassword = pkgs.writeShellScript "shiba-phosh-check-password" ''
    set -eu
    file=${lib.escapeShellArg cfg.hashedPasswordFile}
    test -f "$file" && test ! -L "$file" && test -s "$file" || exit 1
    case "$(${pkgs.coreutils}/bin/stat -c '%u:%a' "$file")" in
      0:400|0:600) ;;
      *) exit 1 ;;
    esac
    LC_ALL=C ${pkgs.shadow}/bin/passwd -S ${account} | ${pkgs.gnugrep}/bin/grep -q '^${account} P '
  '';
in {
  options.mobile.shiba.phosh = {
    enable = lib.mkEnableOption "Phosh on the Shiba software display";
    hashedPasswordFile = lib.mkOption {
      type = lib.types.addCheck lib.types.externalPath (path:
        !builtins.hasContext path && !lib.hasPrefix "/nix/store/" (toString (/. + path)));
      description = ''
        Absolute runtime path to a root-owned mode 0400 or 0600 file containing
        the handset user's password hash. Provision before first activation.
        With mutable users, later rotations use passwd on the device.
      '';
      example = "/var/lib/shiba-phosh/password.hash";
    };
  };

  config = lib.mkIf cfg.enable {
    users.users.${account} = {
      isNormalUser = true;
      homeMode = "0700";
      inherit (cfg) hashedPasswordFile;
    };

    services = {
      desktopManager.phosh = {
        enable = true;
        user = account;
        group = "users";
        phocConfig.outputs."Unknown-1".scale = 2;
        # Release GTK entry focus when switching between PIN and keyboard.
        package = pkgs.phosh.overrideAttrs (old: {
          patches = (old.patches or [ ]) ++ [ shibaPhoshKeyboard.focusPatch ];
        });
      };
      graphical-desktop.enable = lib.mkForce false;
      gnome = {
        core-shell.enable = lib.mkForce false;
        core-os-services.enable = lib.mkForce false;
        gnome-settings-daemon.enable = true;
      };
      accounts-daemon.enable = true;
      upower.enable = true;
      logind.settings.Login.HandlePowerKey = "ignore";
    };

    systemd = {
      defaultUnit = "graphical.target";
      packages = [ pkgs.gnome-session ];
      user.units = shibaPhoshKeyboard.systemd.user.units;
      services."getty@tty1".enable = false;
      services."autovt@tty1".enable = false;
      services.phosh = {
        restartIfChanged = false;
        serviceConfig.ExecCondition = "+${checkPassword}";
        environment = userEnv // {
          PHOC_DEBUG = "fake-builtin";
          WLR_RENDERER = "pixman";
        };
      };
      # gnome-session starts the shell and applications as user units.
      user.settings.Manager.DefaultEnvironment = lib.mapAttrsToList (k: v: "${k}=${v}") userEnv;
    };

    i18n.inputMethod.enable = true;
    hardware.graphics.enable = true;
    security.polkit.enable = true;
    environment.pathsToLink = [ "/share/gnome-session" ];
    environment.systemPackages = [
      pkgs.gnome-session pkgs.gnome-text-editor pkgs.adwaita-icon-theme pkgs.hicolor-icon-theme
      shibaPhoshKeyboard.adapter shibaPhoshKeyboard.keyboard
      pkgs.gnome-themes-extra pkgs.xdg-user-dirs pkgs.xdg-utils
    ];
    fonts.packages = [ pkgs.cantarell-fonts pkgs.dejavu_fonts pkgs.noto-fonts-color-emoji ];

    programs.dconf = {
      enable = true;
      profiles.user.databases = lib.mkMerge [ shibaPhoshKeyboard.programs.dconf.profiles.user.databases [{
        settings = {
          "org/gnome/desktop/session".idle-delay = lib.gvariant.mkUint32 180;
          "org/gnome/desktop/screensaver" = {
            lock-enabled = true;
            lock-delay = lib.gvariant.mkUint32 0;
          };
          "org/gnome/settings-daemon/plugins/power" = {
            power-button-action = "nothing";
            sleep-inactive-ac-type = "nothing";
            sleep-inactive-battery-type = "nothing";
          };
          "sm/puri/phosh".enable-suspend = false;
          "sm/puri/phosh/lockscreen".require-unlock = true;
        };
        locks = [
          "/sm/puri/phosh/enable-suspend"
          "/org/gnome/desktop/screensaver/lock-enabled"
          "/org/gnome/settings-daemon/plugins/power/power-button-action"
          "/org/gnome/settings-daemon/plugins/power/sleep-inactive-ac-type"
          "/org/gnome/settings-daemon/plugins/power/sleep-inactive-battery-type"
          "/sm/puri/phosh/lockscreen/require-unlock"
        ];
      }] ];
    };
  };
}
