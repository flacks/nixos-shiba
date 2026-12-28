# SPDX-License-Identifier: GPL-2.0-only
{ config, lib, pkgs, shibaPhoshKeyboard, ... }:
let
  cfg = config.mobile.shiba.phosh;
  account = cfg.user;
  userEnv = {
    PHOSH_DEBUG = "fake-builtin";
    GSK_RENDERER = "cairo";
  };
  # A new user has no password until the owner runs passwd over USB.
  # Keep the direct session closed for locked and passwordless accounts.
  checkPassword = pkgs.writeShellScript "shiba-phosh-check-password" ''
    set -eu
    LC_ALL=C ${pkgs.shadow}/bin/passwd -S ${account} | ${pkgs.gnugrep}/bin/grep -q '^${account} P '
  '';
in {
  options.mobile.shiba.phosh = {
    enable = lib.mkEnableOption "Phosh on the Shiba software display";
    user = lib.mkOption {
      type = lib.types.addCheck (lib.types.strMatching "[a-z_][a-z0-9_-]{0,30}") (name: name != "root");
      default = "handset";
      description = "Local account for the Phosh session.";
    };
    administrator = lib.mkEnableOption "password-protected sudo for the Phosh user";
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = config.users.mutableUsers;
      message = "The Shiba handset password is managed on the device with passwd.";
    }];
    users.users.${account} = {
      isNormalUser = true;
      extraGroups = lib.optional cfg.administrator "wheel";
      homeMode = "0700";
      initialHashedPassword = "!";
    };

    security.sudo = lib.mkIf cfg.administrator {
      enable = true;
      wheelNeedsPassword = true;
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
      # With USER_NS disabled, UPower exits before exec with status 217.
      # Retain the rest of the packaged service's sandbox.
      services.upower.serviceConfig.PrivateUsers =
        lib.mkIf (config.mobile.boot.stage-1.kernel.package.config.isNo "USER_NS") false;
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
      pkgs.gnome-session pkgs.gnome-console pkgs.gnome-text-editor pkgs.adwaita-icon-theme pkgs.hicolor-icon-theme
      shibaPhoshKeyboard.adapter shibaPhoshKeyboard.keyboard
      pkgs.gnome-themes-extra pkgs.xdg-user-dirs pkgs.xdg-utils
    ];
    fonts.packages = [ pkgs.cantarell-fonts pkgs.dejavu_fonts pkgs.noto-fonts-color-emoji ];

    programs.dconf = {
      enable = true;
      profiles.user.databases = lib.mkMerge [ shibaPhoshKeyboard.programs.dconf.profiles.user.databases [{
        settings = {
          # Phosh gates the lock screen keyboard button on this preference.
          # Keep it available even when docking would turn the keyboard off.
          "org/gnome/desktop/a11y/applications".screen-keyboard-enabled = true;
          "org/gnome/desktop/session".idle-delay = lib.gvariant.mkUint32 180;
          "org/gnome/desktop/screensaver" = {
            lock-enabled = true;
            lock-delay = lib.gvariant.mkUint32 0;
          };
          "org/gnome/settings-daemon/plugins/power" = {
            # Phosh maps the default 30% idle level to just 140/3514
            # on Shoreline. Keep the selected level until screen blanking.
            idle-dim = false;
            power-button-action = "nothing";
            sleep-inactive-ac-type = "nothing";
            sleep-inactive-battery-type = "nothing";
          };
          "sm/puri/phosh".enable-suspend = false;
          "sm/puri/phosh/lockscreen".require-unlock = true;
        };
        locks = [
          "/org/gnome/desktop/a11y/applications/screen-keyboard-enabled"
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
