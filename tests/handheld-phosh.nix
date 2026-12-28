# SPDX-License-Identifier: GPL-2.0-only
let
  flake = builtins.getFlake ("git+file://" + builtins.getEnv "PWD" + "?shallow=1");
  evaluate = opts: (import ../nix/evaluate-shiba.nix {
    inherit (flake) inputs;
    profile = "physical-root-touch";
    stableHandheld = true;
    authorizedKeys = [ (builtins.readFile (builtins.getEnv "SHIBA_PUBLIC_KEY")) ];
    rootLayoutDigest = builtins.concatStringsSep "" (builtins.genList (_: "a") 64);
    configuration = {
      imports = [ ../profiles/handheld-development-root.nix ../modules/shiba-phosh.nix ];
      mobile.shiba.phosh = opts;
    };
  }).config;
  cfg = evaluate { enable = true; hashedPasswordFile = "/var/lib/shiba-phosh/password.hash"; };
  off = evaluate {};
  invalid = attrs: !(builtins.tryEval (evaluate ({ enable = true; } // attrs)).users.users.handset.hashedPasswordFile).success;
  user = cfg.users.users.handset;
  phosh = cfg.services.desktopManager.phosh;
  svc = cfg.systemd.services.phosh;
  db = builtins.head cfg.programs.dconf.profiles.user.databases;
  power = db.settings."org/gnome/settings-daemon/plugins/power";
  steady = c: {
    inherit (c.services.openssh) enable settings openFirewall;
    inherit (c.networking) useDHCP useNetworkd;
    networkManager = c.networking.networkmanager.enable;
    usb = c.systemd.network.networks."10-shiba-usb".address;
    firewall = c.networking.firewall.interfaces.usb0.allowedTCPPorts;
    recovery = c.boot.initrd.luks.devices.mobile-root.fallbackToPassword;
    boot = c.mobile.boot.stage-1.bootConfig.shibaDevelopmentRoot.enabled;
    keys = c.users.users.root.openssh.authorizedKeys.keys;
  };
in
assert !off.services.desktopManager.phosh.enable && !(off.users.users ? handset);
assert builtins.all (assertion: assertion.assertion) cfg.assertions;
assert steady cfg == steady off && !cfg.networking.networkmanager.enable;
assert cfg.networking.useNetworkd && cfg.services.openssh.enable && !cfg.services.openssh.settings.PasswordAuthentication;
assert user.isNormalUser && user.extraGroups == [] && user.hashedPasswordFile == "/var/lib/shiba-phosh/password.hash";
assert user.password == null && user.initialPassword == null && user.hashedPassword == null;
assert phosh.enable && phosh.user == "handset" && phosh.phocConfig.outputs."Unknown-1".scale == 2;
assert builtins.match ".*phosh-wvkbd-input-method-monitor.*-H 320 -L 180.*"
  cfg.systemd.user.units."mobi.phosh.OSK.service".text != null;
assert cfg.services.getty.autologinUser == null && !cfg.systemd.services."getty@tty1".enable;
assert cfg.services.logind.settings.Login.HandlePowerKey == "ignore";
assert svc.environment.WLR_RENDERER == "pixman" && svc.environment.PHOC_DEBUG == "fake-builtin";
assert cfg.systemd.user.settings.Manager.DefaultEnvironment == [ "GSK_RENDERER=cairo" "PHOSH_DEBUG=fake-builtin" ];
assert power.sleep-inactive-ac-type == "nothing" && power.sleep-inactive-battery-type == "nothing";
assert db.settings."sm/puri/phosh/lockscreen".require-unlock && db.settings."org/gnome/desktop/screensaver".lock-enabled;
assert builtins.elem "/sm/puri/phosh/lockscreen/require-unlock" db.locks;
assert builtins.elem "gnome-text-editor" (map (p: p.pname or "") cfg.environment.systemPackages);
assert invalid { hashedPasswordFile = "relative"; };
assert invalid { hashedPasswordFile = "/nix/store/dummy"; };
assert invalid { hashedPasswordFile = "/var/../nix/store/dummy"; };
assert invalid { hashedPasswordFile = ./handheld-phosh.nix; };
assert invalid { };
assert builtins.elem "/sm/puri/phosh/enable-suspend" db.locks;
assert !db.settings."sm/puri/phosh".enable-suspend;
assert builtins.isString svc.serviceConfig.ExecCondition;
assert builtins.isString cfg.system.build.toplevel.drvPath;
"Shiba Phosh profile and console recovery policy passed"
