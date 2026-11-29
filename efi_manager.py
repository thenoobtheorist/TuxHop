import os
import re
import shutil
import sys
from typing import Callable

from preflight import (
    EFI_MOUNT,
    EFI_TUXHOP_DIR,
    OPTIMIZE_SCRIPT,
    STAGING_DIR,
    STAGING_ISO,
    TuxHopError,
    format_th_log,
    run_cmd,
)

CHUNK_SIZE = 4 * 1024 * 1024  # 4 MB chunks


def stage_iso_chunked(
    iso_path: str,
    total_bytes: int,
    progress_cb: Callable[[float, str], None],
) -> None:
    """Copy the selected ISO to C:\\TuxHop\\target.iso in 4 MB chunks."""
    os.makedirs(STAGING_DIR, exist_ok=True)
    safe_total = max(1, total_bytes)
    total_gb = safe_total / (1024 ** 3)
    copied = 0

    with open(iso_path, "rb") as src_f, open(STAGING_ISO, "wb") as dst_f:
        while True:
            buf = src_f.read(CHUNK_SIZE)
            if not buf:
                break
            dst_f.write(buf)
            copied += len(buf)
            frac = copied / safe_total
            pct = int(round(frac * 100))
            copied_gb = copied / (1024 ** 3)
            label = f"{pct}%  ({copied_gb:.2f} / {total_gb:.2f} GB)"
            progress_cb(frac, label)


def write_optimize_script(script_content: str) -> None:
    os.makedirs(STAGING_DIR, exist_ok=True)
    with open(OPTIMIZE_SCRIPT, "w", encoding="utf-8", newline="\n") as opt_f:
        opt_f.write(script_content)


def install_efi_grub(
    grub_src: str,
    grub_cfg_content: str,
    log_cb: Callable[[str], None],
) -> None:
    """Mount EFI System Partition on S:, write grubx64.efi + grub.cfg, and always unmount."""
    mounted = False
    try:
        rc, out, err = run_cmd(["mountvol", EFI_MOUNT, "/S"])
        if rc != 0:
            detail = (err or out).strip()
            raise TuxHopError(
                code="TH-2001",
                title="EFI Mount Failed",
                message=f"Failed to mount EFI System Partition on {EFI_MOUNT}.\n\n{detail}",
                log_line=format_th_log("TH-2001", detail),
            )
        mounted = True
        os.makedirs(EFI_TUXHOP_DIR, exist_ok=True)
        shutil.copy2(grub_src, os.path.join(EFI_TUXHOP_DIR, "grubx64.efi"))
        grub_cfg_path = os.path.join(EFI_TUXHOP_DIR, "grub.cfg")
        with open(grub_cfg_path, "w", encoding="utf-8", newline="\n") as cfg_f:
            cfg_f.write(grub_cfg_content)
        log_cb(f"[EFI] Installed grubx64.efi and grub.cfg to {EFI_TUXHOP_DIR}")
    finally:
        if mounted:
            run_cmd(["mountvol", EFI_MOUNT, "/D"])
            log_cb(f"[EFI] Unmounted {EFI_MOUNT}")


def remove_tuxhop_bcd_entries() -> int:
    """Remove any TuxHop BCD entries and clear pending {fwbootmgr} bootsequence."""
    if sys.platform != "win32":
        return 0

    run_cmd(["bcdedit", "/deletevalue", "{fwbootmgr}", "bootsequence"])

    rc, out, _ = run_cmd(["bcdedit", "/enum", "all"])
    if rc != 0:
        return 0
    removed = 0
    current_guid = None
    for line in out.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("identifier"):
            m = re.search(r"\{[0-9a-fA-F-]+\}", stripped)
            current_guid = m.group(0) if m else None
        elif stripped.lower().startswith("description") and "tuxhop" in stripped.lower():
            if current_guid:
                del_rc, _, _ = run_cmd(["bcdedit", "/delete", current_guid, "/f"])
                if del_rc == 0:
                    removed += 1
                current_guid = None
    return removed


