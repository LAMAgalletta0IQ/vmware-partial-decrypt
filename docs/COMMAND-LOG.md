# Command log — exact steps taken (in order)

Host: Windows 11, VMware Workstation 17. Shell: Git Bash + Python 3.11.
VM dir: `D:\Virtual Machines\Windows 11 x64\`

## 0. Survey the VM folder
```bash
cd "D:/Virtual Machines/Windows 11 x64" && ls -la
cat "Windows 11 x64.vmx"        # found vmx.encryptionType=partial, vtpm.*, encryption.keySafe
cat "Windows 11 x64.vmdk"       # plaintext descriptor, 32 sparse extents
```

## 1. Check available tooling
```bash
# VMware ships vmrun.exe, vmware-vdiskmanager.exe, 7za.exe
# Python 3.11 present; 7-Zip cannot read split-sparse VMDK (only the descriptor)
python -m pip install pytsk3     # The Sleuth Kit bindings for NTFS/FAT reading
```

## 2. Prove the disk is not encrypted and classify partitions
```bash
python scripts/identify_partitions.py "D:\Virtual Machines\Windows 11 x64\Windows 11 x64.vmdk"
#   PART 2: Microsoft Basic Data ... fs=NTFS (plaintext)      <- not BitLocker
```

## 3. Prove the files are intact
```bash
python scripts/list_files.py "...\Windows 11 x64.vmdk" --part-sector 444416 --path /
python scripts/list_files.py "...\Windows 11 x64.vmdk" --part-sector 444416 --path /Users/Administrator/Desktop
```

## 4. Confirm the UEFI fallback loader exists
```bash
python scripts/inspect_esp.py "...\Windows 11 x64.vmdk" --part-sector 2048
#   /EFI/Boot/bootx64.efi   3,086,728       <- present, so a fresh nvram will still boot
```

## 5. ROUTE C — rebuild bootable VM

### 5a. Back up originals
```bash
cd "D:/Virtual Machines/Windows 11 x64"
STAMP=$(date +%Y%m%d-%H%M%S)
cp "Windows 11 x64.vmx"   "Windows 11 x64.vmx.orig-$STAMP"
cp "Windows 11 x64.nvram" "Windows 11 x64.nvram.orig-$STAMP"
```

### 5b. Strip encryption + vTPM from the .vmx, disconnect the missing CD ISO
```bash
python scripts/rebuild_vmx_unencrypted.py "D:\Virtual Machines\Windows 11 x64\Windows 11 x64.vmx"
# (this also backs up originals and moves the nvram aside; done manually first time)
```
Keys removed: `vmx.encryptionType`, `encryptedVM.guid`, `encryption.keySafe`,
`encryption.data`, `vtpm.ekCSR`, `vtpm.ekCRT`, `vtpm.present`.
CD-ROM (`sata0:1`, ISO gone from host) set to `auto detect` + `startConnected=FALSE`.

### 5c. Discard the encrypted nvram so VMware regenerates a fresh UEFI store
```bash
mv "Windows 11 x64.nvram" "Windows 11 x64.nvram.encrypted-removed"
```

### 5d. Safety snapshot BEFORE first boot (base disk becomes read-only)
```bash
VMRUN="/c/Program Files (x86)/VMware/VMware Workstation/vmrun.exe"
"$VMRUN" -T ws snapshot "D:\Virtual Machines\Windows 11 x64\Windows 11 x64.vmx" "PreBoot-RouteC"
"$VMRUN" -T ws listSnapshots "D:\Virtual Machines\Windows 11 x64\Windows 11 x64.vmx"
```

### 5e. Power on
```bash
"$VMRUN" -T ws start "D:\Virtual Machines\Windows 11 x64\Windows 11 x64.vmx" gui
"$VMRUN" -T ws list
```

## 6. Verify boot (headless, via the VMware log)
```bash
grep -niE "EFI|Tools:|heartbeat|running status" "D:/Virtual Machines/Windows 11 x64/vmware.log" | tail
#   Guest: About to do EFI boot: EFI VMware Virtual NVME Namespace (NSID 1)
#   svga SWBScreen: Screen 1 Defined: xywh(0, 0, 2560, 1440)     <- Windows GUI up
#   vmx Tools: [RunningStatus] ... heartbeat                     <- Tools running => booted
```
(`vmrun captureScreen` was rejected — it needs guest login/VMware Tools creds — so
the log was used to confirm boot instead.)

## Rollback (if ever needed)
```bash
"$VMRUN" -T ws revert "...\Windows 11 x64.vmx" "PreBoot-RouteC"   # undo all boot writes
# or restore the pristine config:
cp "Windows 11 x64.vmx.orig-<STAMP>"   "Windows 11 x64.vmx"
cp "Windows 11 x64.nvram.orig-<STAMP>" "Windows 11 x64.nvram"
```
