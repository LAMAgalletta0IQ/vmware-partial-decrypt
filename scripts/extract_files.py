"""
extract_files.py -- Copy files/folders OUT of a VMDK partition to the host, using
The Sleuth Kit (pytsk3). This is "Route A": recover data with no boot and no key.

Requires:  pip install pytsk3

Usage:
    # copy the whole Administrator profile to a host folder:
    python extract_files.py "<...>\\Windows 11 x64.vmdk" --part-sector 444416 \
        --src /Users/Administrator --dst "D:\\Recovered\\Administrator"

    # copy a single folder:
    python extract_files.py "<...>\\Windows 11 x64.vmdk" --part-sector 444416 \
        --src /Users/Administrator/Desktop --dst "D:\\Recovered\\Desktop"
"""

import argparse
import os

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


def _dump_file(fs_file, out_path):
    size = fs_file.info.meta.size
    with open(out_path, "wb") as out:
        off = 0
        chunk = 1024 * 1024
        while off < size:
            n = min(chunk, size - off)
            data = fs_file.read_random(off, n)
            if not data:
                break
            out.write(data)
            off += len(data)


def _walk(fs, src, dst):
    os.makedirs(dst, exist_ok=True)
    directory = fs.open_dir(path=src)
    for entry in directory:
        if not entry.info.name or not entry.info.meta:
            continue
        name = entry.info.name.name.decode(errors="ignore")
        if name in (".", ".."):
            continue
        child_src = src.rstrip("/") + "/" + name
        child_dst = os.path.join(dst, name)
        if entry.info.meta.type == pytsk3.TSK_FS_META_TYPE_DIR:
            _walk(fs, child_src, child_dst)
        elif entry.info.meta.type == pytsk3.TSK_FS_META_TYPE_REG:
            try:
                _dump_file(entry, child_dst)
                print("  ok   ", child_src)
            except Exception as exc:                       # keep going on locked/odd files
                print("  SKIP ", child_src, "->", exc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("descriptor")
    ap.add_argument("--part-sector", type=int, required=True)
    ap.add_argument("--src", required=True, help="source path inside the guest FS")
    ap.add_argument("--dst", required=True, help="destination folder on the host")
    args = ap.parse_args()

    disk = Disk.from_descriptor(args.descriptor)
    fs = pytsk3.FS_Info(_Img(disk), offset=args.part_sector * SECTOR)
    print("Extracting %s -> %s\n" % (args.src, args.dst))
    _walk(fs, args.src, args.dst)
    print("\nDone.")


if __name__ == "__main__":
    main()
