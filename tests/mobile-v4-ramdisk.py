from pathlib import Path
import runpy
import stat
import unittest


mobile = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/shiba_mobile_ramdisk.py"))
read = mobile["read_archive"]
split = mobile["split_mobile"]


def entry(path, mode, data=b"", *, inode=1, links=1, crc=False):
    name = path.encode() + b"\0"
    fields = (inode, mode, 10, 20, links, 30, len(data), 1, 2, 0, 0, len(name), sum(data) if crc else 0)
    header = (b"070702" if crc else b"070701") + "".join(f"{v:08x}" for v in fields).encode()
    prefix = header + name
    raw = prefix + bytes(-len(prefix) % 4) + data
    return raw + bytes(-len(raw) % 4)


def archive(extra=()):
    util = "nix/store/test-utils/bin/"
    modules = "nix/store/test-modules/lib/modules"
    init = "nix/store/test-init"
    link = stat.S_IFLNK | 0o777
    file = stat.S_IFREG | 0o755
    records = [entry("init", link, ("/" + init).encode(), crc=True),
               entry("lib/modules", link, ("/" + modules).encode()),
               entry("bin/sh", link, ("/" + util + "sh").encode()),
               entry(modules, stat.S_IFDIR | 0o755), entry(init, file, b"fixture init")]
    records.extend(entry(util + app, file, b"fixture") for app in ("sh", "ln", "mv", "busybox", "readlink"))
    return b"".join([*records, *extra, entry("TRAILER!!!", 0)])


class MobileRamdisk(unittest.TestCase):
    def test_only_init_changes_and_its_crc_survives(self):
        original, trailer = read(archive())
        early, store, report = split(archive())
        generic, gt = read(early)
        closure, ct = read(store)
        self.assertEqual((gt, ct), (trailer, trailer))
        self.assertEqual((len(generic), len(closure)), (report["generic_entries"], report["store_entries"]))
        self.assertFalse(generic.keys() & closure.keys())
        combined = {**generic, **closure}
        self.assertEqual(combined.keys(), original.keys())
        self.assertEqual([k for k, v in original.items() if combined[k] != v], ["init"])
        self.assertEqual(generic["init"].mode, stat.S_IFREG | 0o755)
        self.assertIn(b'exec /nix/store/test-init "$@"', generic["init"].content())

    def test_cross_archive_hardlink_is_refused(self):
        linked = [entry(name, stat.S_IFREG | 0o644, inode=45, links=2)
                  for name in ("early", "nix/store/linked")]
        with self.assertRaisesRegex(ValueError, "hard link crosses"):
            split(archive(linked))
        joined = [entry("nix/store/early", stat.S_IFREG | 0o644, inode=45, links=2), linked[1]]
        _, store, _ = split(archive(joined))
        packed, _ = read(store)
        self.assertEqual(packed["nix/store/early"].identity, packed["nix/store/linked"].identity)

    def test_existing_stock_module_backup_is_refused(self):
        with self.assertRaisesRegex(ValueError, "occupied"):
            split(archive([entry("lib/modules.android/already-here", stat.S_IFREG)]))

    def test_extra_cpio_member_is_refused(self):
        with self.assertRaisesRegex(ValueError, "Extra content"):
            split(archive() * 2)


if __name__ == "__main__":
    unittest.main()
