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
  cfg = evaluate { enable = true; };
  off = evaluate { };
  daily = evaluate { enable = true; user = "operator"; administrator = true; };
  badName = name: !(builtins.tryEval (evaluate { user = name; }).mobile.shiba.phosh.user).success;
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
assert cfg.mobile.boot.stage-1.kernel.package.config.isNo "MODULES";
assert cfg.system.activationScripts.modprobe.text == "";
assert off.system.activationScripts.modprobe.text == "";
assert cfg.boot.modprobeConfig.enable;
assert builtins.all (assertion: assertion.assertion) cfg.assertions;
assert steady cfg == steady off && !cfg.networking.networkmanager.enable;
assert cfg.networking.useNetworkd && cfg.services.openssh.enable && !cfg.services.openssh.settings.PasswordAuthentication;
assert user.isNormalUser && user.extraGroups == [] && cfg.users.mutableUsers;
assert daily.services.desktopManager.phosh.user == "operator";
assert daily.systemd.services.phosh.serviceConfig.User == "operator";
assert !(daily.users.users ? handset) && daily.users.users.operator.isNormalUser;
assert daily.users.users.operator.extraGroups == [ "wheel" ];
assert daily.users.users.operator.initialHashedPassword == "!";
assert daily.security.sudo.enable && daily.security.sudo.wheelNeedsPassword;
assert steady daily == steady cfg;
assert builtins.all badName [ "root" "-flag" "bad name" "a;b" ];
assert cfg.mobile.boot.stage-1.kernel.package.config.isNo "USER_NS";
assert !cfg.systemd.services.upower.serviceConfig.PrivateUsers;
assert user.initialHashedPassword == "!" && user.hashedPasswordFile == null;
assert user.password == null && user.initialPassword == null && user.hashedPassword == null;
assert phosh.enable && phosh.user == "handset" && phosh.phocConfig.outputs."Unknown-1".scale == 2;
assert builtins.match ".*phosh-wvkbd-input-method-monitor.*-H 320 -L 180.*"
  cfg.systemd.user.units."mobi.phosh.OSK.service".text != null;
assert cfg.services.getty.autologinUser == null && !cfg.systemd.services."getty@tty1".enable;
assert cfg.services.logind.settings.Login.HandlePowerKey == "ignore";
assert svc.environment.WLR_RENDERER == "pixman" && svc.environment.PHOC_DEBUG == "fake-builtin";
assert cfg.systemd.user.settings.Manager.DefaultEnvironment == [ "GSK_RENDERER=cairo" "PHOSH_DEBUG=fake-builtin" ];
assert db.settings."org/gnome/desktop/a11y/applications".screen-keyboard-enabled;
assert builtins.elem "/org/gnome/desktop/a11y/applications/screen-keyboard-enabled" db.locks;
assert builtins.any (item:
  (item.settings."mobi/phosh/osk".ignore-hw-keyboards or false)
  && builtins.elem "/mobi/phosh/osk/ignore-hw-keyboards" item.locks
) cfg.programs.dconf.profiles.user.databases;
assert builtins.match ".*Restart=always.*" cfg.systemd.user.units."mobi.phosh.OSK.service".text != null;
assert power.power-button-action == "nothing";
assert builtins.elem "/org/gnome/settings-daemon/plugins/power/power-button-action" db.locks;
assert db.settings."org/gnome/desktop/screensaver".lock-delay.value == 0;
assert !power.idle-dim;
assert !(builtins.elem "/org/gnome/settings-daemon/plugins/power/idle-dim" db.locks);
assert db.settings."org/gnome/desktop/session".idle-delay.value == 180;
assert power.sleep-inactive-ac-type == "nothing" && power.sleep-inactive-battery-type == "nothing";
assert db.settings."sm/puri/phosh/lockscreen".require-unlock && db.settings."org/gnome/desktop/screensaver".lock-enabled;
assert builtins.elem "/sm/puri/phosh/lockscreen/require-unlock" db.locks;
assert builtins.elem "gnome-text-editor" (map (p: p.pname or "") cfg.environment.systemPackages);
assert builtins.elem "/sm/puri/phosh/enable-suspend" db.locks;
assert !db.settings."sm/puri/phosh".enable-suspend;
assert builtins.isString svc.serviceConfig.ExecCondition;
assert builtins.isString cfg.system.build.toplevel.drvPath;
"Shiba Phosh profile and console recovery policy passed"
