import gc
import os
import pycdlib

DISTRO_OPTIONS = [
    "Auto-Detect",
    "Ubuntu / Mint / Pop!_OS / Debian",
    "Arch / EndeavourOS / CachyOS / Manjaro",
    "Fedora / Nobara",
]

DISTRO_FAMILY_MAP = {
    "Ubuntu / Mint / Pop!_OS / Debian": "apt",
    "Arch / EndeavourOS / CachyOS / Manjaro": "pacman",
    "Fedora / Nobara": "dnf",
}


def inspect_iso(iso_path: str) -> tuple[dict[str, str], str | None]:
    """Inspect an ISO9660/Joliet/RockRidge image and detect distro family & boot paths."""
    info: dict[str, str] = {
        "family": "unknown",
        "subtype": "",
        "label": "Auto-Detect",
        "kernel": "",
        "initrd": "",
        "volume_id": "",
        "heavy_desktop": "no",
    }
    warning: str | None = None
    iso = pycdlib.PyCdlib()
    try:
        iso.open(iso_path)
        try:
            pvd = iso.pvd
            vol_raw = getattr(pvd, "volume_identifier", b"")
            if isinstance(vol_raw, bytes):
                info["volume_id"] = vol_raw.decode("utf-8", errors="ignore").strip()
            else:
                info["volume_id"] = str(vol_raw).strip()
        except Exception:
            pass

        paths_lower: dict[str, str] = {}
        walk_mode = (
            "joliet_path"
            if iso.has_joliet()
            else ("rr_path" if iso.has_rock_ridge() else "iso_path")
        )
        try:
            for root, _dirs, files in iso.walk(**{walk_mode: "/"}):
                for fname in files:
                    clean_name = fname.split(";")[0]
                    full_p = f"{root.rstrip('/')}/{clean_name}"
                    paths_lower[full_p.lower()] = full_p
        except Exception:
            for root, _dirs, files in iso.walk(iso_path="/"):
                for fname in files:
                    clean_name = fname.split(";")[0]
                    full_p = f"{root.rstrip('/')}/{clean_name}"
                    paths_lower[full_p.lower()] = full_p

        # 1. Ubuntu / Linux Mint / Pop!_OS (casper)
        if "/casper/vmlinuz" in paths_lower or "/casper/vmlinuz.efi" in paths_lower:
            info["family"] = "apt"
            info["subtype"] = "casper"
            info["label"] = "Ubuntu / Mint / Pop!_OS / Debian"
            info["kernel"] = (
                paths_lower.get("/casper/vmlinuz") or paths_lower["/casper/vmlinuz.efi"]
            )
            for cand in (
                "/casper/initrd",
                "/casper/initrd.lz",
                "/casper/initrd.gz",
                "/casper/initrd.xz",
            ):
                if cand in paths_lower:
                    info["initrd"] = paths_lower[cand]
                    break
            if not info["initrd"]:
                info["initrd"] = "/casper/initrd"

        # 2. Arch / EndeavourOS / CachyOS
        elif "/arch/boot/x86_64/vmlinuz-linux" in paths_lower or any(
            p.startswith("/arch/boot/x86_64/vmlinuz") for p in paths_lower
        ):
            info["family"] = "pacman"
            info["subtype"] = "arch"
            info["label"] = "Arch / EndeavourOS / CachyOS / Manjaro"
            if "/arch/boot/x86_64/vmlinuz-linux" in paths_lower:
                info["kernel"] = paths_lower["/arch/boot/x86_64/vmlinuz-linux"]
            else:
                k_match = next(
                    p for p in sorted(paths_lower) if p.startswith("/arch/boot/x86_64/vmlinuz")
                )
                info["kernel"] = paths_lower[k_match]

            if "/arch/boot/x86_64/initramfs-linux.img" in paths_lower:
                info["initrd"] = paths_lower["/arch/boot/x86_64/initramfs-linux.img"]
            else:
                i_match = next(
                    (
                        p
                        for p in sorted(paths_lower)
                        if p.startswith("/arch/boot/x86_64/initramfs") and p.endswith(".img")
                    ),
                    None,
                )
                info["initrd"] = (
                    paths_lower[i_match]
                    if i_match
                    else "/arch/boot/x86_64/initramfs-linux.img"
                )

        # 3. Manjaro
        elif any(p.startswith("/manjaro") for p in paths_lower) or "/boot/vmlinuz-x86_64" in paths_lower:
            info["family"] = "pacman"
            info["subtype"] = "manjaro"
            info["label"] = "Arch / EndeavourOS / CachyOS / Manjaro"
            info["kernel"] = paths_lower.get("/boot/vmlinuz-x86_64", "/boot/vmlinuz-x86_64")
            info["initrd"] = paths_lower.get(
                "/boot/initramfs-x86_64.img", "/boot/initramfs-x86_64.img"
            )

        # 4. Fedora / Nobara
        elif "/images/pxeboot/vmlinuz" in paths_lower:
            info["family"] = "dnf"
            info["subtype"] = "fedora"
            info["label"] = "Fedora / Nobara"
            info["kernel"] = paths_lower["/images/pxeboot/vmlinuz"]
            info["initrd"] = paths_lower.get(
                "/images/pxeboot/initrd.img", "/images/pxeboot/initrd.img"
            )

        # 5. Debian Live
        elif "/live/vmlinuz" in paths_lower:
            info["family"] = "apt"
            info["subtype"] = "debian-live"
            info["label"] = "Ubuntu / Mint / Pop!_OS / Debian"
            info["kernel"] = paths_lower["/live/vmlinuz"]
            for cand in ("/live/initrd.img", "/live/initrd"):
                if cand in paths_lower:
                    info["initrd"] = paths_lower[cand]
                    break
            if not info["initrd"]:
                info["initrd"] = "/live/initrd.img"

        hint_str = f"{os.path.basename(iso_path)} {info['volume_id']}".lower()
        lightweight_tokens = ("xfce", "xubuntu", "lxqt", "lubuntu", "mate", "server", "netinst")
        heavy_tokens = ("ubuntu", "gnome", "kde", "kubuntu", "plasma", "workstation", "pop", "cachyos")
        if any(t in hint_str for t in heavy_tokens) and not any(
            t in hint_str for t in lightweight_tokens
        ):
            info["heavy_desktop"] = "yes"

    except Exception as exc:
        warning = f"pycdlib inspection warning: {exc}"
    finally:
        try:
            iso.close()
        except Exception:
            pass
        gc.collect()

    return info, warning


