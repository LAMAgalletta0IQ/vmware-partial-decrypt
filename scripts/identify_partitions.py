"""
identify_partitions.py -- Parse the GPT of a (split-sparse) VMDK and, for each
partition, sniff the first sector to classify the filesystem.

The key diagnostic: the boot sector OEM field distinguishes an ordinary NTFS
volume ("NTFS    ") from a BitLocker-locked volume ("-FVE-FS-"). This is how we
proved the guest disk was NOT BitLocker-encrypted without booting it.

Usage:
    python identify_partitions.py "D:\\Virtual Machines\\Windows 11 x64\\Windows 11 x64.vmdk"
"""

import struct
import sys

from vmdk_sparse import Disk, SECTOR

GPT_TYPE_GUIDS = {
    "28732ac11ff8d211ba4b00a0c93ec93b": "EFI System",
    "a2a0d0ebe5b9334487c068b6b72699c7": "Microsoft Basic Data",
    "16e3c9e35c0bb84d817df92df00215ae": "Microsoft Reserved",
    "a4bb94ded106404da16abfd50179d6ac": "Windows Recovery",
}


def classify_boot_sector(boot):
    oem = boot[3:11]
    if oem == b"-FVE-FS-":
        return "BitLocker (LOCKED / encrypted)"
    if boot[3:7] == b"NTFS":
        return "NTFS (plaintext)"
    if oem in (b"MSDOS5.0", b"MSWIN4.1"):
        return "FAT (plaintext)"
    return "unknown (oem=%r)" % oem


def main(descriptor):
    d = Disk.from_descriptor(descriptor)
    print("Total disk: %.1f GB (%d sectors)\n" % (d.total_bytes / 1e9, d.total_sectors))

    mbr = d.read_at(0, SECTOR)
    print("Protective MBR sig %s, partition-0 type 0x%02x (0xEE => GPT)"
          % (mbr[510:512].hex(), mbr[450]))

    gpt = d.read_at(1 * SECTOR, SECTOR)
    if gpt[0:8] != b"EFI PART":
        print("No GPT header found -- not a GPT disk.")
        return
    entry_lba = struct.unpack_from("<Q", gpt, 72)[0]
    num = struct.unpack_from("<I", gpt, 80)[0]
    esize = struct.unpack_from("<I", gpt, 84)[0]
    per_sector = SECTOR // esize

    print("GPT: %d entries of %d bytes at LBA %d\n" % (num, esize, entry_lba))
    for idx in range(num):
        sec = d.read_at((entry_lba + idx // per_sector) * SECTOR, SECTOR)
        ent = sec[(idx % per_sector) * esize:(idx % per_sector) * esize + esize]
        if ent[0:16] == b"\x00" * 16:
            continue
        first = struct.unpack_from("<Q", ent, 32)[0]
        last = struct.unpack_from("<Q", ent, 40)[0]
        name = ent[56:128].decode("utf-16le", "ignore").rstrip("\x00")
        label = GPT_TYPE_GUIDS.get(ent[0:16].hex(), "?")
        fs = classify_boot_sector(d.read_at(first * SECTOR, SECTOR))
        gb = (last - first + 1) * SECTOR / 1e9
        print("PART %d: %-22s LBA %d-%d  %5.1f GB  fs=%s  name=%r"
              % (idx, label, first, last, gb, fs, name))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    main(sys.argv[1])
