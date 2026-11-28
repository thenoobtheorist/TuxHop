import ctypes
import gc
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
import customtkinter as ctk
from PIL import Image
import pycdlib


# ---------------------------------------------------------------------------
# Constants & Theme
# ---------------------------------------------------------------------------
APP_TITLE = "TuxHop"
APP_SUBTITLE = "made by noob"
STAGING_DIR = r"C:\TuxHop"
STAGING_ISO = os.path.join(STAGING_DIR, "target.iso")
OPTIMIZE_SCRIPT = os.path.join(STAGING_DIR, "tuxhop-optimize.sh")
EFI_MOUNT = "S:"
EFI_TUXHOP_DIR = r"S:\EFI\TuxHop"
CHUNK_SIZE = 4 * 1024 * 1024  # 4 MB chunks

BG_DARK = "#18181a"
CARD_BG = "#222225"
CARD_BORDER = "#323236"
ACCENT_GREEN = "#22c55e"
ACCENT_GREEN_HOVER = "#16a34a"
TEXT_PRIMARY = "#f4f4f5"
TEXT_MUTED = "#a1a1aa"
BADGE_RED_BG = "#3f1d20"
BADGE_RED_FG = "#f87171"
BADGE_AMBER_BG = "#3b2a14"
BADGE_AMBER_FG = "#fbbf24"
BADGE_GREEN_BG = "#143321"
BADGE_GREEN_FG = "#4ade80"

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

