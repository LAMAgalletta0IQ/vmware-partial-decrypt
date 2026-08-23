"""
rebuild_vmx_unencrypted.py -- "Route C": turn a VMware VM that uses partial
encryption (config/vTPM encrypted, disk NOT encrypted) back into a plain, bootable
VM when the encryption password has been lost.

It works because with `vmx.encryptionType = "partial"`:
  * the .vmx file itself is PLAINTEXT (so we can edit it),
  * the VMDK disk data is PLAINTEXT (so it still boots),
  * only the .nvram + vTPM state are encrypted (and unrecoverable without the key).

Strategy:
  1. Back up the original .vmx and .nvram.
  2. Write a new .vmx with all encryption + vTPM keys removed, and any dead
     CD-ROM ISO disconnected.
  3. Move the encrypted .nvram aside so VMware regenerates a fresh UEFI store.
     (Boot still works as long as the guest's EFI System Partition contains the
     fallback loader \\EFI\\Boot\\bootx64.efi, which Windows installs by default.)

PRE-REQUISITE checks you should run first:
  * identify_partitions.py  -> confirm the system partition is NTFS, not -FVE-FS-
    (i.e. NOT BitLocker-locked). If it IS BitLocker, removing the vTPM will make it
    unbootable/unreadable -- do not use this script in that case.
  * inspect_esp.py          -> confirm \\EFI\\Boot\\bootx64.efi exists.

Usage:
    python rebuild_vmx_unencrypted.py "D:\\Virtual Machines\\Windows 11 x64\\Windows 11 x64.vmx"
    (add --dry-run to preview without writing)
"""

import argparse
import datetime
import os
import shutil

DROP_EXACT = {
    "vmx.encryptionType",
    "encryptedVM.guid",
    "encryption.keySafe",
    "encryption.data",
}
DROP_PREFIX = (
    "vtpm.",
    "encryption.",
)


def rebuild(vmx_path, dry_run=False):
    vmx_path = os.path.abspath(vmx_path)
    vmdir = os.path.dirname(vmx_path)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")

    with open(vmx_path, "r", encoding="latin-1") as f:
        lines = f.readlines()

    out = []
    dropped = []
    for ln in lines:
        key = ln.split("=", 1)[0].strip()
        if key in DROP_EXACT or any(key.startswith(p) for p in DROP_PREFIX):
            dropped.append(key)
            continue
        # Disconnect a CD-ROM whose ISO may no longer exist on the host.
        if key.endswith(".fileName") and ".iso" in ln.lower():
            out.append('%s = "auto detect"\n' % key)
            base = key.rsplit(".", 1)[0]
            out.append('%s.deviceType = "cdrom-raw"\n' % base)
            out.append('%s.startConnected = "FALSE"\n' % base)
            continue
        if key.endswith(".deviceType") and "cdrom" in ln.lower():
            continue  # replaced above
        out.append(ln)

    print("Removed keys:")
    for k in dropped:
        print("   -", k)

    if dry_run:
        print("\n[dry-run] not writing. New .vmx would be:\n")
        print("".join(out))
        return

    # 1. Back up originals
    shutil.copy2(vmx_path, vmx_path + ".orig-" + stamp)
    nvram = os.path.join(vmdir, _nvram_name(lines))
    if os.path.exists(nvram):
        shutil.copy2(nvram, nvram + ".orig-" + stamp)

    # 2. Write new .vmx
    with open(vmx_path, "w", encoding="latin-1", newline="") as f:
        f.writelines(out)

    # 3. Move encrypted nvram aside so VMware makes a fresh one
    if os.path.exists(nvram):
        os.replace(nvram, nvram + ".encrypted-removed")

    print("\nBackups written with suffix .orig-%s" % stamp)
    print("Encrypted nvram moved to: %s.encrypted-removed" % os.path.basename(nvram))
    print("\nDone. Recommended: take a snapshot BEFORE first boot, e.g.:")
    print('   vmrun -T ws snapshot "%s" "PreBoot"' % vmx_path)
    print('   vmrun -T ws start    "%s" gui' % vmx_path)


def _nvram_name(lines):
    for ln in lines:
        if ln.split("=", 1)[0].strip() == "nvram":
            return ln.split('"')[1]
    return "nvram"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("vmx")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    rebuild(args.vmx, dry_run=args.dry_run)
