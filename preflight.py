import ctypes
import os
import platform
import re
import shutil
import subprocess
import sys

APP_VERSION = "v0.1.1"
STAGING_DIR = r"C:\TuxHop"
STAGING_ISO = os.path.join(STAGING_DIR, "target.iso")
OPTIMIZE_SCRIPT = os.path.join(STAGING_DIR, "tuxhop-optimize.sh")
EFI_MOUNT = "S:"
EFI_TUXHOP_DIR = r"S:\EFI\TuxHop"
DISK_BUFFER_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB safety buffer

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class TuxHopError(Exception):
    """Structured TuxHop error with TH-XXXX code and console log flavor."""

    def __init__(self, code: str, title: str, message: str, log_line: str | None = None):
        self.code = code
        self.title = title
        self.message = message
        self.log_line = log_line or f"[{code}] {message}"
        super().__init__(f"[{code}] {message}")


ERROR_CATALOG: dict[str, dict[str, str]] = {
    "TH-1001": {
        "title": "BitLocker Protection On",
        "jojo": "Even Crazy Diamond can't read through encrypted NTFS blocks. Pause or disable BitLocker on C: first.",
    },
    "TH-1002": {
        "title": "Insufficient Disk Space",
        "jojo": "Star Platinum needs ISO size + 2 GB of breathing room on C: before staging.",
    },
    "TH-1003": {
        "title": "Secure Boot Enabled",
        "jojo": "Unsigned grubx64.efi cannot bypass this Stand while Secure Boot is active.",
    },
    "TH-2001": {
        "title": "EFI Mount Failed",
        "jojo": "Failed to mount EFI System Partition (mountvol S: /S) — 'To Be Continued...' halted at the gate.",
    },
    "TH-2002": {
        "title": "Partition UUID Not Found",
        "jojo": "Hermit Purple couldn't divine the C: partition UUID for GRUB2 search.",
    },
    "TH-3001": {
        "title": "Boot Sequence Registration Failed",
        "jojo": "King Crimson skipped the one-time bcdedit /bootsequence entry.",
    },
}


def format_th_log(code: str, detail: str = "") -> str:
    meta = ERROR_CATALOG.get(code, {})
    jojo = meta.get("jojo", "An unexpected Stand interference occurred.")
    suffix = f" ({detail})" if detail else ""
    return f"[{code}] {jojo}{suffix}"


def resource_path(relative_path: str) -> str:
    """Resolve bundled resource path for Nuitka onefile, PyInstaller, or source."""
    if hasattr(sys, "_MEIPASS"):
        base_path = sys._MEIPASS
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)


def is_admin() -> bool:
    if sys.platform != "win32":
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate_if_needed() -> None:
    """Re-launch with UAC elevation on Windows if not running as Administrator."""
    if sys.platform != "win32" or is_admin():
        return
    is_frozen = getattr(sys, "frozen", False) or "__compiled__" in globals()
    args = " ".join(f'"{a}"' for a in sys.argv[1:])
    if is_frozen:
        executable = sys.executable
        params = args
    else:
        executable = sys.executable
        script = os.path.abspath(sys.argv[0])
        params = f'"{script}" {args}'.strip()
    ret = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", executable, params, None, 1
    )
    if ret > 32:
        sys.exit(0)


