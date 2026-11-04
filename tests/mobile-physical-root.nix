{ inputs, repository, mobileSource, dtb, authorizedKey, configuration ? { }, profile ? "physical-root", includeProducts ? false }:
let
  e = import (repository + "/nix/evaluate-shiba.nix") {
    inherit inputs mobileSource dtb configuration profile;
    authorizedKeys = [ (builtins.readFile authorizedKey) ];
    rootLayoutDigest = builtins.concatStringsSep "" (builtins.genList (_: "a") 64);
  };
  c = e.config;
in {
  enabled = c.mobile.boot.stage-1.shibaPhysicalRoot.enable;
  policy = c.mobile.boot.stage-1.bootConfig.shibaPhysicalRoot or null;
  ramRoot = c.mobile.boot.stage-1.ramRoot.enable;
  source = c.boot.initrd.luks.devices.mobile-root.device;
  discards = c.boot.initrd.luks.devices.mobile-root.allowDiscards;
  root = c.fileSystems."/";
  tasks = map toString c.mobile.boot.stage-1.tasks;
  failures = map (entry: entry.message) (builtins.filter (entry: !entry.assertion) c.assertions);
  kernel = c.mobile.boot.stage-1.kernel.package.drvPath;
} // (if !includeProducts then { } else {
  initrd = { drv = c.system.build.initialRamdisk.drvPath; out = c.system.build.initialRamdisk.outPath; };
  system = { drv = c.system.build.toplevel.drvPath; out = c.system.build.toplevel.outPath; };
})