def build_grub_cfg(iso_info: dict[str, str], c_drive_uuid: str) -> str:
    """Generate grub.cfg using C: partition UUID search and multi-distro loopback parameters."""
    family = iso_info.get("family", "apt")
    subtype = iso_info.get("subtype", "")
    kernel = iso_info.get("kernel", "")
    initrd = iso_info.get("initrd", "")
    vol_id = iso_info.get("volume_id", "")

    if family == "pacman":
        if subtype == "manjaro" or "/manjaro" in kernel.lower() or "vmlinuz-x86_64" in kernel.lower():
            k = kernel or "/boot/vmlinuz-x86_64"
            i = initrd or "/boot/initramfs-x86_64.img"
            boot_line = (
                f"    linux (loop){k} misobasedir=manjaro "
                f"img_dev=/dev/disk/by-uuid/{c_drive_uuid} img_loop=/TuxHop/target.iso "
                f"driver=free nouveau.modeset=1 i915.modeset=1 radeon.modeset=1 quiet"
            )
        else:
            k = kernel or "/arch/boot/x86_64/vmlinuz-linux"
            i = initrd or "/arch/boot/x86_64/initramfs-linux.img"
            label_arg = f"archisolabel={vol_id} " if vol_id else ""
            boot_line = (
                f"    linux (loop){k} {label_arg}archisobasedir=arch "
                f"img_dev=/dev/disk/by-uuid/{c_drive_uuid} img_loop=/TuxHop/target.iso "
                f"earlymodules=loop quiet"
            )
        initrd_line = f"    initrd (loop){i}"

    elif family == "dnf":
        k = kernel or "/images/pxeboot/vmlinuz"
        i = initrd or "/images/pxeboot/initrd.img"
        cdlabel = f"root=live:CDLABEL={vol_id} " if vol_id else ""
        boot_line = (
            f"    linux (loop){k} {cdlabel}iso-scan/filename=/TuxHop/target.iso "
            f"rd.live.image quiet"
        )
        initrd_line = f"    initrd (loop){i}"

    else:  # apt (Ubuntu / Linux Mint / Pop!_OS / Debian-live)
        if subtype == "debian-live" or "/live/" in kernel.lower():
            k = kernel or "/live/vmlinuz"
            i = initrd or "/live/initrd.img"
            boot_line = (
                f"    linux (loop){k} boot=live findiso=/TuxHop/target.iso "
                f"components quiet splash"
            )
        else:
            k = kernel or "/casper/vmlinuz"
            i = initrd or "/casper/initrd"
            boot_line = (
                f"    linux (loop){k} boot=casper iso-scan/filename=/TuxHop/target.iso "
                f"quiet splash ---"
            )
        initrd_line = f"    initrd (loop){i}"

    return (
        "set timeout=5\n"
        "set default=0\n"
        "insmod all_video\n"
        "insmod part_gpt\n"
        "insmod part_msdos\n"
        "insmod fat\n"
        "insmod ntfs\n"
        "insmod exfat\n"
        "insmod iso9660\n"
        "insmod loopback\n"
        "insmod search\n"
        "insmod search_fs_uuid\n"
        "insmod search_fs_file\n\n"
        'menuentry "TuxHop v0.1.1 - Boot Linux ISO from Hard Drive" {\n'
        f"    search --no-floppy --fs-uuid --set=root {c_drive_uuid}\n"
        "    loopback loop ($root)/TuxHop/target.iso\n"
        f"{boot_line}\n"
        f"{initrd_line}\n"
        "}\n"
    )


