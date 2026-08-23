"""
list_files.py -- Mount a partition of a (split-sparse) VMDK with The Sleuth Kit
(pytsk3) and list files -- proving the data is readable with no decryption key.

Wraps the read-only `Disk` reader as a pytsk3 external image source, so TSK never
needs the real file on disk and never needs any encryption password.

Requires:  pip install pytsk3

Usage:
    # list the NTFS root of the partition that starts at sector 444416:
    python list_files.py "<...>\\Windows 11 x64.vmdk" --part-sector 444416 --path /

    # list a subfolder:
    python list_files.py "<...>\\Windows 11 x64.vmdk" --part-sector 444416 --path /Users/Administrator/Desktop
"""

import argparse

import pytsk3

from vmdk_sparse import Disk, SECTOR

_DISK = None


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


def list_dir(descriptor, part_sector, path):
    disk = Disk.from_descriptor(descriptor)
    img = _Img(disk)
    fs = pytsk3.FS_Info(img, offset=part_sector * SECTOR)
    directory = fs.open_dir(path=path)
    print("Listing %s (partition @ sector %d):\n" % (path, part_sector))
    n = 0
    for entry in directory:
        if not entry.info.name:
            continue
        name = entry.info.name.name.decode(errors="ignore")
        if name in (".", ".."):
            continue
        meta = entry.info.meta
        size = meta.size if meta else 0
        is_dir = meta and meta.type == pytsk3.TSK_FS_META_TYPE_DIR
        print("  [%s] %-40s %15s" % ("D" if is_dir else "f", name,
                                     "" if is_dir else "{:,}".format(size)))
        n += 1
    print("\n%d entries." % n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("descriptor", help="path to the .vmdk descriptor file")
    ap.add_argument("--part-sector", type=int, required=True,
                    help="start sector of the partition (from identify_partitions.py)")
    ap.add_argument("--path", default="/", help="directory inside the filesystem")
    args = ap.parse_args()
    list_dir(args.descriptor, args.part_sector, args.path)


if __name__ == "__main__":
    main()
