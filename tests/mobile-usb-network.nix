{ inputs, mobileSource, dtb, authorizedKey }:
let
  e = import ../nix/evaluate-shiba.nix {
    inherit inputs mobileSource dtb;
    authorizedKeys = [ (builtins.readFile authorizedKey) ];
  };
  c = e.config;
in {
  # Test the generated file that networkd actually reads, against its kernel.
  unit = c.systemd.network.units."10-shiba-usb.network".text;
  packetSockets = c.boot.kernelPackages.kernel.config.isYes "PACKET";
}
