"""
vmdk_sparse.py -- Read-only reader for VMware split "twoGbMaxExtentSparse" VMDKs.

This module reconstructs a logical disk out of the many `-sNNN.vmdk` extent files
that VMware Workstation creates when a disk is stored as 2GB split sparse extents.
It parses each extent's sparse header + grain directory / grain tables and maps a
logical disk offset to the right physical byte in the right extent file.

IMPORTANT: it is strictly READ-ONLY. It never writes to the VMDK.

Works only when the disk data itself is NOT encrypted. For a VM using VMware
`vmx.encryptionType = "partial"`, only the nvram/vTPM/config is encrypted and the
VMDK extents are plaintext -- so this reader can read them directly with no key.

Sparse extent header layout (little-endian), see VMDK spec "SparseExtentHeader":
    char     magicNumber[4]   # 'KDMV'
    uint32   version
    uint32   flags
    uint64   capacity         # sectors
    uint64   grainSize        # sectors per grain (typically 128 = 64KiB)
    uint64   descriptorOffset
    uint64   descriptorSize
    uint32   numGTEsPerGT      # grain-table entries per grain table (typically 512)
    uint64   rgdOffset
    uint64   gdOffset          # grain directory offset (sectors)
    uint64   overhead
    ...

Usage:
    from vmdk_sparse import Disk
    disk = Disk.from_descriptor(r"D:\\path\\to\\VM\\Disk.vmdk")
    data = disk.read_at(offset_bytes, size_bytes)   # bytes
    print(disk.total_bytes)
"""

import os
import struct

SECTOR = 512


def parse_descriptor(descriptor_path):
    """Return ordered list of (num_sectors, absolute_extent_path) from a .vmdk descriptor."""
    vmdir = os.path.dirname(os.path.abspath(descriptor_path))
    extents = []
    with open(descriptor_path, "r", encoding="latin-1") as f:
        for line in f:
            line = line.strip()
            # Extent lines look like:  RW 8388608 SPARSE "Disk-s001.vmdk"
            if line.startswith(("RW ", "RDONLY ", "NOACCESS ")):
                parts = line.split()
                nsect = int(parts[1])
                fname = line.split('"')[1]
                extents.append((nsect, os.path.join(vmdir, fname)))
    if not extents:
        raise ValueError("No extents found in descriptor %r" % descriptor_path)
    return extents


class _Extent:
    """A single sparse extent file with its grain directory loaded."""

    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        hdr = self.f.read(512)
        if hdr[0:4] != b"KDMV":
            raise ValueError("Not a VMware sparse extent (bad magic) in %r" % path)
        (self.magic, self.version, self.flags, self.capacity, self.grainSize,
         self.descriptorOffset, self.descriptorSize, self.numGTEsPerGT,
         self.rgdOffset, self.gdOffset, self.overhead) = struct.unpack_from(
            "<4sIIQQQQIQQQ", hdr, 0)
        grains_per_gt = self.grainSize * self.numGTEsPerGT
        n_gde = (self.capacity + grains_per_gt - 1) // grains_per_gt
        self.f.seek(self.gdOffset * SECTOR)
        self.gd = list(struct.unpack("<%dI" % n_gde, self.f.read(n_gde * 4)))

    def read_sector(self, lba):
        """Read one 512-byte sector at logical block `lba` within this extent."""
        grain = lba // self.grainSize
        gde = grain // self.numGTEsPerGT
        gt_off = self.gd[gde] if gde < len(self.gd) else 0
        if gt_off == 0:
            return b"\x00" * SECTOR                      # whole grain table unallocated
        self.f.seek(gt_off * SECTOR + (grain % self.numGTEsPerGT) * 4)
        grain_off = struct.unpack("<I", self.f.read(4))[0]
        if grain_off == 0:
            return b"\x00" * SECTOR                      # grain unallocated -> zeros
        self.f.seek((grain_off + (lba % self.grainSize)) * SECTOR)
        return self.f.read(SECTOR)

    def close(self):
        self.f.close()


class Disk:
    """A logical disk assembled from ordered sparse extents."""

    def __init__(self, extents):
        self.map = []          # list of (start_lba, end_lba, _Extent)
        base = 0
        for nsect, path in extents:
            self.map.append((base, base + nsect, _Extent(path)))
            base += nsect
        self.total_sectors = base
        self.total_bytes = base * SECTOR

    @classmethod
    def from_descriptor(cls, descriptor_path):
        return cls(parse_descriptor(descriptor_path))

    def _read_sector(self, lba):
        for start, end, ext in self.map:
            if start <= lba < end:
                return ext.read_sector(lba - start)
        return b"\x00" * SECTOR

    def read_at(self, offset, size):
        """Read `size` bytes starting at byte `offset` on the logical disk."""
        first = offset // SECTOR
        skip = offset % SECTOR
        n = (size + skip + SECTOR - 1) // SECTOR
        out = bytearray()
        for i in range(n):
            out += self._read_sector(first + i)
        return bytes(out[skip:skip + size])

    def close(self):
        for _, _, ext in self.map:
            ext.close()


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        print("usage: python vmdk_sparse.py <path-to-.vmdk-descriptor>")
        raise SystemExit(2)
    d = Disk.from_descriptor(sys.argv[1])
    print("Extents      :", len(d.map))
    print("Total sectors:", d.total_sectors)
    print("Total size   : %.1f GB" % (d.total_bytes / 1e9))
    mbr = d.read_at(0, 512)
    print("MBR signature:", mbr[510:512].hex(), "(expect 55aa)")