def build_optimize_script(family: str) -> str:
    """Generate C:\\TuxHop\\tuxhop-optimize.sh tailored to the target Linux family."""
    header = """#!/usr/bin/env bash
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Please run as root: sudo bash tuxhop-optimize.sh"
  exit 1
fi

echo "=== TuxHop v0.1.1 Post-Install Linux Performance Optimizer ==="
"""
    sysctl_block = """
echo "[3/5] Applying vm.swappiness=10..."
cat <<'EOF' > /etc/sysctl.d/99-tuxhop.conf
vm.swappiness=10
vm.vfs_cache_pressure=50
EOF
sysctl --system >/dev/null 2>&1 || sysctl -w vm.swappiness=10

echo "[4/5] Enabling periodic SSD fstrim.timer..."
systemctl enable --now fstrim.timer >/dev/null 2>&1 || true

echo "[5/5] Optimization complete! Reboot recommended."
"""
    if family == "pacman":
        body = """
echo "[1/5] Installing zram-generator, tlp, and thermal tools (pacman)..."
pacman -Sy --noconfirm --needed zram-generator tlp tlp-rdw util-linux || true

echo "[2/5] Configuring ZRAM compressed swap & TLP..."
cat <<'EOF' > /etc/systemd/zram-generator.conf
[zram0]
zram-size = min(ram / 2, 4096)
compression-algorithm = zstd
EOF
systemctl daemon-reload
systemctl start systemd-zram-setup@zram0.service >/dev/null 2>&1 || true
systemctl enable --now tlp.service >/dev/null 2>&1 || true
if command -v preload >/dev/null 2>&1; then
  systemctl enable --now preload.service >/dev/null 2>&1 || true
fi
"""
    elif family == "dnf":
        body = """
echo "[1/5] Installing zram-generator-defaults, tlp, and preload (dnf)..."
dnf install -y zram-generator-defaults tlp tlp-rdw util-linux || true
dnf install -y preload >/dev/null 2>&1 || true

echo "[2/5] Configuring ZRAM compressed swap & TLP..."
cat <<'EOF' > /etc/systemd/zram-generator.conf
[zram0]
zram-size = min(ram / 2, 4096)
compression-algorithm = zstd
EOF
systemctl daemon-reload
systemctl start systemd-zram-setup@zram0.service >/dev/null 2>&1 || true
systemctl enable --now tlp.service >/dev/null 2>&1 || true
systemctl enable --now preload.service >/dev/null 2>&1 || true
"""
    else:
        body = """
echo "[1/5] Updating apt & installing zram-tools, preload, and tlp..."
apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get install -y zram-tools preload tlp tlp-rdw util-linux || true

echo "[2/5] Configuring ZRAM compressed swap & TLP..."
if [ -f /etc/default/zramswap ]; then
  sed -i 's/^#*ALGO=.*/ALGO=zstd/' /etc/default/zramswap || true
  sed -i 's/^#*PERCENT=.*/PERCENT=50/' /etc/default/zramswap || true
fi
systemctl restart zramswap.service >/dev/null 2>&1 || true
systemctl enable --now preload.service >/dev/null 2>&1 || true
systemctl enable --now tlp.service >/dev/null 2>&1 || true
"""
    return header + body + sysctl_block
