# SPDX-License-Identifier: GPL-2.0-only
# Keep the source pin and compatibility edits separate from the boot profiles.
{ fetchzip, runtime, target }:
let
  rev = "0f4cb276261d7a272c2e96b5c3b2cd98241ea76d";
  files = fetchzip {
    name = "shiba-bcm4398-source";
    url = "https://gitlab.com/api/v4/projects/GrapheneOS%2Fkernel_pixel_6.1/repository/archive.tar.gz?sha=${rev}&path=private%2Fgoogle-modules%2Fwlan%2Fbcm4398";
    extension = "tar.gz";
    hash = "sha256-rFsUHSFW9fgK/AbjWVepcpUuSYKeau8VctzQyWSP41M=";
  };
in
assert !runtime || builtins.hashFile "sha256" ./runtime.patch ==
  "2c08fda73e5b83b47de33373caef55051e12d0bce5f26e3df662e9697746084e";
''
    target=${target}
    test ! -e "$target"
    cp -r ${files}/private/google-modules/wlan/bcm4398 "$target"
    chmod -R u+w "$target"
    patch -d "$target" -p1 --fuzz=0 < ${./compat.patch}
  '' + (if runtime then ''
    patch -d "$target" -p1 --fuzz=0 < ${./runtime.patch}
    patch -d "$target" -p1 --fuzz=0 < ${./dhd-client.patch}
    patch -d "$target" -p1 --fuzz=0 < ${./dhd-attach-cleanup.patch}
    patch -d "$target" -p1 --fuzz=0 < ${./privacy.patch}
    patch -d "$target" -p1 --fuzz=0 < ${./dhd-attach.patch}
    patch -d "$target" -p1 --fuzz=0 < ${./dhd-country.patch}
    patch -d "$target" -p1 --fuzz=0 < ${./dhd-lifecycle.patch}
    patch -d "$target" -p1 --fuzz=0 < ${./dhd-tx.patch}
    patch -d "$target" -p1 --fuzz=0 < ${./dhd-station.patch}
  '' else "")
