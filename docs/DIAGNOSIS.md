# Diagnosis — full technical reasoning

Target VM: `D:\Virtual Machines\Windows 11 x64\` (VMware Workstation 17,
`virtualHW.version = "21"`, guest = Windows 11 Pro build 26200).

## 1. What kind of "encryption" is this?

The `.vmx` contained:

```
vmx.encryptionType = "partial"
encryptedVM.guid   = "{D16B651F-738C-437E-A528-1E4CB00DA5B9}"
vtpm.present       = "TRUE"
vtpm.ekCSR / vtpm.ekCRT = <base64 endorsement key material>
encryption.keySafe = "vmware:key/list/(pair/(phrase/…pass2key=PBKDF2-HMAC-SHA-1:cipher=XTS-AES-256:rounds=10000:salt=…))"
encryption.data    = "<base64>"
```

Key facts derived from this:

* **`encryptionType = "partial"`** — VMware has two modes: `full` (everything,
  including the VMDK, is encrypted) and `partial` (only VM *config/runtime* state:
  `.nvram`, the vTPM, suspend/snapshot memory). Windows 11 requires a vTPM, and
  VMware requires *at least* partial encryption to host a vTPM — so this mode is
  usually enabled automatically as a side effect of adding the TPM, not as a
  deliberate "encrypt my disk" choice.
* The **`.vmx` itself is plaintext** — we read every line of it. Under `full`
  encryption the `.vmx` would be an opaque blob. Confirms `partial`.
* **`encryption.keySafe` is password-derived and stored *in the .vmx*.** The key is
  wrapped with `PBKDF2-HMAC-SHA-1`, 10000 rounds, then `XTS-AES-256`. Because the
  keysafe travels with the VM, reinstalling the host did **not** destroy the key
  material — only the *cached* password (kept in the host credential store) was
  lost. (For reference, this keysafe is what hashcat mode 27400 "VMware VMX"
  attacks — irrelevant here since the password was random and unrecorded.)

## 2. Is the VMDK itself encrypted? No.

The disk is a split sparse disk:

```
createType = "twoGbMaxExtentSparse"   # 32 × 2GB "-sNNN.vmdk" extents
```

The `.vmdk` **descriptor is plaintext** and lists all 32 extents in the clear.
`vmdk_sparse.py` parses the VMware sparse format (`KDMV` header → grain directory →
grain tables → grains) and reads logical sectors directly. This works with **no
key**, which by itself proves the disk data is not VMware-encrypted.

## 3. Is BitLocker enabled inside the guest? No.

`identify_partitions.py` parsed the GPT:

| # | Type | Size | Boot-sector FS |
| - | ---- | ---- | -------------- |
| 0 | EFI System | 0.2 GB | FAT (`MSDOS5.0`) |
| 1 | Microsoft Reserved | 0.0 GB | — |
| 2 | **Microsoft Basic Data (Windows C:)** | **136.4 GB** | **`NTFS`** |
| 3 | Windows Recovery | 0.9 GB | NTFS |

The decisive test is the **boot-sector OEM string** of partition 2:

* `NTFS    ` → ordinary, readable NTFS volume ✅ (this VM)
* `-FVE-FS-` → BitLocker Full Volume Encryption (locked) ❌

It read `NTFS`, so BitLocker is not active. `list_files.py` then walked the MFT and
listed the real user profile (Desktop shortcuts, Documents, Pictures\Screenshots,
etc.) — final proof the data is fully intact and needs no decryption.

> Note: the EFI partition's `System Volume Information` contained
> `FveDecryptedVolumeFolder` / `ClientRecoveryPasswordRotation` /
> `AadRecoveryPasswordDelete`. These are standard Windows 11 Pro device-encryption
> *scaffolding*; the `FveDecryptedVolumeFolder` name is consistent with the volume
> being in a **decrypted** state, matching the NTFS boot sector.

## 4. Why wouldn't it boot with a fresh nvram?

Discarding the encrypted `.nvram` also discards the UEFI NVRAM boot variables
(`BootOrder`, the `Boot000x` → Windows Boot Manager entry). A VM with an empty UEFI
store only boots if the firmware's **removable-media fallback** path exists on the
ESP: `\EFI\Boot\bootx64.efi`.

`inspect_esp.py` confirmed it is present (3,086,728 bytes), alongside
`\EFI\Microsoft\Boot\bootmgfw.efi` and the `BCD`. So VMware's EFI firmware boots
`bootx64.efi` → Windows Boot Manager → reads `BCD` → loads Windows. Confirmed at
runtime by the log line:

```
Guest: About to do EFI boot: EFI VMware Virtual NVME Namespace (NSID 1)
```

## 5. Recovery decision

* **Route B (crack the password)** — rejected: the password was randomly generated
  and never written down; PBKDF2/XTS-AES-256 makes brute force infeasible.
* **Route A (extract files)** — always available, zero risk, no key.
* **Route C (rebuild bootable VM)** — chosen. Safe *because* step 3 proved the disk
  is not BitLocker-locked, so removing the vTPM loses nothing but the (already
  lost) sealed secrets.

## 6. Result

After `rebuild_vmx_unencrypted.py` + a `PreBoot` snapshot + power-on, the VMware log
showed: EFI boot from the NVMe disk → display mode raised to 2560×1440 (Windows GUI
driver loaded) → VMware Tools heartbeating (`appName=toolbox, status=1`,
`Tools status ok`). Windows reached the desktop/login. Recovery complete.
