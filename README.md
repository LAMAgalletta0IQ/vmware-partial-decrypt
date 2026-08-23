# VMware VM Recovery — "Encrypted" Windows 11 VM

![Python](https://img.shields.io/badge/python-3.11-blue)
![pytsk3](https://img.shields.io/badge/pytsk3-4.15-blue)
![Platform](https://img.shields.io/badge/platform-Windows%2011%20%C2%B7%20VMware%20Workstation%2017-informational)
![License](https://img.shields.io/badge/license-MIT-green)
![Access](https://img.shields.io/badge/VMDK%20access-read--only-brightgreen)

Toolkit + write-up for recovering a VMware Workstation Windows 11 VM that became
inaccessible after the **host** OS was reinstalled. The VM appeared to be
"encrypted" and refused to power on.

> **Outcome:** the disk was never encrypted. The VM was rebuilt and boots normally.

If VMware asks for a VM encryption password you don't have after a host reinstall,
**read the TL;DR before assuming your data is gone** — it almost certainly isn't.

---

## TL;DR — what was actually wrong

| Symptom | Reality |
| --- | --- |
| VMware calls the VM "encrypted", won't power on | `vmx.encryptionType = "partial"` — this encrypts **only** the `.nvram` + virtual-TPM state, **not** the disk. It exists solely so Windows 11 can have a vTPM. |
| Prompt for a password nobody has | VMware had **cached** the VM password in the host credential store. Reinstalling the host wiped that cache, so it now asks for a password that was randomly generated and never recorded. |
| Fear that the disk / files are encrypted | The system partition boot sector reads **`NTFS`**, not `-FVE-FS-` → **BitLocker was never on**. All files are plaintext. |

The random encryption password is unrecoverable (correctly — that is what encryption
is for), **but it was never needed**: it only guards the throwaway vTPM/nvram blob.

## Two recovery routes

| | Route A — **Extract files** | Route C — **Rebuild bootable VM** |
| --- | --- | --- |
| Goal | Get your data back | Get the whole Windows environment back |
| Needs a boot? | No | Yes (boots the existing disk) |
| Needs the password? | No | No |
| Risk | None (read-only) | Reversible (snapshot + backups) |
| Script | `extract_files.py` | `rebuild_vmx_unencrypted.py` |

> Route B — *cracking the lost password* — is deliberately **not** implemented: the
> keysafe is PBKDF2-HMAC-SHA1 + XTS-AES-256, so a random password is infeasible to
> brute force. You don't need it anyway; A and C both work without it.

### The fix, in four steps (Route C)

1. Confirm the disk is plaintext NTFS and not BitLocker (`identify_partitions.py`).
2. Confirm the EFI System Partition has `\EFI\Boot\bootx64.efi` (`inspect_esp.py`).
3. Rewrite the `.vmx` with encryption + vTPM removed, dead CD-ROM disconnected
   (`rebuild_vmx_unencrypted.py`). Move the encrypted `.nvram` aside so VMware
   regenerates a fresh UEFI store.
4. Snapshot before first boot, then power on. Windows boots off the existing disk
   via the UEFI fallback loader.

---

## Repository layout

```
VMware-VM-Recovery/
├── README.md                        This file
├── requirements.txt                 pytsk3
├── scripts/
│   ├── vmdk_sparse.py               Read-only reader for split "twoGbMaxExtentSparse" VMDKs
│   ├── identify_partitions.py       GPT parse + NTFS-vs-BitLocker classification
│   ├── inspect_esp.py               List the EFI System Partition (find bootx64.efi)
│   ├── list_files.py                List files in a guest partition (via pytsk3)
│   ├── extract_files.py             Route A: copy files out of the guest, no boot/key
│   └── rebuild_vmx_unencrypted.py   Route C: strip encryption/vTPM, make it bootable
├── docs/
│   ├── DIAGNOSIS.md                 Full technical reasoning, field by field
│   └── COMMAND-LOG.md               The exact commands run, in order
└── evidence/
    ├── vmx-encryption-block.txt     The encryption/vTPM lines from the original .vmx
    ├── partition-scan.txt           Output proving NTFS (not BitLocker)
    └── esp-listing.txt              EFI partition listing proving bootx64.efi exists
```

## Requirements

* **Python 3.11** (developed/tested on 3.11.0; 3.8+ should work)
* **pytsk3 4.15** (The Sleuth Kit bindings — for the file-listing/extraction scripts) — `pip install -r requirements.txt`
* **VMware Workstation 17** (for `vmrun`, and to run the recovered VM)

## Usage

Point every script at the **`.vmdk` descriptor** (the small text file, not the
`-sNNN.vmdk` extents). Partition start-sectors come from `identify_partitions.py`
(they are examples below — use the values printed for *your* disk).

> Replace `path/to/vm/...` with your own VM folder. Both a generic path and the
> real path from this recovery are shown so the arguments are unambiguous.

```bash
# 1. Identify partitions and classify filesystems
python scripts/identify_partitions.py "path/to/vm/YourVM.vmdk"
python scripts/identify_partitions.py "D:\Virtual Machines\Windows 11 x64\Windows 11 x64.vmdk"

# 2. Confirm the UEFI fallback loader exists on the EFI System Partition
python scripts/inspect_esp.py "path/to/vm/YourVM.vmdk" --part-sector 2048

# 3a. ROUTE A — just recover files (no boot, no key):
python scripts/extract_files.py "path/to/vm/YourVM.vmdk" --part-sector 444416 \
    --src /Users/YourUser --dst "path/to/output/YourUser"
# real example:
python scripts/extract_files.py "D:\Virtual Machines\Windows 11 x64\Windows 11 x64.vmdk" \
    --part-sector 444416 --src /Users/Administrator --dst "D:\Recovered\Administrator"

# 3b. ROUTE C — make the VM bootable again:
python scripts/rebuild_vmx_unencrypted.py "path/to/vm/YourVM.vmx" --dry-run   # preview
python scripts/rebuild_vmx_unencrypted.py "path/to/vm/YourVM.vmx"             # apply
vmrun -T ws snapshot "path/to/vm/YourVM.vmx" "PreBoot"
vmrun -T ws start    "path/to/vm/YourVM.vmx" gui
```

Tip: on Windows, quote paths that contain spaces, and prefer the `.vmdk`/`.vmx`
**descriptor** paths — never the `-sNNN.vmdk` extents.

## ⚠️ When NOT to use Route C

`rebuild_vmx_unencrypted.py` removes the virtual TPM. That is safe **only because
the disk is not BitLocker-protected**. If `identify_partitions.py` reports the
system partition as `-FVE-FS-` (BitLocker), removing the vTPM destroys the key
sealing and the volume becomes unreadable. In that case you need the BitLocker
recovery key instead — stop and recover that first.

## After recovery: expect this in the guest

Because the virtual TPM was removed, anything sealed to it is gone:

* **Windows Hello PIN / fingerprint won't work** — sign in with the account
  **password**, then re-create a PIN.
* Apps that bound secrets to the TPM may ask you to re-authenticate.

Regular files, programs, and settings are unaffected.

## How it works (one paragraph)

VMware stores a 2 GB-split sparse disk as many `-sNNN.vmdk` extents described by one
plaintext `.vmdk` file. `vmdk_sparse.py` parses each extent's sparse header → grain
directory → grain tables and maps a logical disk offset to the right byte in the
right extent, giving read-only random access with **no key** (because "partial"
encryption never touches the disk). That reader is wrapped as a
[Sleuth Kit](https://www.sleuthkit.org/) external image so `pytsk3` can walk the
guest's NTFS/FAT directly — to classify filesystems, list files, and extract data.
Route C then edits only the plaintext `.vmx` and regenerates the UEFI `.nvram`.

## Safety & scope

* Every VMDK-touching script is **strictly read-only**.
* Route C backs up the original `.vmx`/`.nvram` before editing and takes a VM
  snapshot before the first boot — fully reversible.
* No disk images are committed: `*.vmdk`, `*.nvram`, `*.vmx`, logs, etc. are
  `.gitignore`d.

## License

MIT.

---

*Recovered a real VM with this. See [`docs/DIAGNOSIS.md`](docs/DIAGNOSIS.md) for the
field-by-field reasoning and [`docs/COMMAND-LOG.md`](docs/COMMAND-LOG.md) for the
exact commands, including rollback.*
