# TuxHop v0.1.0-alpha

> ⚠️ **Alpha 1 Release:** Early build—always back up important files and disable BitLocker before modifying boot entries.

**TuxHop** is a lightweight, low-RAM (<45 MB) Windows desktop utility written in Python that lets you boot and install a Linux `.iso` directly from your Windows hard drive—no USB flash drive required.

It inspects your PC hardware, verifies BitLocker status, stages the ISO to `C:\TuxHop\target.iso`, configures a one-time UEFI GRUB2 loopback boot entry, and automatically generates a distro-tailored post-install Linux performance optimizer (`C:\TuxHop\tuxhop-optimize.sh`).

---

## Alpha 1 Roadmap

- [x] UEFI ISO Chainloading (`grubx64.efi` + `bcdedit /bootsequence`)
- [x] Hardware Compatibility Report (CPU, GPU, RAM, Firmware, BitLocker)
- [x] Auto Performance Script (`C:\TuxHop\tuxhop-optimize.sh`)
- [ ] Legacy BIOS support *(planned for Alpha 2)*

---

## Features

- **Low-RAM Native Windows UI**: Built with `customtkinter` in a crisp dark square theme (`#18181a` / `#222225` / `#22c55e`) with native Windows title bar controls and a classic **Windows 7 Aero glossy progress bar**.
- **Automatic System & Performance Report**: Detects CPU, GPU, Total RAM, free space on `C:`, and Firmware Mode (`UEFI` vs `Legacy BIOS`), warning if Legacy BIOS is active or if your RAM is `<= 4.5 GB` with a heavy desktop ISO selected.
- **Automatic ISO Inspection (`pycdlib`)**: Auto-detects kernel/initrd paths and volume labels for:
  - **Ubuntu / Debian / Linux Mint** (`/casper/vmlinuz`)
  - **Arch Linux / EndeavourOS / Manjaro** (`/arch/boot/x86_64/vmlinuz-linux`, `/manjaro`)
  - **Fedora** (`/images/pxeboot/vmlinuz`)
- **Pre-Flight BitLocker Guard**: Blocks staging if BitLocker / Device Encryption is active on `C:`.
- **Safe One-Time Boot Entry (`bcdedit`)**: Uses `bcdedit /bootsequence` so your next reboot boots into GRUB2 once, while leaving Windows Boot Manager intact.
- **Automatic Post-Install Optimizer**: Generates `C:\TuxHop\tuxhop-optimize.sh` for `apt`, `pacman`, or `dnf` to configure ZRAM compressed swap, `preload`, `vm.swappiness=10`, periodic SSD `fstrim.timer`, and `tlp` thermal/power management.

---

## Safety Warnings (Read Before Using)

1. **UEFI Required**: TuxHop requires **UEFI** firmware. Legacy BIOS / CSM mode is not supported.
2. **Pause BitLocker / Device Encryption**:
   - GRUB2 cannot read an encrypted `C:` partition to load `/TuxHop/target.iso`.
   - If the header pill shows **BitLocker: On**, open **Windows Settings → Privacy & security → Device encryption** (or **Control Panel → BitLocker Drive Encryption**) and **Suspend / Turn off** protection before staging.
3. **Disable Secure Boot (if needed)**:
   - Unless your bundled `grubx64.efi` is Microsoft-signed (shim), **Secure Boot** in your UEFI/BIOS settings may block GRUB2 from launching. Disable Secure Boot temporarily in BIOS/UEFI if booting TuxHop fails.
4. **Shrink Your Windows Partition First**:
   - Before rebooting into the Linux installer, open **Disk Management** (`diskmgmt.msc`) in Windows, right-click your `C:` partition, choose **Shrink Volume...**, and leave unallocated free space (at least **30–50 GB** recommended) for Linux.
   - **Do not** format `C:` inside the Linux installer if you want to dual-boot—install Linux into the unallocated free space!

---

## HP & OEM Boot Menu Tips

Many laptops—especially **HP Pavilion, Envy, Victus, EliteBook, and ProBook** models—override or ignore `bcdedit /bootsequence` depending on firmware settings.

- If your PC boots straight back into Windows instead of TuxHop:
  1. Restart Windows and immediately tap **`F9`** repeatedly during the HP logo screen to open the **Boot Device Options** menu.
  2. Select **`TuxHop`** from the list.
- Other common OEM boot-menu keys: **Dell** (`F12`), **Lenovo** (`F12` or Novo button), **ASUS** (`Esc` or `F8`), **Acer** (`F12`).

---

## Running the Post-Install Linux Optimizer

During staging, TuxHop automatically writes a tailored optimization script to:

```text
C:\TuxHop\tuxhop-optimize.sh
```

Once you have installed and booted into your new Linux system:

1. Mount your Windows `C:` partition (most file managers like Files/Nautilus, Dolphin, or Thunar mount it automatically when you click the Windows drive in the sidebar, typically under `/media/$USER/...` or `/run/media/$USER/...`).
2. Open a terminal in the mounted `TuxHop` folder (or copy `tuxhop-optimize.sh` to your home directory) and run:

```bash
sudo bash tuxhop-optimize.sh
```

The script will automatically:
- Enable **ZRAM** compressed swap in RAM
- Set `vm.swappiness=10` in `/etc/sysctl.d/99-tuxhop.conf`
- Install and enable **preload** (where available)
- Enable periodic SSD TRIM (`fstrim.timer`)
- Install and enable **TLP** for battery and thermal optimization

---

## Cleaning Up After Installation

When you are back in Windows, open **TuxHop** and click **Clean Up** in the bottom-left corner. This safely removes:
- `C:\TuxHop\` (`target.iso` and `tuxhop-optimize.sh`)
- `S:\EFI\TuxHop\` on the EFI System Partition
- The `TuxHop` BCD boot entry

---

## Building from Source

### Prerequisites
- Windows 10/11 (x64)
- Python 3.11+
- `icon.png` in the repository root
- A GRUB2 x86_64 EFI binary (`grubx64.efi`) in the repository root (built with `iso9660`, `loopback`, `ntfs`, `exfat`, `fat`, `part_gpt`, `search`, `linux`, `initrd` modules)

### Local Setup

```bash
pip install -r requirements.txt
python tuxhop.py
```

### Automated GitHub Actions Build

Push to `main` or trigger **Actions → Build TuxHop → Run workflow**. GitHub Actions will:
1. Strip the white background from `icon.png` and generate a multi-resolution `icon.ico`.
2. Compile `TuxHop.exe` via Nuitka (`--onefile --windows-uac-admin`).
3. Upload `TuxHop.exe` as a downloadable workflow artifact.

## 🙌 Credits
- Built by **noob** (`thenoobtheorist`) with architectural & coding assistance from **Gemini Code Assist**.
- Bundles `grubx64.efi` from [GNU GRUB](https://gnu.org) (`GPLv3`).