def register_bootsequence(log_cb: Callable[[str], None]) -> str:
    """Create a one-time UEFI boot entry for TuxHop via bcdedit /bootsequence."""
    remove_tuxhop_bcd_entries()

    rc, out, err = run_cmd(["bcdedit", "/copy", "{bootmgr}", "/d", "TuxHop"])
    if rc != 0:
        detail = (err or out).strip()
        raise TuxHopError(
            code="TH-3001",
            title="Boot Sequence Registration Failed",
            message=f"bcdedit /copy failed: {detail}",
            log_line=format_th_log("TH-3001", detail),
        )

    match = re.search(r"\{[0-9a-fA-F-]+\}", out)
    if not match:
        raise TuxHopError(
            code="TH-3001",
            title="Boot Sequence Registration Failed",
            message=f"Could not parse GUID from bcdedit output: {out.strip()}",
            log_line=format_th_log("TH-3001", "GUID parse failed"),
        )
    guid = match.group(0)

    rc, out, err = run_cmd(
        ["bcdedit", "/set", guid, "path", r"\EFI\TuxHop\grubx64.efi"]
    )
    if rc != 0:
        detail = (err or out).strip()
        raise TuxHopError(
            code="TH-3001",
            title="Boot Sequence Registration Failed",
            message=f"bcdedit /set path failed: {detail}",
            log_line=format_th_log("TH-3001", detail),
        )

    rc, out, err = run_cmd(["bcdedit", "/bootsequence", guid])
    if rc != 0:
        detail = (err or out).strip()
        raise TuxHopError(
            code="TH-3001",
            title="Boot Sequence Registration Failed",
            message=f"bcdedit /bootsequence failed: {detail}",
            log_line=format_th_log("TH-3001", detail),
        )

    log_cb(f"[BCD] One-time bootsequence configured for {guid}")
    return guid


def cleanup_tuxhop_staging(log_cb: Callable[[str], None]) -> list[str]:
    """
    Bites the Dust cleanup:
    1. Mount S: if unmounted
    2. Delete S:\\EFI\\TuxHop cleanly
    3. Unmount S: (mountvol S: /D)
    4. Delete C:\\TuxHop\\target.iso (and C:\\TuxHop staging directory)
    5. Reset pending bcdedit /deletevalue {fwbootmgr} bootsequence & TuxHop BCD entries
    """
    errors: list[str] = []
    log_cb("[Bites the Dust] Initiating full TuxHop unstage & cleanup...")

    # 1-3. Mount S:, delete S:\EFI\TuxHop, unmount S:
    mounted_by_us = False
    try:
        already_mounted = os.path.exists(f"{EFI_MOUNT}\\EFI")
        if not already_mounted:
            rc, out, err = run_cmd(["mountvol", EFI_MOUNT, "/S"])
            if rc == 0:
                mounted_by_us = True
                log_cb(f"[Bites the Dust] Mounted EFI System Partition on {EFI_MOUNT}")
            else:
                log_cb(format_th_log("TH-2001", (err or out).strip()))
        else:
            log_cb(f"[Bites the Dust] EFI partition already mounted on {EFI_MOUNT}")

        if os.path.exists(EFI_TUXHOP_DIR):
            shutil.rmtree(EFI_TUXHOP_DIR, ignore_errors=False)
            log_cb(f"[Bites the Dust] Deleted {EFI_TUXHOP_DIR}")
        else:
            log_cb(f"[Bites the Dust] {EFI_TUXHOP_DIR} not present (already clean)")
    except Exception as exc:
        errors.append(f"EFI: {exc}")
        log_cb(f"[Bites the Dust] Warning removing {EFI_TUXHOP_DIR}: {exc}")
    finally:
        if mounted_by_us or os.path.exists(f"{EFI_MOUNT}\\EFI"):
            rc_d, _, _ = run_cmd(["mountvol", EFI_MOUNT, "/D"])
            if rc_d == 0:
                log_cb(f"[Bites the Dust] Unmounted {EFI_MOUNT}")

    # 4. Delete C:\TuxHop\target.iso and C:\TuxHop
    try:
        if os.path.exists(STAGING_ISO):
            os.remove(STAGING_ISO)
            log_cb(f"[Bites the Dust] Deleted {STAGING_ISO}")
        if os.path.exists(STAGING_DIR):
            shutil.rmtree(STAGING_DIR, ignore_errors=False)
            log_cb(f"[Bites the Dust] Removed staging folder {STAGING_DIR}")
        else:
            log_cb(f"[Bites the Dust] {STAGING_DIR} not present (already clean)")
    except Exception as exc:
        errors.append(f"C:\\TuxHop: {exc}")
        log_cb(f"[Bites the Dust] Warning removing {STAGING_DIR}: {exc}")

    # 5. Reset pending bcdedit bootsequence & remove TuxHop BCD entries
    try:
        removed = remove_tuxhop_bcd_entries()
        log_cb(
            f"[Bites the Dust] Cleared {{fwbootmgr}} bootsequence and removed {removed} TuxHop BCD entry(ies)."
        )
    except Exception as exc:
        errors.append(f"BCD: {exc}")
        log_cb(f"[Bites the Dust] Warning clearing BCD entries: {exc}")

    return errors
