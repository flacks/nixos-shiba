{ nixpkgs, mobileSource, retireWithCgroup ? false }:
let
  pkgs = import nixpkgs { system = "x86_64-linux"; };
  inherit (pkgs) lib;
  option = type: default: lib.mkOption { inherit type default; };
  boundary.options = {
    assertions = option (lib.types.listOf lib.types.anything) [ ];
    boot.specialFileSystems = option (lib.types.attrsOf lib.types.anything) { };
    mobile.device.name = option lib.types.str "google-shiba";
    mobile.boot.stage-1 = {
      networking = option (lib.types.attrsOf lib.types.anything) { enable = true; IP = "172.16.88.2"; };
      bootConfig = option (lib.types.attrsOf lib.types.anything) { };
      tasks = option (lib.types.listOf lib.types.anything) [ ];
      contents = option (lib.types.listOf lib.types.anything) [ ];
      extraUtils = option (lib.types.listOf lib.types.anything) [ ];
    };
  };
  result = lib.evalModules {
    specialArgs = { inherit pkgs; };
    modules = [ boundary (mobileSource + "/modules/initrd-ssh.nix") {
      mobile.boot.stage-1.ssh = { enable = true; authorizedKeys = [ "test-public-key" ]; inherit retireWithCgroup; };
    } ];
  };
  task = builtins.head result.config.mobile.boot.stage-1.tasks;
in {
  specialFileSystems = result.config.boot.specialFileSystems;
  bootConfig = result.config.mobile.boot.stage-1.bootConfig;
  taskCode = if builtins.isPath task then builtins.readFile task else task.text;
  startScript = (builtins.head (lib.filter (entry: entry.symlink == "/stage1-sshd")
    result.config.mobile.boot.stage-1.contents)).object.text;
}