def run_cmd(cmd: list[str], timeout: int = 20) -> tuple[int, str, str]:
    """Run a command silently without spawning a console window."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except Exception as exc:
        return -1, "", str(exc)


# ---------------------------------------------------------------------------
# Hardware & System Detection
# ---------------------------------------------------------------------------
def detect_cpu() -> str:
    if sys.platform == "win32":
        rc, out, _ = run_cmd(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)",
            ]
        )
        if rc == 0 and out.strip():
            return " ".join(out.strip().split())
        rc, out, _ = run_cmd(["wmic", "cpu", "get", "Name"])
        if rc == 0:
            lines = [l.strip() for l in out.splitlines() if l.strip() and l.strip().lower() != "name"]
            if lines:
                return " ".join(lines[0].split())
    return platform.processor() or "Unknown CPU"


def detect_gpu() -> str:
    if sys.platform == "win32":
        rc, out, _ = run_cmd(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join ', '",
            ]
        )
        if rc == 0 and out.strip():
            return " ".join(out.strip().split())
        rc, out, _ = run_cmd(["wmic", "path", "win32_VideoController", "get", "name"])
        if rc == 0:
            lines = [l.strip() for l in out.splitlines() if l.strip() and l.strip().lower() != "name"]
            if lines:
                return ", ".join(lines)
    return "Integrated / Unknown GPU"


def detect_ram_gb() -> float:
    if sys.platform == "win32":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return stat.ullTotalPhys / (1024 ** 3)
    return 0.0


def detect_free_c_bytes() -> int:
    try:
        target = "C:\\" if sys.platform == "win32" else "/"
        return shutil.disk_usage(target).free
    except Exception:
        return 0


def detect_free_c_gb() -> float:
    return detect_free_c_bytes() / (1024 ** 3)


def detect_firmware_mode() -> str:
    if sys.platform != "win32":
        return "UEFI"
    try:
        fw_type = ctypes.c_uint(0)
        if ctypes.windll.kernel32.GetFirmwareType(ctypes.byref(fw_type)):
            if fw_type.value == 2:
                return "UEFI"
            if fw_type.value == 1:
                return "Legacy BIOS"
    except Exception:
        pass
    rc, out, _ = run_cmd(["bcdedit", "/enum", "{current}"])
    if rc == 0:
        if ".efi" in out.lower():
            return "UEFI"
        if ".exe" in out.lower():
            return "Legacy BIOS"
    return "Unknown"


def detect_bitlocker_status() -> str:
    if sys.platform != "win32":
        return "Off"
    rc, out, err = run_cmd(["manage-bde", "-status", "C:"])
    combined = f"{out}\n{err}"
    if "Protection On" in combined:
        return "On"
    if "Protection Off" in combined:
        return "Off"
    return "Unknown" if rc != 0 else "Off"


def detect_secure_boot_status() -> str:
    """Query UEFI Secure Boot state via PowerShell Confirm-SecureBootUEFI."""
    if sys.platform != "win32":
        return "Off"
    rc, out, err = run_cmd(
        ["powershell", "-NoProfile", "-Command", "Confirm-SecureBootUEFI"]
    )
    combined = f"{out}\n{err}".strip().lower()
    if rc == 0:
        if "true" in combined:
            return "On"
        if "false" in combined:
            return "Off"
    if "not supported" in combined or "cmdlet not supported" in combined:
        return "Unsupported"
    return "Unknown"


def get_c_drive_uuid() -> str:
    """Dynamically resolve the NTFS filesystem UUID / serial of C:\\ for GRUB2."""
    if sys.platform != "win32":
        return "0000000000000000"

    # 1. Preferred: fsutil fsinfo ntfsinfo C: returns the exact 64-bit NTFS Volume Serial Number
    rc, out, _ = run_cmd(["fsutil", "fsinfo", "ntfsinfo", "C:"])
    if rc == 0 and out:
        match = re.search(r"NTFS Volume Serial Number\s*:\s*0x([0-9a-fA-F]+)", out)
        if match:
            return match.group(1).upper().zfill(16)

    # 2. PowerShell Get-Volume / Get-Partition fallback
    rc, out, _ = run_cmd(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "(Get-CimInstance Win32_LogicalDisk -Filter \"DeviceID='C:'\").VolumeSerialNumber",
        ]
    )
    if rc == 0 and out.strip():
        serial = re.sub(r"[^0-9a-fA-F]", "", out.strip()).upper()
        if serial:
            return serial

    # 3. Legacy wmic fallback
    rc, out, _ = run_cmd(
        ["wmic", "logicaldisk", "where", "DeviceID='C:'", "get", "VolumeSerialNumber"]
    )
    if rc == 0 and out:
        for line in out.splitlines():
            clean = line.strip()
            if clean and clean.lower() != "volumeserialnumber":
                serial = re.sub(r"[^0-9a-fA-F]", "", clean).upper()
                if serial:
                    return serial

    raise TuxHopError(
        code="TH-2002",
        title="Partition UUID Not Found",
        message=(
            "Could not resolve the NTFS partition UUID for drive C:.\n"
            "Ensure C: is a standard NTFS volume and try running TuxHop as Administrator."
        ),
        log_line=format_th_log("TH-2002"),
    )


# ---------------------------------------------------------------------------
# Pre-Flight Safety Guards
# ---------------------------------------------------------------------------
def check_bitlocker_guard() -> None:
    if detect_bitlocker_status() == "On":
        raise TuxHopError(
            code="TH-1001",
            title="BitLocker Protection On",
            message=(
                "BitLocker / Device Encryption is currently ON for drive C:.\n\n"
                "GRUB2 cannot read an encrypted Windows partition. Please pause or turn off "
                "BitLocker / Device Encryption in Windows Settings before using TuxHop."
            ),
            log_line=format_th_log("TH-1001"),
        )


def check_disk_space_guard(iso_size_bytes: int) -> None:
    free_bytes = detect_free_c_bytes()
    needed_bytes = iso_size_bytes + DISK_BUFFER_BYTES
    if free_bytes < needed_bytes:
        free_gb = free_bytes / (1024 ** 3)
        need_gb = needed_bytes / (1024 ** 3)
        raise TuxHopError(
            code="TH-1002",
            title="Insufficient Disk Space",
            message=(
                f"Drive C: has {free_gb:.2f} GB free, but {need_gb:.2f} GB is required "
                "(ISO size + 2.00 GB safety buffer)."
            ),
            log_line=format_th_log("TH-1002", f"Free={free_gb:.2f} GB, Need={need_gb:.2f} GB"),
        )


def inspect_system_summary() -> dict[str, object]:
    return {
        "cpu": detect_cpu(),
        "gpu": detect_gpu(),
        "ram_gb": detect_ram_gb(),
        "free_c_gb": detect_free_c_gb(),
        "firmware": detect_firmware_mode(),
        "bitlocker": detect_bitlocker_status(),
        "secure_boot": detect_secure_boot_status(),
    }
