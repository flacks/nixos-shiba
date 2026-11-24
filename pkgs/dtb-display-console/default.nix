{ lib, stdenv, dtc, python3, baseDtb, baseIndex ? 3 }:

assert stdenv.buildPlatform.system == "aarch64-linux";
assert stdenv.hostPlatform.system == "aarch64-linux";

# The signed bundle carries several base trees; ABL booted index 3 on this
# MP1.0 board and release. Merge into exactly that tree, not the bundle.
stdenv.mkDerivation {
  pname = "shiba-display-console-dtb";
  version = "1";
  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ./shiba-display-console.dts
      ../../tests/display-console-dtb.py
    ];
  };
  strictDeps = true;
  nativeBuildInputs = [ dtc python3 ];
  dontConfigure = true;
  dontPatchShebangs = true;
  buildPhase = ''
    runHook preBuild
    dtc -I dts -O dtb -@ -o shiba-display-console.dtbo pkgs/dtb-display-console/shiba-display-console.dts
    ${python3}/bin/python3 - ${baseDtb} ${toString baseIndex} <<'EOF'
    import struct, sys
    blob = open(sys.argv[1], "rb").read()
    cursor = 0
    for _ in range(int(sys.argv[2]) + 1):
        assert blob[cursor:cursor + 4] == b"\xd0\x0d\xfe\xed", "not an FDT"
        size = struct.unpack_from(">I", blob, cursor + 4)[0]
        tree = blob[cursor:cursor + size]
        cursor += size
    open("base.dtb", "wb").write(tree)
    EOF
    fdtoverlay -i base.dtb -o merged-console.dtb shiba-display-console.dtbo
    runHook postBuild
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    python3 tests/display-console-dtb.py ${baseDtb} shiba-display-console.dtbo \
      --merged merged-console.dtb
    runHook postCheck
  '';
  installPhase = ''
    runHook preInstall
    install -Dm644 merged-console.dtb "$out/dtb"
    install -Dm644 shiba-display-console.dtbo "$out/shiba-display-console.dtbo"
    runHook postInstall
  '';
}