DISTRO_OPTIONS = [
    "Auto-Detect",
    "Ubuntu / Debian / Mint",
    "Arch / EndeavourOS / Manjaro",
    "Fedora",
]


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
# Glossy Windows 7 Aero Progress Bar
# ---------------------------------------------------------------------------
class AeroProgressBar(tk.Canvas):
    """Custom tkinter.Canvas styled after the classic Windows 7 Aero green bar."""

    def __init__(self, master, height: int = 24, **kwargs):
        super().__init__(
            master,
            height=height,
            bg=CARD_BG,
            highlightthickness=0,
            bd=0,
            **kwargs,
        )
        self._progress = 0.0  # 0.0 to 1.0
        self._text = "0%"
        self._active = False
        self._sheen_pos = -0.25
        self._anim_job = None
        self.bind("<Configure>", lambda _e: self._redraw())

    def set_progress(self, fraction: float, text: str | None = None, active: bool = True) -> None:
        self._progress = max(0.0, min(1.0, fraction))
        if text is not None:
            self._text = text
        else:
            self._text = f"{int(round(self._progress * 100))}%"
        if active and not self._active:
            self._active = True
            self._schedule_sheen()
        elif not active:
            self._active = False
            if self._anim_job is not None:
                self.after_cancel(self._anim_job)
                self._anim_job = None
        self._redraw()

    def reset(self, text: str = "Ready") -> None:
        self._active = False
        if self._anim_job is not None:
            self.after_cancel(self._anim_job)
            self._anim_job = None
        self._progress = 0.0
        self._sheen_pos = -0.25
        self._text = text
        self._redraw()

    def _schedule_sheen(self) -> None:
        if not self._active:
            return
        self._sheen_pos += 0.035
        if self._sheen_pos > 1.25:
            self._sheen_pos = -0.25
        self._redraw()
        self._anim_job = self.after(35, self._schedule_sheen)

    def _redraw(self) -> None:
        self.delete("all")
        w = max(self.winfo_width(), 20)
        h = max(self.winfo_height(), 16)

        # Sharp recessed outer/inner dark border
        self.create_rectangle(0, 0, w - 1, h - 1, outline="#101012", fill="#1a1a1d")
        self.create_rectangle(1, 1, w - 2, h - 2, outline="#2e2e33", fill="#1e1e22")

        inner_x1, inner_y1 = 2, 2
        inner_x2, inner_y2 = w - 3, h - 3
        inner_w = max(1, inner_x2 - inner_x1)
        inner_h = max(1, inner_y2 - inner_y1)
        mid_y = inner_y1 + inner_h // 2

        # Subtle recessed track
        self.create_rectangle(inner_x1, inner_y1, inner_x2, mid_y, outline="", fill="#252529")
        self.create_rectangle(inner_x1, mid_y, inner_x2, inner_y2, outline="", fill="#1c1c20")

        fill_w = int(round(inner_w * self._progress))
        if fill_w > 2:
            fx2 = inner_x1 + fill_w
            # Classic Windows 7 Aero two-tone glossy green vertical gradient
            top_colors = ["#8af2a0", "#63e07b", "#3fd25c"]
            bot_colors = ["#0fa32c", "#1ab538", "#2bc94b"]

            top_h = max(1, mid_y - inner_y1)
            for i, col in enumerate(top_colors):
                y_a = inner_y1 + int(top_h * i / len(top_colors))
                y_b = inner_y1 + int(top_h * (i + 1) / len(top_colors))
                if y_b > y_a:
                    self.create_rectangle(inner_x1, y_a, fx2, y_b, outline="", fill=col)

            bot_h = max(1, inner_y2 - mid_y)
            for i, col in enumerate(bot_colors):
                y_a = mid_y + int(bot_h * i / len(bot_colors))
                y_b = mid_y + int(bot_h * (i + 1) / len(bot_colors))
                if y_b > y_a:
                    self.create_rectangle(inner_x1, y_a, fx2, y_b, outline="", fill=col)

            # Animated light sheen sweep while active
            if self._active and fill_w > 12:
                sheen_center = inner_x1 + int(fill_w * self._sheen_pos)
                sheen_half = max(14, int(fill_w * 0.08))
                sx1 = max(inner_x1, sheen_center - sheen_half)
                sx2 = min(fx2, sheen_center + sheen_half)
                if sx2 > sx1:
                    self.create_rectangle(sx1, inner_y1 + 1, sx2, mid_y, outline="", fill="#9cf7af")
                    core_x1 = max(inner_x1, sheen_center - sheen_half // 3)
                    core_x2 = min(fx2, sheen_center + sheen_half // 3)
                    if core_x2 > core_x1:
                        self.create_rectangle(core_x1, inner_y1 + 1, core_x2, inner_y2 - 1, outline="", fill="#c7fcd2")

            # Subtle inner highlight along top and edges of filled bar
            self.create_line(inner_x1, inner_y1, fx2, inner_y1, fill="#b7f9c4")
            self.create_line(fx2, inner_y1, fx2, inner_y2, fill="#118227")

        # Crisp centered white text
        self.create_text(
            w // 2,
            h // 2,
            text=self._text,
            fill="#ffffff",
            font=("Segoe UI", 9, "bold"),
        )


# ---------------------------------------------------------------------------
# Main Application
# ---------------------------------------------------------------------------
class TuxHopApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")

        self.title("TuxHop v0.1.0-alpha")
        self.geometry("680x600")
        self.minsize(640, 540)
        self.configure(fg_color=BG_DARK)

        # Native Windows icon
        ico_path = resource_path("icon.ico")
        if os.path.exists(ico_path):
            try:
                self.iconbitmap(ico_path)
            except Exception:
                pass

        # Application state
        self.sys_info: dict[str, object] = {
            "cpu": "Detecting...",
            "gpu": "Detecting...",
            "ram_gb": 0.0,
            "free_c_gb": 0.0,
            "firmware": "Detecting...",
            "bitlocker": "Checking...",
        }
        self.iso_path: str = ""
        self.iso_size_bytes: int = 0
        self.iso_info: dict[str, str] = {
            "family": "unknown",
            "label": "Auto-Detect",
            "kernel": "",
            "initrd": "",
            "volume_id": "",
            "heavy_desktop": "no",
        }
        self.is_busy = False
        self.logs_expanded = False

        self._build_ui()
        self.after(50, self._start_system_inspection)

    # -----------------------------------------------------------------------
    # UI Construction
    # -----------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # 1. Header Bar
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        header.grid_columnconfigure(1, weight=1)

        self._header_img = self._load_header_icon()
        if self._header_img is not None:
            icon_lbl = ctk.CTkLabel(header, image=self._header_img, text="")
            icon_lbl.grid(row=0, column=0, rowspan=2, padx=(0, 10), sticky="w")

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.grid(row=0, column=1, sticky="sw")

        title_lbl = ctk.CTkLabel(
            title_row,
            text=APP_TITLE,
            font=("Segoe UI", 18, "bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        title_lbl.pack(side="left")

        alpha_pill = ctk.CTkLabel(
            title_row,
            text="ALPHA 1",
            font=("Segoe UI", 10, "bold"),
            fg_color="#2a2a2e",
            text_color=TEXT_MUTED,
            corner_radius=4,
            padx=6,
            pady=1,
        )
        alpha_pill.pack(side="left", padx=(8, 0))

        sub_lbl = ctk.CTkLabel(
            header,
            text=APP_SUBTITLE,
            font=("Segoe UI", 11),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        sub_lbl.grid(row=1, column=1, sticky="nw")

        self.bitlocker_pill = ctk.CTkLabel(
            header,
            text="BitLocker: Checking...",
            font=("Segoe UI", 11, "bold"),
            fg_color=CARD_BG,
            text_color=TEXT_MUTED,
            corner_radius=4,
            padx=10,
            pady=4,
        )
        self.bitlocker_pill.grid(row=0, column=2, rowspan=2, sticky="e")

        # 2. Automatic System & Performance Report Card
        sys_card = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            border_color=CARD_BORDER,
            border_width=1,
            corner_radius=4,
        )
        sys_card.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 10))
        sys_card.grid_columnconfigure((1, 3), weight=1)

        card_top = ctk.CTkFrame(sys_card, fg_color="transparent")
        card_top.grid(row=0, column=0, columnspan=4, sticky="ew", padx=12, pady=(10, 6))
        card_top.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            card_top,
            text="Automatic System & Performance Report",
            font=("Segoe UI", 13, "bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self.compat_badge = ctk.CTkLabel(
            card_top,
            text="Inspecting Hardware...",
            font=("Segoe UI", 11, "bold"),
            fg_color="#2a2a2e",
            text_color=TEXT_MUTED,
            corner_radius=4,
            padx=8,
            pady=3,
        )
        self.compat_badge.grid(row=0, column=1, sticky="e")

        self.cpu_val = self._add_spec_row(sys_card, 1, 0, "CPU:", "Detecting...")
        self.ram_val = self._add_spec_row(sys_card, 1, 2, "Total RAM:", "Detecting...")
        self.gpu_val = self._add_spec_row(sys_card, 2, 0, "GPU:", "Detecting...")
        self.disk_val = self._add_spec_row(sys_card, 2, 2, "C: Free:", "Detecting...")
        self.fw_val = self._add_spec_row(sys_card, 3, 0, "Firmware:", "Detecting...")
        self.opt_val = self._add_spec_row(
            sys_card, 3, 2, "Post-Install:", "Auto ZRAM + TLP"
        )

        # Bottom padding inside sys_card
        ctk.CTkFrame(sys_card, height=6, fg_color="transparent").grid(
            row=4, column=0, columnspan=4
        )

        # 3. ISO Selection Card
        iso_card = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            border_color=CARD_BORDER,
            border_width=1,
            corner_radius=4,
        )
        iso_card.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 10))
        iso_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            iso_card,
            text="Linux ISO Image",
            font=("Segoe UI", 13, "bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=12, pady=(10, 6))

        self.iso_entry = ctk.CTkEntry(
            iso_card,
            placeholder_text="Select a Linux .iso file (Ubuntu, Arch, Manjaro, Fedora...)",
            font=("Segoe UI", 12),
            fg_color="#18181a",
            border_color=CARD_BORDER,
            border_width=1,
            corner_radius=4,
            state="readonly",
        )
        self.iso_entry.grid(row=1, column=0, columnspan=2, sticky="ew", padx=(12, 8), pady=(0, 8))

        self.browse_btn = ctk.CTkButton(
            iso_card,
            text="Browse .iso",
            width=105,
            height=30,
            font=("Segoe UI", 12, "bold"),
            fg_color="#2e2e33",
            hover_color="#3a3a40",
            text_color=TEXT_PRIMARY,
            corner_radius=4,
            command=self._browse_iso,
        )
        self.browse_btn.grid(row=1, column=2, sticky="e", padx=(0, 12), pady=(0, 8))

        ctk.CTkLabel(
            iso_card,
            text="Distro Profile:",
            font=("Segoe UI", 12),
            text_color=TEXT_MUTED,
        ).grid(row=2, column=0, sticky="w", padx=(12, 8), pady=(0, 10))

        self.distro_var = ctk.StringVar(value="Auto-Detect")
        self.distro_menu = ctk.CTkOptionMenu(
            iso_card,
            values=DISTRO_OPTIONS,
            variable=self.distro_var,
            font=("Segoe UI", 12),
            fg_color="#18181a",
            button_color="#2e2e33",
            button_hover_color="#3a3a40",
            dropdown_fg_color=CARD_BG,
            corner_radius=4,
            width=230,
            command=self._on_distro_override,
        )
        self.distro_menu.grid(row=2, column=1, sticky="w", pady=(0, 10))

        self.iso_detect_lbl = ctk.CTkLabel(
            iso_card,
            text="No ISO selected",
            font=("Segoe UI", 11),
            text_color=TEXT_MUTED,
            anchor="e",
        )
        self.iso_detect_lbl.grid(row=2, column=2, sticky="e", padx=(8, 12), pady=(0, 10))

        # 4. Progress & Collapsible Log Card
        prog_card = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            border_color=CARD_BORDER,
            border_width=1,
            corner_radius=4,
        )
        prog_card.grid(row=3, column=0, sticky="nsew", padx=16, pady=(0, 10))
        prog_card.grid_columnconfigure(0, weight=1)
        prog_card.grid_rowconfigure(2, weight=1)

        prog_top = ctk.CTkFrame(prog_card, fg_color="transparent")
        prog_top.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        prog_top.grid_columnconfigure(0, weight=1)

        self.status_lbl = ctk.CTkLabel(
            prog_top,
            text="Ready to stage Linux ISO",
            font=("Segoe UI", 12, "bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self.status_lbl.grid(row=0, column=0, sticky="w")

        self.toggle_log_btn = ctk.CTkButton(
            prog_top,
            text="▶ Show Logs",
            width=96,
            height=24,
            font=("Segoe UI", 11),
            fg_color="#2a2a2e",
            hover_color="#36363c",
            text_color=TEXT_MUTED,
            corner_radius=4,
            command=self._toggle_logs,
        )
        self.toggle_log_btn.grid(row=0, column=1, sticky="e")

        self.progress_bar = AeroProgressBar(prog_card, height=24)
        self.progress_bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))

        self.log_box = ctk.CTkTextbox(
            prog_card,
            font=("Consolas", 11),
            fg_color="#121214",
            text_color="#d4d4d8",
            border_color=CARD_BORDER,
            border_width=1,
            corner_radius=4,
            height=135,
            state="disabled",
            wrap="word",
        )
        # Collapsed initially for minimal, clean layout

        # 5. Bottom Action Bar
        action_bar = ctk.CTkFrame(self, fg_color="transparent")
        action_bar.grid(row=4, column=0, sticky="ew", padx=16, pady=(2, 14))
        action_bar.grid_columnconfigure(1, weight=1)

        self.cleanup_btn = ctk.CTkButton(
            action_bar,
            text="Clean Up",
            width=100,
            height=34,
            font=("Segoe UI", 12, "bold"),
            fg_color="#2a2a2e",
            hover_color="#3f1d20",
            border_color=CARD_BORDER,
            border_width=1,
            text_color=TEXT_PRIMARY,
            corner_radius=4,
            command=self._on_cleanup,
        )
        self.cleanup_btn.grid(row=0, column=0, sticky="w")

        self.close_btn = ctk.CTkButton(
            action_bar,
            text="Close",
            width=90,
            height=34,
            font=("Segoe UI", 12),
            fg_color="#2a2a2e",
            hover_color="#36363c",
            border_color=CARD_BORDER,
            border_width=1,
            text_color=TEXT_PRIMARY,
            corner_radius=4,
            command=self.destroy,
        )
        self.close_btn.grid(row=0, column=2, sticky="e", padx=(0, 8))

        self.apply_btn = ctk.CTkButton(
            action_bar,
            text="Apply & Restart",
            width=140,
            height=34,
            font=("Segoe UI", 12, "bold"),
            fg_color=ACCENT_GREEN,
            hover_color=ACCENT_GREEN_HOVER,
            text_color="#052e16",
            corner_radius=4,
            command=self._on_apply_restart,
        )
        self.apply_btn.grid(row=0, column=3, sticky="e")

    def _add_spec_row(
        self, parent: ctk.CTkFrame, row: int, col: int, label: str, value: str
    ) -> ctk.CTkLabel:
        ctk.CTkLabel(
            parent,
            text=label,
            font=("Segoe UI", 11, "bold"),
            text_color=TEXT_MUTED,
            anchor="w",
        ).grid(row=row, column=col, sticky="w", padx=(12, 6), pady=2)

        val_lbl = ctk.CTkLabel(
            parent,
            text=value,
            font=("Segoe UI", 11),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        val_lbl.grid(row=row, column=col + 1, sticky="w", padx=(0, 12), pady=2)
        return val_lbl

    def _load_header_icon(self):
        for candidate in ("icon.png", "icon.ico"):
            path = resource_path(candidate)
            if os.path.exists(path):
                try:
                    img = Image.open(path).convert("RGBA")
                    return ctk.CTkImage(light_image=img, dark_image=img, size=(36, 36))
                except Exception:
                    continue
        return None

    def _toggle_logs(self) -> None:
        self.logs_expanded = not self.logs_expanded
        if self.logs_expanded:
            self.log_box.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 10))
            self.toggle_log_btn.configure(text="▼ Hide Logs")
        else:
            self.log_box.grid_forget()
            self.toggle_log_btn.configure(text="▶ Show Logs")

    def log(self, message: str) -> None:
        def _append():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", message.rstrip() + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.after(0, _append)

    def _set_busy(self, busy: bool) -> None:
        self.is_busy = busy
        state = "disabled" if busy else "normal"
        self.browse_btn.configure(state=state)
        self.distro_menu.configure(state=state)
        self.cleanup_btn.configure(state=state)
        self.apply_btn.configure(state=state)

    # -----------------------------------------------------------------------
    # System & Hardware Inspection
    # -----------------------------------------------------------------------
    def _start_system_inspection(self) -> None:
        threading.Thread(target=self._inspect_system_worker, daemon=True).start()

    def _inspect_system_worker(self) -> None:
        cpu = self._detect_cpu()
        gpu = self._detect_gpu()
        ram_gb = self._detect_ram_gb()
        free_c_gb = self._detect_free_c_gb()
        firmware = self._detect_firmware_mode()
        bitlocker = self._detect_bitlocker_status()

        self.sys_info = {
            "cpu": cpu,
            "gpu": gpu,
            "ram_gb": ram_gb,
            "free_c_gb": free_c_gb,
            "firmware": firmware,
            "bitlocker": bitlocker,
        }

        def _update_ui():
            self.cpu_val.configure(text=self._truncate(cpu, 34))
            self.gpu_val.configure(text=self._truncate(gpu, 34))
            self.ram_val.configure(text=f"{ram_gb:.1f} GB")
            self.disk_val.configure(text=f"{free_c_gb:.1f} GB")
            self.fw_val.configure(text=firmware)

            if bitlocker == "On":
                self.bitlocker_pill.configure(
                    text="BitLocker: On",
                    fg_color=BADGE_RED_BG,
                    text_color=BADGE_RED_FG,
                )
            elif bitlocker == "Off":
                self.bitlocker_pill.configure(
                    text="BitLocker: Off",
                    fg_color=BADGE_GREEN_BG,
                    text_color=BADGE_GREEN_FG,
                )
            else:
                self.bitlocker_pill.configure(
                    text=f"BitLocker: {bitlocker}",
                    fg_color=BADGE_AMBER_BG,
                    text_color=BADGE_AMBER_FG,
                )
            self._refresh_compat_badge()

        self.after(0, _update_ui)
        self.log(
            f"[System] CPU={cpu} | GPU={gpu} | RAM={ram_gb:.1f} GB | "
            f"C: Free={free_c_gb:.1f} GB | Firmware={firmware} | BitLocker={bitlocker}"
        )

    @staticmethod
    def _truncate(text: str, max_len: int) -> str:
        return text if len(text) <= max_len else text[: max_len - 3] + "..."

    def _detect_cpu(self) -> str:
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

    def _detect_gpu(self) -> str:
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

    def _detect_ram_gb(self) -> float:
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

    def _detect_free_c_gb(self) -> float:
        try:
            target = "C:\\" if sys.platform == "win32" else "/"
            return shutil.disk_usage(target).free / (1024 ** 3)
        except Exception:
            return 0.0

    def _detect_firmware_mode(self) -> str:
        if sys.platform != "win32":
            return "UEFI"
        # Win32 GetFirmwareType: 1 = Bios, 2 = Uefi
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

    def _detect_bitlocker_status(self) -> str:
        if sys.platform != "win32":
            return "Off"
        rc, out, err = run_cmd(["manage-bde", "-status", "C:"])
        combined = f"{out}\n{err}"
        if "Protection On" in combined:
            return "On"
        if "Protection Off" in combined:
            return "Off"
        return "Unknown" if rc != 0 else "Off"

    def _refresh_compat_badge(self) -> None:
        firmware = str(self.sys_info.get("firmware", ""))
        ram_gb = float(self.sys_info.get("ram_gb", 0.0))
        heavy = self.iso_info.get("heavy_desktop") == "yes"

        if firmware == "Legacy BIOS":
            self.compat_badge.configure(
                text="Legacy BIOS Detected — UEFI Required",
                fg_color=BADGE_RED_BG,
                text_color=BADGE_RED_FG,
            )
        elif ram_gb > 0 and ram_gb <= 4.5 and heavy:
            self.compat_badge.configure(
                text="Low RAM (<=4.5 GB) — XFCE/LXQt Recommended",
                fg_color=BADGE_AMBER_BG,
                text_color=BADGE_AMBER_FG,
            )
        else:
            self.compat_badge.configure(
                text="Optimal Match — ZRAM Boost Recommended",
                fg_color=BADGE_GREEN_BG,
                text_color=BADGE_GREEN_FG,
            )

    # -----------------------------------------------------------------------
    # ISO Selection & Inspection (pycdlib)
    # -----------------------------------------------------------------------
    def _browse_iso(self) -> None:
        path = filedialog.askopenfilename(
            title="Select Linux ISO",
            filetypes=[("ISO Disk Images", "*.iso"), ("All Files", "*.*")],
        )
        if not path:
            return
        self.iso_path = os.path.normpath(path)
        self.iso_size_bytes = os.path.getsize(self.iso_path)
        self.iso_entry.configure(state="normal")
        self.iso_entry.delete(0, "end")
        self.iso_entry.insert(0, self.iso_path)
        self.iso_entry.configure(state="readonly")

        self.iso_detect_lbl.configure(text="Inspecting ISO...", text_color=TEXT_MUTED)
        threading.Thread(target=self._inspect_iso_worker, args=(self.iso_path,), daemon=True).start()

    def _inspect_iso_worker(self, iso_path: str) -> None:
        info = {
            "family": "unknown",
            "label": "Auto-Detect",
            "kernel": "",
            "initrd": "",
            "volume_id": "",
            "heavy_desktop": "no",
        }
        iso = pycdlib.PyCdlib()
        try:
            iso.open(iso_path)
            # Extract volume ID
            try:
                pvd = iso.pvd
                vol_raw = getattr(pvd, "volume_identifier", b"")
                if isinstance(vol_raw, bytes):
                    info["volume_id"] = vol_raw.decode("utf-8", errors="ignore").strip()
                else:
                    info["volume_id"] = str(vol_raw).strip()
            except Exception:
                pass

            # Collect paths using ISO9660/Joliet/RR walk
            paths_lower: dict[str, str] = {}
            walk_mode = "joliet_path" if iso.has_joliet() else ("rr_path" if iso.has_rock_ridge() else "iso_path")
            try:
                for root, _dirs, files in iso.walk(**{walk_mode: "/"}):
                    for fname in files:
                        clean_name = fname.split(";")[0]
                        full_p = f"{root.rstrip('/')}/{clean_name}"
                        paths_lower[full_p.lower()] = full_p
            except Exception:
                # Fallback to iso_path
                for root, _dirs, files in iso.walk(iso_path="/"):
                    for fname in files:
                        clean_name = fname.split(";")[0]
                        full_p = f"{root.rstrip('/')}/{clean_name}"
                        paths_lower[full_p.lower()] = full_p

            # 1. Ubuntu / Debian / Mint
            if "/casper/vmlinuz" in paths_lower or "/casper/vmlinuz.efi" in paths_lower:
                info["family"] = "apt"
                info["label"] = "Ubuntu / Debian / Mint"
                info["kernel"] = paths_lower.get("/casper/vmlinuz") or paths_lower["/casper/vmlinuz.efi"]
                for cand in ("/casper/initrd", "/casper/initrd.lz", "/casper/initrd.gz", "/casper/initrd.xz"):
                    if cand in paths_lower:
                        info["initrd"] = paths_lower[cand]
                        break
                if not info["initrd"]:
                    info["initrd"] = "/casper/initrd"
            # 2. Arch / EndeavourOS / Manjaro
            elif "/arch/boot/x86_64/vmlinuz-linux" in paths_lower:
                info["family"] = "pacman"
                info["label"] = "Arch / EndeavourOS / Manjaro"
                info["kernel"] = paths_lower["/arch/boot/x86_64/vmlinuz-linux"]
                info["initrd"] = paths_lower.get(
                    "/arch/boot/x86_64/initramfs-linux.img",
                    "/arch/boot/x86_64/initramfs-linux.img",
                )
            elif any(p.startswith("/manjaro") for p in paths_lower) or "/boot/vmlinuz-x86_64" in paths_lower:
                info["family"] = "pacman"
                info["label"] = "Arch / EndeavourOS / Manjaro"
                info["kernel"] = paths_lower.get("/boot/vmlinuz-x86_64", "/boot/vmlinuz-x86_64")
                info["initrd"] = paths_lower.get("/boot/initramfs-x86_64.img", "/boot/initramfs-x86_64.img")
            # 3. Fedora
            elif "/images/pxeboot/vmlinuz" in paths_lower:
                info["family"] = "dnf"
                info["label"] = "Fedora"
                info["kernel"] = paths_lower["/images/pxeboot/vmlinuz"]
                info["initrd"] = paths_lower.get("/images/pxeboot/initrd.img", "/images/pxeboot/initrd.img")
            # Fallback Debian live
            elif "/live/vmlinuz" in paths_lower:
                info["family"] = "apt"
                info["label"] = "Ubuntu / Debian / Mint"
                info["kernel"] = paths_lower["/live/vmlinuz"]
                info["initrd"] = paths_lower.get("/live/initrd.img", "/live/initrd")

            # Heavy desktop heuristic (Ubuntu GNOME, KDE/Plasma, Fedora Workstation)
            hint_str = f"{os.path.basename(iso_path)} {info['volume_id']}".lower()
            lightweight_tokens = ("xfce", "xubuntu", "lxqt", "lubuntu", "mate", "server", "netinst")
            heavy_tokens = ("ubuntu", "gnome", "kde", "kubuntu", "plasma", "workstation")
            if any(t in hint_str for t in heavy_tokens) and not any(t in hint_str for t in lightweight_tokens):
                info["heavy_desktop"] = "yes"

        except Exception as exc:
            self.log(f"[ISO] pycdlib inspection warning: {exc}")
        finally:
            try:
                iso.close()
            except Exception:
                pass
            gc.collect()

        self.iso_info = info

        def _update_ui():
            if info["family"] != "unknown":
                self.distro_var.set(info["label"])
                size_gb = self.iso_size_bytes / (1024 ** 3)
                self.iso_detect_lbl.configure(
                    text=f"Detected: {info['label']} ({size_gb:.2f} GB)",
                    text_color=ACCENT_GREEN,
                )
            else:
                self.iso_detect_lbl.configure(
                    text="Unknown layout — select Distro Profile",
                    text_color=BADGE_AMBER_FG,
                )
            self._refresh_compat_badge()

        self.after(0, _update_ui)
        self.log(
            f"[ISO] Selected {os.path.basename(iso_path)} | Family={info['family']} | "
            f"Kernel={info['kernel'] or 'default'} | VolID={info['volume_id'] or 'N/A'}"
        )

    def _on_distro_override(self, choice: str) -> None:
        mapping = {
            "Ubuntu / Debian / Mint": "apt",
            "Arch / EndeavourOS / Manjaro": "pacman",
            "Fedora": "dnf",
        }
        if choice in mapping:
            self.iso_info["family"] = mapping[choice]
            self.iso_info["label"] = choice
        self._refresh_compat_badge()

    # -----------------------------------------------------------------------
    # Post-Install Linux Performance Optimizer Script
    # -----------------------------------------------------------------------
    @staticmethod
    def build_optimize_script(family: str) -> str:
        header = """#!/usr/bin/env bash
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Please run as root: sudo bash tuxhop-optimize.sh"
  exit 1
fi

echo "=== TuxHop Post-Install Linux Performance Optimizer ==="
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
# preload (optional via AUR if installed)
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
        else:  # apt (Ubuntu / Debian / Mint)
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

    # -----------------------------------------------------------------------
    # GRUB2 Loopback Config Generation
    # -----------------------------------------------------------------------
    def build_grub_cfg(self) -> str:
        family = self.iso_info.get("family", "apt")
        kernel = self.iso_info.get("kernel", "")
        initrd = self.iso_info.get("initrd", "")
        vol_id = self.iso_info.get("volume_id", "")

        if family == "pacman":
            if "/manjaro" in kernel.lower() or "vmlinuz-x86_64" in kernel.lower():
                k = kernel or "/boot/vmlinuz-x86_64"
                i = initrd or "/boot/initramfs-x86_64.img"
                boot_line = (
                    f"    linux (loop){k} misobasedir=manjaro img_loop=/TuxHop/target.iso "
                    f"driver=free nouveau.modeset=1 i915.modeset=1 radeon.modeset=1 quiet"
                )
            else:
                k = kernel or "/arch/boot/x86_64/vmlinuz-linux"
                i = initrd or "/arch/boot/x86_64/initramfs-linux.img"
                label_arg = f"archisolabel={vol_id} " if vol_id else ""
                boot_line = (
                    f"    linux (loop){k} {label_arg}archisobasedir=arch "
                    f"img_loop=/TuxHop/target.iso earlymodules=loop quiet"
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
        else:  # apt (Ubuntu / Debian / Mint)
            if "/live/" in kernel.lower():
                k = kernel or "/live/vmlinuz"
                i = initrd or "/live/initrd.img"
                boot_line = (
                    f"    linux (loop){k} boot=live findiso=/TuxHop/target.iso components quiet splash"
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
            "insmod search_fs_file\n\n"
            'menuentry "TuxHop - Boot Linux ISO from Hard Drive" {\n'
            "    search --no-floppy --file --set=root /TuxHop/target.iso\n"
            "    loopback loop ($root)/TuxHop/target.iso\n"
            f"{boot_line}\n"
            f"{initrd_line}\n"
            "}\n"
        )

    # -----------------------------------------------------------------------
    # Apply & Restart Workflow
    # -----------------------------------------------------------------------
    def _on_apply_restart(self) -> None:
        if self.is_busy:
            return
        if not self.iso_path or not os.path.exists(self.iso_path):
            messagebox.showwarning("No ISO Selected", "Please select a valid Linux .iso file first.")
            return
        if self.sys_info.get("firmware") == "Legacy BIOS":
            messagebox.showerror(
                "UEFI Required",
                "Legacy BIOS mode detected. TuxHop requires UEFI firmware to boot via GRUB2.",
            )
            return

        choice = self.distro_var.get()
        if choice == "Auto-Detect" and self.iso_info.get("family") == "unknown":
            messagebox.showwarning(
                "Distro Profile Needed",
                "Could not auto-detect the ISO layout. Please pick a Distro Profile from the dropdown.",
            )
            return

        grub_src = resource_path("grubx64.efi")
        if not os.path.exists(grub_src):
            messagebox.showerror(
                "Missing grubx64.efi",
                f"Bundled grubx64.efi was not found at:\n{grub_src}",
            )
            return

        self._set_busy(True)
        threading.Thread(target=self._apply_worker, args=(grub_src,), daemon=True).start()

    def _apply_worker(self, grub_src: str) -> None:
        try:
            # 1. Pre-flight BitLocker guard
            self.after(0, lambda: self.status_lbl.configure(text="Checking BitLocker status..."))
            bl_status = self._detect_bitlocker_status()
            if bl_status == "On":
                self.log("[Error] BitLocker / Device Encryption is ON for C:. Staging blocked.")
                self.after(
                    0,
                    lambda: messagebox.showerror(
                        "BitLocker Protection On",
                        "BitLocker / Device Encryption is currently ON for drive C:.\n\n"
                        "GRUB2 cannot read an encrypted Windows partition. Please pause or turn off "
                        "BitLocker / Device Encryption in Windows Settings before using TuxHop.",
                    ),
                )
                self.after(0, lambda: self.progress_bar.reset("Blocked: BitLocker On"))
                return

            # 2. Disk space check (ISO size + 256 MB buffer)
            free_bytes = shutil.disk_usage("C:\\" if sys.platform == "win32" else "/").free
            needed_bytes = self.iso_size_bytes + (256 * 1024 * 1024)
            if free_bytes < needed_bytes:
                free_gb = free_bytes / (1024 ** 3)
                need_gb = needed_bytes / (1024 ** 3)
                self.log(f"[Error] Insufficient space on C:. Free={free_gb:.2f} GB, Need={need_gb:.2f} GB")
                self.after(
                    0,
                    lambda: messagebox.showerror(
                        "Insufficient Disk Space",
                        f"Drive C: has {free_gb:.2f} GB free, but {need_gb:.2f} GB is required.",
                    ),
                )
                self.after(0, lambda: self.progress_bar.reset("Insufficient Space"))
                return

            # 3. Chunked ISO staging (4 MB chunks)
            os.makedirs(STAGING_DIR, exist_ok=True)
            total_bytes = max(1, self.iso_size_bytes)
            total_gb = total_bytes / (1024 ** 3)
            copied = 0

            self.log(f"[Stage] Copying {self.iso_path} -> {STAGING_ISO} in 4 MB chunks...")
            self.after(0, lambda: self.status_lbl.configure(text="Staging Linux ISO to C:\\TuxHop\\target.iso..."))

            with open(self.iso_path, "rb") as src_f, open(STAGING_ISO, "wb") as dst_f:
                while True:
                    buf = src_f.read(CHUNK_SIZE)
                    if not buf:
                        break
                    dst_f.write(buf)
                    copied += len(buf)
                    frac = copied / total_bytes
                    pct = int(round(frac * 100))
                    copied_gb = copied / (1024 ** 3)
                    label = f"{pct}%  ({copied_gb:.2f} / {total_gb:.2f} GB)"
                    self.after(0, lambda f=frac, t=label: self.progress_bar.set_progress(f, t, active=True))

            # 4. Generate C:\TuxHop\tuxhop-optimize.sh
            family = self.iso_info.get("family", "apt")
            script_content = self.build_optimize_script(family)
            with open(OPTIMIZE_SCRIPT, "w", encoding="utf-8", newline="\n") as opt_f:
                opt_f.write(script_content)
            self.log(f"[Optimizer] Generated {OPTIMIZE_SCRIPT} (family={family})")

            # 5. EFI & GRUB2 loopback setup (always unmount S: in finally)
            self.after(0, lambda: self.status_lbl.configure(text="Configuring UEFI GRUB2 loopback..."))
            mounted = False
            try:
                rc, out, err = run_cmd(["mountvol", EFI_MOUNT, "/S"])
                if rc != 0:
                    raise RuntimeError(f"mountvol {EFI_MOUNT} /S failed: {err or out}")
                mounted = True
                os.makedirs(EFI_TUXHOP_DIR, exist_ok=True)
                shutil.copy2(grub_src, os.path.join(EFI_TUXHOP_DIR, "grubx64.efi"))
                grub_cfg_path = os.path.join(EFI_TUXHOP_DIR, "grub.cfg")
                with open(grub_cfg_path, "w", encoding="utf-8", newline="\n") as cfg_f:
                    cfg_f.write(self.build_grub_cfg())
                self.log(f"[EFI] Installed grubx64.efi and grub.cfg to {EFI_TUXHOP_DIR}")
            finally:
                if mounted:
                    run_cmd(["mountvol", EFI_MOUNT, "/D"])
                    self.log(f"[EFI] Unmounted {EFI_MOUNT}")

            # 6. Safe One-Time Boot Entry (bcdedit)
            self.after(0, lambda: self.status_lbl.configure(text="Creating one-time UEFI boot entry..."))
            self._remove_tuxhop_bcd_entries()
            rc, out, err = run_cmd(["bcdedit", "/copy", "{bootmgr}", "/d", "TuxHop"])
            if rc != 0:
                raise RuntimeError(f"bcdedit /copy failed: {err or out}")
            match = re.search(r"\{[0-9a-fA-F-]+\}", out)
            if not match:
                raise RuntimeError(f"Could not parse GUID from bcdedit output: {out}")
            guid = match.group(0)

            rc, out, err = run_cmd(["bcdedit", "/set", guid, "path", r"\EFI\TuxHop\grubx64.efi"])
            if rc != 0:
                raise RuntimeError(f"bcdedit /set path failed: {err or out}")

            rc, out, err = run_cmd(["bcdedit", "/bootsequence", guid])
            if rc != 0:
                raise RuntimeError(f"bcdedit /bootsequence failed: {err or out}")

            self.log(f"[BCD] One-time bootsequence configured for {guid}")
            self.after(0, lambda: self.progress_bar.set_progress(1.0, "100%  Ready to Reboot", active=False))
            self.after(0, lambda: self.status_lbl.configure(text="TuxHop boot entry configured!"))
            self.after(0, self._show_completion_dialog)

        except Exception as exc:
            self.log(f"[Error] {exc}")
            self.after(0, lambda: self.progress_bar.reset("Failed"))
            self.after(0, lambda: self.status_lbl.configure(text="Staging failed — see logs"))
            self.after(0, lambda e=str(exc): messagebox.showerror("TuxHop Error", e))
        finally:
            self.after(0, lambda: self._set_busy(False))

    def _show_completion_dialog(self) -> None:
        msg = (
            "TuxHop is ready for your next reboot!\n\n"
            "• HP Laptop Tip: HP systems often ignore one-time boot entries. "
            "If Windows loads instead, restart and tap F9 repeatedly at the HP logo, "
            "then select 'TuxHop'.\n\n"
            "• Post-Install Optimizer: Once Linux is installed, mount your Windows C: drive "
            "and run:\n"
            "    sudo bash /path/to/C/TuxHop/tuxhop-optimize.sh\n\n"
            "Restart your PC now?"
        )
        if messagebox.askyesno("TuxHop Ready — Restart Now?", msg):
            self.log("[System] Initiating Windows restart...")
            run_cmd(["shutdown", "/r", "/t", "3"])

    # -----------------------------------------------------------------------
    # Clean Up Workflow
    # -----------------------------------------------------------------------
    def _on_cleanup(self) -> None:
        if self.is_busy:
            return
        if not messagebox.askyesno(
            "Confirm Clean Up",
            "Remove C:\\TuxHop, S:\\EFI\\TuxHop, and TuxHop BCD boot entries?",
        ):
            return
        self._set_busy(True)
        self.status_lbl.configure(text="Cleaning up TuxHop files and boot entries...")
        threading.Thread(target=self._cleanup_worker, daemon=True).start()

    def _cleanup_worker(self) -> None:
        errors: list[str] = []
        try:
            if os.path.exists(STAGING_DIR):
                shutil.rmtree(STAGING_DIR, ignore_errors=False)
                self.log(f"[CleanUp] Removed {STAGING_DIR}")
        except Exception as exc:
            errors.append(f"C:\\TuxHop: {exc}")

        mounted = False
        try:
            rc, _out, _err = run_cmd(["mountvol", EFI_MOUNT, "/S"])
            if rc == 0:
                mounted = True
                if os.path.exists(EFI_TUXHOP_DIR):
                    shutil.rmtree(EFI_TUXHOP_DIR, ignore_errors=False)
                    self.log(f"[CleanUp] Removed {EFI_TUXHOP_DIR}")
        except Exception as exc:
            errors.append(f"EFI: {exc}")
        finally:
            if mounted:
                run_cmd(["mountvol", EFI_MOUNT, "/D"])

        try:
            removed = self._remove_tuxhop_bcd_entries()
            self.log(f"[CleanUp] Removed {removed} TuxHop BCD entry(ies).")
        except Exception as exc:
            errors.append(f"BCD: {exc}")

        def _done():
            self._set_busy(False)
            self.progress_bar.reset("Clean Up Complete")
            if errors:
                self.status_lbl.configure(text="Clean Up finished with warnings")
                messagebox.showwarning("Clean Up Warnings", "\n".join(errors))
            else:
                self.status_lbl.configure(text="Clean Up complete")
                messagebox.showinfo("Clean Up Complete", "All TuxHop files and boot entries were removed.")

        self.after(0, _done)

    @staticmethod
    def _remove_tuxhop_bcd_entries() -> int:
        if sys.platform != "win32":
            return 0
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


def main() -> None:
    elevate_if_needed()
    app = TuxHopApp()
    app.mainloop()


if __name__ == "__main__":
    main()
