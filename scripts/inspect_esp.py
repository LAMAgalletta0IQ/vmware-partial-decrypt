"""
inspect_esp.py -- Recursively list the EFI System Partition (FAT) of a VMDK so you
can confirm the UEFI bootloaders exist before rebuilding the VM.

Critical file to look for:  /EFI/Boot/bootx64.efi
If present, a VM booted with a fresh (empty) UEFI nvram will still boot Windows via
the removable-media fallback path -- which is what makes "Route C" safe.

Requires:  pip install pytsk3

Usage:
    python inspect_esp.py "<...>\\Windows 11 x64.vmdk" --part-sector 2048
"""

import argparse

import pytsk3

from vmdk_sparse import Disk, SECTOR


class _Img(pytsk3.Img_Info):
    def __init__(self, disk):
        self._disk = disk
        super().__init__(url="", type=pytsk3.TSK_IMG_TYPE_EXTERNAL)

    def get_size(self):
        return self._disk.total_bytes

    def read(self, offset, size):
        return self._disk.read_at(offset, size)

    def close(self):
        pass


def walk(fs, path, depth, maxdepth):
    try:
        directory = fs.open_dir(path=path)
    except Exception as exc:
        print("  " * depth + "[err %s: %s]" % (path, exc))
        return
    for entry in directory:
        if not entry.info.name:
            continue
        name = entry.info.name.name.decode(errors="ignore")
        if name in (".", ".."):
            continue
        meta = entry.info.meta
        is_dir = meta and meta.type == pytsk3.TSK_FS_META_TYPE_DIR
        size = meta.size if meta else 0
        print("  " * depth + ("[D] " + name if is_dir
                              else "[f] %s  %s" % (name, "{:,}".format(size))))
        if is_dir and depth < maxdepth:
            walk(fs, path.rstrip("/") + "/" + name, depth + 1, maxdepth)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("descriptor")
    ap.add_argument("--part-sector", type=int, default=2048,
                    help="start sector of the EFI System Partition")
    ap.add_argument("--maxdepth", type=int, default=2)
    args = ap.parse_args()
    disk = Disk.from_descriptor(args.descriptor)
    fs = pytsk3.FS_Info(_Img(disk), offset=args.part_sector * SECTOR)
    walk(fs, "/", 0, args.maxdepth)


if __name__ == "__main__":
    main()
