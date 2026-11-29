import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
import customtkinter as ctk
from PIL import Image

from efi_manager import (
    cleanup_tuxhop_staging,
    install_efi_grub,
    register_bootsequence,
    stage_iso_chunked,
    write_optimize_script,
)
from grub_builder import (
    DISTRO_FAMILY_MAP,
    DISTRO_OPTIONS,
    build_grub_cfg,
    build_optimize_script,
    inspect_iso,
)
from preflight import (
    APP_VERSION,
    STAGING_ISO,
    TuxHopError,
    check_bitlocker_guard,
    check_disk_space_guard,
    elevate_if_needed,
    format_th_log,
    get_c_drive_uuid,
    inspect_system_summary,
    resource_path,
    run_cmd,
)

# ---------------------------------------------------------------------------
# Constants & Themes
# ---------------------------------------------------------------------------
APP_TITLE = "TuxHop"
APP_SUBTITLE = "made by noob"

THEMES: dict[str, dict[str, str]] = {
    "Classic Aero": {
        "bg": "#18181a",
        "card_bg": "#222225",
        "card_border": "#323236",
        "entry_bg": "#18181a",
        "btn_sec_bg": "#2a2a2e",
        "btn_sec_hover": "#36363c",
        "btn_browse_bg": "#2e2e33",
        "btn_browse_hover": "#3a3a40",
        "primary_bg": "#22c55e",
        "primary_hover": "#16a34a",
        "primary_fg": "#052e16",
        "highlight": "#22c55e",
        "pill_bg": "#2a2a2e",
        "pill_fg": "#a1a1aa",
        "text_primary": "#f4f4f5",
        "text_muted": "#a1a1aa",
        "log_bg": "#121214",
        "seg_selected": "#22c55e",
        "seg_selected_hover": "#16a34a",
        "seg_text": "#f4f4f5",
    },
    "Overdrive": {
        "bg": "#0A0A0D",
        "card_bg": "#121218",
        "card_border": "#2d1a22",
        "entry_bg": "#0A0A0D",
        "btn_sec_bg": "#1a1a24",
        "btn_sec_hover": "#2d1520",
        "btn_browse_bg": "#1e1e28",
        "btn_browse_hover": "#2b2b38",
        "primary_bg": "#DC143C",
        "primary_hover": "#b01030",
        "primary_fg": "#ffffff",
        "highlight": "#FFB800",
        "pill_bg": "#24141a",
        "pill_fg": "#FFB800",
        "text_primary": "#f4f4f5",
        "text_muted": "#a1a1aa",
        "log_bg": "#07070a",
        "seg_selected": "#DC143C",
        "seg_selected_hover": "#b01030",
        "seg_text": "#FFB800",
    },
}

BADGE_RED_BG = "#3f1d20"
BADGE_RED_FG = "#f87171"
BADGE_AMBER_BG = "#3b2a14"
BADGE_AMBER_FG = "#fbbf24"
BADGE_GREEN_BG = "#143321"
BADGE_GREEN_FG = "#4ade80"


# ---------------------------------------------------------------------------
# Glossy Windows 7 Aero Progress Bar
# ---------------------------------------------------------------------------
class AeroProgressBar(tk.Canvas):
    """Custom tkinter.Canvas styled after the classic Windows 7 Aero green bar."""

    def __init__(self, master, height: int = 24, bg_color: str = "#222225", **kwargs):
        super().__init__(
            master,
            height=height,
            bg=bg_color,
            highlightthickness=0,
            bd=0,
            **kwargs,
        )
        self._progress = 0.0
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

        self.create_rectangle(0, 0, w - 1, h - 1, outline="#101012", fill="#1a1a1d")
        self.create_rectangle(1, 1, w - 2, h - 2, outline="#2e2e33", fill="#1e1e22")

        inner_x1, inner_y1 = 2, 2
        inner_x2, inner_y2 = w - 3, h - 3
        inner_w = max(1, inner_x2 - inner_x1)
        inner_h = max(1, inner_y2 - inner_y1)
        mid_y = inner_y1 + inner_h // 2

        self.create_rectangle(inner_x1, inner_y1, inner_x2, mid_y, outline="", fill="#252529")
        self.create_rectangle(inner_x1, mid_y, inner_x2, inner_y2, outline="", fill="#1c1c20")

        fill_w = int(round(inner_w * self._progress))
        if fill_w > 2:
            fx2 = inner_x1 + fill_w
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

            self.create_line(inner_x1, inner_y1, fx2, inner_y1, fill="#b7f9c4")
            self.create_line(fx2, inner_y1, fx2, inner_y2, fill="#118227")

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

        self.current_theme_name = "Classic Aero"
        t = THEMES[self.current_theme_name]

        self.title(f"{APP_TITLE} {APP_VERSION}")
        self.geometry("700x620")
        self.minsize(650, 560)
        self.configure(fg_color=t["bg"])

        ico_path = resource_path("icon.ico")
        if os.path.exists(ico_path):
            try:
                self.iconbitmap(ico_path)
            except Exception:
                pass

        self.sys_info: dict[str, object] = {
            "cpu": "Detecting...",
            "gpu": "Detecting...",
            "ram_gb": 0.0,
            "free_c_gb": 0.0,
            "firmware": "Detecting...",
            "bitlocker": "Checking...",
            "secure_boot": "Checking...",
        }
        self.iso_path: str = ""
        self.iso_size_bytes: int = 0
        self.iso_info: dict[str, str] = {
            "family": "unknown",
            "subtype": "",
            "label": "Auto-Detect",
            "kernel": "",
            "initrd": "",
            "volume_id": "",
            "heavy_desktop": "no",
        }
        self.is_busy = False
        self.logs_expanded = False

        self._build_ui()
        self.log(f"[TuxHop {APP_VERSION}] Initialized — ready for Linux ISO staging.")
        self.after(50, self._start_system_inspection)

    # -----------------------------------------------------------------------
    # UI Construction & Theme Switching
    # -----------------------------------------------------------------------
    def _build_ui(self) -> None:
        t = THEMES[self.current_theme_name]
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

        self.title_lbl = ctk.CTkLabel(
            title_row,
            text=APP_TITLE,
            font=("Segoe UI", 18, "bold"),
            text_color=t["text_primary"],
            anchor="w",
        )
        self.title_lbl.pack(side="left")

        self.version_pill = ctk.CTkLabel(
            title_row,
            text=APP_VERSION.upper(),
            font=("Segoe UI", 10, "bold"),
            fg_color=t["pill_bg"],
            text_color=t["pill_fg"],
            corner_radius=4,
            padx=6,
            pady=1,
        )
        self.version_pill.pack(side="left", padx=(8, 0))

        self.sub_lbl = ctk.CTkLabel(
            header,
            text=APP_SUBTITLE,
            font=("Segoe UI", 11),
            text_color=t["text_muted"],
            anchor="w",
        )
        self.sub_lbl.grid(row=1, column=1, sticky="nw")

        right_header = ctk.CTkFrame(header, fg_color="transparent")
        right_header.grid(row=0, column=2, rowspan=2, sticky="e")

        self.theme_toggle = ctk.CTkSegmentedButton(
            right_header,
            values=["Classic Aero", "Overdrive"],
            font=("Segoe UI", 10, "bold"),
            height=24,
            fg_color=t["card_bg"],
            selected_color=t["seg_selected"],
            selected_hover_color=t["seg_selected_hover"],
            unselected_color=t["btn_sec_bg"],
            unselected_hover_color=t["btn_sec_hover"],
            text_color=t["text_primary"],
            command=self._on_theme_change,
        )
        self.theme_toggle.set(self.current_theme_name)
        self.theme_toggle.pack(side="top", anchor="e", pady=(0, 4))

        self.bitlocker_pill = ctk.CTkLabel(
            right_header,
            text="BitLocker: Checking...",
            font=("Segoe UI", 11, "bold"),
            fg_color=t["card_bg"],
            text_color=t["text_muted"],
            corner_radius=4,
            padx=10,
            pady=3,
        )
        self.bitlocker_pill.pack(side="top", anchor="e")

        # 2. Automatic System & Performance Report Card
        self.sys_card = ctk.CTkFrame(
            self,
            fg_color=t["card_bg"],
            border_color=t["card_border"],
            border_width=1,
            corner_radius=4,
        )
        self.sys_card.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 10))
        self.sys_card.grid_columnconfigure((1, 3), weight=1)

        card_top = ctk.CTkFrame(self.sys_card, fg_color="transparent")
        card_top.grid(row=0, column=0, columnspan=4, sticky="ew", padx=12, pady=(10, 6))
        card_top.grid_columnconfigure(0, weight=1)

        self.sys_title_lbl = ctk.CTkLabel(
            card_top,
            text="Automatic System & Performance Report",
            font=("Segoe UI", 13, "bold"),
            text_color=t["text_primary"],
            anchor="w",
        )
        self.sys_title_lbl.grid(row=0, column=0, sticky="w")

        self.compat_badge = ctk.CTkLabel(
            card_top,
            text="Inspecting Hardware...",
            font=("Segoe UI", 11, "bold"),
            fg_color=t["pill_bg"],
            text_color=t["text_muted"],
            corner_radius=4,
            padx=8,
            pady=3,
        )
        self.compat_badge.grid(row=0, column=1, sticky="e")

        self.cpu_val = self._add_spec_row(self.sys_card, 1, 0, "CPU:", "Detecting...")
        self.ram_val = self._add_spec_row(self.sys_card, 1, 2, "Total RAM:", "Detecting...")
        self.gpu_val = self._add_spec_row(self.sys_card, 2, 0, "GPU:", "Detecting...")
        self.disk_val = self._add_spec_row(self.sys_card, 2, 2, "C: Free:", "Detecting...")
        self.fw_val = self._add_spec_row(self.sys_card, 3, 0, "Firmware:", "Detecting...")
        self.sb_val = self._add_spec_row(self.sys_card, 3, 2, "Secure Boot:", "Checking...")

        ctk.CTkFrame(self.sys_card, height=6, fg_color="transparent").grid(
            row=4, column=0, columnspan=4
        )

        # 3. ISO Selection Card
        self.iso_card = ctk.CTkFrame(
            self,
            fg_color=t["card_bg"],
            border_color=t["card_border"],
            border_width=1,
            corner_radius=4,
        )
        self.iso_card.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 10))
        self.iso_card.grid_columnconfigure(1, weight=1)

        self.iso_title_lbl = ctk.CTkLabel(
            self.iso_card,
            text="Linux ISO Image",
            font=("Segoe UI", 13, "bold"),
            text_color=t["text_primary"],
            anchor="w",
        )
        self.iso_title_lbl.grid(row=0, column=0, columnspan=3, sticky="w", padx=12, pady=(10, 6))

        self.iso_entry = ctk.CTkEntry(
            self.iso_card,
            placeholder_text="Select a Linux .iso file (Ubuntu, Mint, Pop!_OS, Arch, CachyOS, Fedora...)",
            font=("Segoe UI", 12),
            fg_color=t["entry_bg"],
            border_color=t["card_border"],
            border_width=1,
            corner_radius=4,
            state="readonly",
        )
        self.iso_entry.grid(row=1, column=0, columnspan=2, sticky="ew", padx=(12, 8), pady=(0, 8))

        self.browse_btn = ctk.CTkButton(
            self.iso_card,
            text="Browse .iso",
            width=105,
            height=30,
            font=("Segoe UI", 12, "bold"),
            fg_color=t["btn_browse_bg"],
            hover_color=t["btn_browse_hover"],
            text_color=t["text_primary"],
            corner_radius=4,
            command=self._browse_iso,
        )
        self.browse_btn.grid(row=1, column=2, sticky="e", padx=(0, 12), pady=(0, 8))

        ctk.CTkLabel(
            self.iso_card,
            text="Distro Profile:",
            font=("Segoe UI", 12),
            text_color=t["text_muted"],
        ).grid(row=2, column=0, sticky="w", padx=(12, 8), pady=(0, 10))

        self.distro_var = ctk.StringVar(value="Auto-Detect")
        self.distro_menu = ctk.CTkOptionMenu(
            self.iso_card,
            values=DISTRO_OPTIONS,
            variable=self.distro_var,
            font=("Segoe UI", 12),
            fg_color=t["entry_bg"],
            button_color=t["btn_browse_bg"],
            button_hover_color=t["btn_browse_hover"],
            dropdown_fg_color=t["card_bg"],
            corner_radius=4,
            width=245,
            command=self._on_distro_override,
        )
        self.distro_menu.grid(row=2, column=1, sticky="w", pady=(0, 10))

        self.iso_detect_lbl = ctk.CTkLabel(
            self.iso_card,
            text="No ISO selected",
            font=("Segoe UI", 11),
            text_color=t["text_muted"],
            anchor="e",
        )
        self.iso_detect_lbl.grid(row=2, column=2, sticky="e", padx=(8, 12), pady=(0, 10))

        # 4. Progress & Collapsible Log Card
        self.prog_card = ctk.CTkFrame(
            self,
            fg_color=t["card_bg"],
            border_color=t["card_border"],
            border_width=1,
            corner_radius=4,
        )
        self.prog_card.grid(row=3, column=0, sticky="nsew", padx=16, pady=(0, 10))
        self.prog_card.grid_columnconfigure(0, weight=1)
        self.prog_card.grid_rowconfigure(2, weight=1)

        prog_top = ctk.CTkFrame(self.prog_card, fg_color="transparent")
        prog_top.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        prog_top.grid_columnconfigure(0, weight=1)

        self.status_lbl = ctk.CTkLabel(
            prog_top,
            text="Ready to stage Linux ISO",
            font=("Segoe UI", 12, "bold"),
            text_color=t["text_primary"],
            anchor="w",
        )
        self.status_lbl.grid(row=0, column=0, sticky="w")

        self.toggle_log_btn = ctk.CTkButton(
            prog_top,
            text="▶ Show Logs",
            width=96,
            height=24,
            font=("Segoe UI", 11),
            fg_color=t["btn_sec_bg"],
            hover_color=t["btn_sec_hover"],
            text_color=t["text_muted"],
            corner_radius=4,
            command=self._toggle_logs,
        )
        self.toggle_log_btn.grid(row=0, column=1, sticky="e")

        self.progress_bar = AeroProgressBar(self.prog_card, height=24, bg_color=t["card_bg"])
        self.progress_bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))

        self.log_box = ctk.CTkTextbox(
            self.prog_card,
            font=("Consolas", 11),
            fg_color=t["log_bg"],
            text_color="#d4d4d8",
            border_color=t["card_border"],
            border_width=1,
            corner_radius=4,
            height=135,
            state="disabled",
            wrap="word",
        )

        # 5. Bottom Action Bar
        action_bar = ctk.CTkFrame(self, fg_color="transparent")
        action_bar.grid(row=4, column=0, sticky="ew", padx=16, pady=(2, 14))
        action_bar.grid_columnconfigure(1, weight=1)

        self.cleanup_btn = ctk.CTkButton(
            action_bar,
            text="Unstage / Cleanup",
            width=135,
            height=34,
            font=("Segoe UI", 12, "bold"),
            fg_color=t["btn_sec_bg"],
            hover_color="#3f1d20",
            border_color=t["card_border"],
            border_width=1,
            text_color=t["text_primary"],
            corner_radius=4,
            command=self.bites_the_dust_cleanup,
        )
        self.cleanup_btn.grid(row=0, column=0, sticky="w")

        self.close_btn = ctk.CTkButton(
            action_bar,
            text="Close",
            width=90,
            height=34,
            font=("Segoe UI", 12),
            fg_color=t["btn_sec_bg"],
            hover_color=t["btn_sec_hover"],
            border_color=t["card_border"],
            border_width=1,
            text_color=t["text_primary"],
            corner_radius=4,
            command=self.destroy,
        )
        self.close_btn.grid(row=0, column=2, sticky="e", padx=(0, 8))

        self.apply_btn = ctk.CTkButton(
            action_bar,
            text="Apply & Restart",
            width=145,
            height=34,
            font=("Segoe UI", 12, "bold"),
            fg_color=t["primary_bg"],
            hover_color=t["primary_hover"],
            text_color=t["primary_fg"],
            corner_radius=4,
            command=self._on_apply_restart,
        )
        self.apply_btn.grid(row=0, column=3, sticky="e")

    def _on_theme_change(self, theme_name: str) -> None:
        if theme_name not in THEMES:
            return
        self.current_theme_name = theme_name
        t = THEMES[theme_name]

        self.configure(fg_color=t["bg"])
        self.version_pill.configure(fg_color=t["pill_bg"], text_color=t["pill_fg"])
        self.theme_toggle.configure(
            fg_color=t["card_bg"],
            selected_color=t["seg_selected"],
            selected_hover_color=t["seg_selected_hover"],
            unselected_color=t["btn_sec_bg"],
            unselected_hover_color=t["btn_sec_hover"],
        )

        for card in (self.sys_card, self.iso_card, self.prog_card):
            card.configure(fg_color=t["card_bg"], border_color=t["card_border"])

        self.iso_entry.configure(fg_color=t["entry_bg"], border_color=t["card_border"])
        self.browse_btn.configure(fg_color=t["btn_browse_bg"], hover_color=t["btn_browse_hover"])
        self.distro_menu.configure(
            fg_color=t["entry_bg"],
            button_color=t["btn_browse_bg"],
            button_hover_color=t["btn_browse_hover"],
            dropdown_fg_color=t["card_bg"],
        )
        self.toggle_log_btn.configure(fg_color=t["btn_sec_bg"], hover_color=t["btn_sec_hover"])
        self.progress_bar.configure(bg=t["card_bg"])
        self.log_box.configure(fg_color=t["log_bg"], border_color=t["card_border"])
        self.cleanup_btn.configure(fg_color=t["btn_sec_bg"], border_color=t["card_border"])
        self.close_btn.configure(
            fg_color=t["btn_sec_bg"],
            hover_color=t["btn_sec_hover"],
            border_color=t["card_border"],
        )
        self.apply_btn.configure(
            fg_color=t["primary_bg"],
            hover_color=t["primary_hover"],
            text_color=t["primary_fg"],
        )
        if self.iso_info.get("family", "unknown") != "unknown":
            self.iso_detect_lbl.configure(text_color=t["highlight"])
        self.log(f"[Theme] Switched UI theme to '{theme_name}'.")

    def _add_spec_row(
        self, parent: ctk.CTkFrame, row: int, col: int, label: str, value: str
    ) -> ctk.CTkLabel:
        t = THEMES[self.current_theme_name]
        ctk.CTkLabel(
            parent,
            text=label,
            font=("Segoe UI", 11, "bold"),
            text_color=t["text_muted"],
            anchor="w",
        ).grid(row=row, column=col, sticky="w", padx=(12, 6), pady=2)

        val_lbl = ctk.CTkLabel(
            parent,
            text=value,
            font=("Segoe UI", 11),
            text_color=t["text_primary"],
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
        self.sys_info = inspect_system_summary()
        cpu = str(self.sys_info["cpu"])
        gpu = str(self.sys_info["gpu"])
        ram_gb = float(self.sys_info["ram_gb"])
        free_c_gb = float(self.sys_info["free_c_gb"])
        firmware = str(self.sys_info["firmware"])
        bitlocker = str(self.sys_info["bitlocker"])
        secure_boot = str(self.sys_info["secure_boot"])

        def _update_ui():
            self.cpu_val.configure(text=self._truncate(cpu, 32))
            self.gpu_val.configure(text=self._truncate(gpu, 32))
            self.ram_val.configure(text=f"{ram_gb:.1f} GB")
            self.disk_val.configure(text=f"{free_c_gb:.1f} GB")
            self.fw_val.configure(text=firmware)
            if secure_boot == "On":
                self.sb_val.configure(text="On (Disable in BIOS)", text_color=BADGE_AMBER_FG)
            elif secure_boot == "Off":
                self.sb_val.configure(text="Off (OK)", text_color=BADGE_GREEN_FG)
            else:
                self.sb_val.configure(text=secure_boot, text_color=THEMES[self.current_theme_name]["text_muted"])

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
            f"C: Free={free_c_gb:.1f} GB | Firmware={firmware} | "
            f"BitLocker={bitlocker} | SecureBoot={secure_boot}"
        )
        if secure_boot == "On":
            self.log(format_th_log("TH-1003"))

    @staticmethod
    def _truncate(text: str, max_len: int) -> str:
        return text if len(text) <= max_len else text[: max_len - 3] + "..."

    def _refresh_compat_badge(self) -> None:
        firmware = str(self.sys_info.get("firmware", ""))
        ram_gb = float(self.sys_info.get("ram_gb", 0.0))
        secure_boot = str(self.sys_info.get("secure_boot", ""))
        heavy = self.iso_info.get("heavy_desktop") == "yes"

        if firmware == "Legacy BIOS":
            self.compat_badge.configure(
                text="Legacy BIOS Detected — UEFI Required",
                fg_color=BADGE_RED_BG,
                text_color=BADGE_RED_FG,
            )
        elif secure_boot == "On":
            self.compat_badge.configure(
                text="TH-1003: Secure Boot On (Disable in UEFI)",
                fg_color=BADGE_AMBER_BG,
                text_color=BADGE_AMBER_FG,
            )
        elif ram_gb > 0 and ram_gb <= 4.5 and heavy:
            self.compat_badge.configure(
                text="Low RAM (<=4.5 GB) — XFCE/LXQt Recommended",
                fg_color=BADGE_AMBER_BG,
                text_color=BADGE_AMBER_FG,
            )
        else:
            self.compat_badge.configure(
                text="Optimal Match — ZRAM Boost Ready",
                fg_color=BADGE_GREEN_BG,
                text_color=BADGE_GREEN_FG,
            )

    # -----------------------------------------------------------------------
    # ISO Selection & Inspection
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

        self.iso_detect_lbl.configure(
            text="Inspecting ISO...",
            text_color=THEMES[self.current_theme_name]["text_muted"],
        )
        threading.Thread(
            target=self._inspect_iso_worker, args=(self.iso_path,), daemon=True
        ).start()

    def _inspect_iso_worker(self, iso_path: str) -> None:
        info, warning = inspect_iso(iso_path)
        if warning:
            self.log(f"[ISO] {warning}")
        self.iso_info = info

        def _update_ui():
            t = THEMES[self.current_theme_name]
            if info["family"] != "unknown":
                self.distro_var.set(info["label"])
                size_gb = self.iso_size_bytes / (1024 ** 3)
                self.iso_detect_lbl.configure(
                    text=f"Detected: {info['label']} ({size_gb:.2f} GB)",
                    text_color=t["highlight"],
                )
            else:
                self.iso_detect_lbl.configure(
                    text="Unknown layout — select Distro Profile",
                    text_color=BADGE_AMBER_FG,
                )
            self._refresh_compat_badge()

        self.after(0, _update_ui)
        self.log(
            f"[ISO] Selected {os.path.basename(iso_path)} | Family={info['family']} "
            f"({info['subtype'] or 'generic'}) | Kernel={info['kernel'] or 'default'} | "
            f"VolID={info['volume_id'] or 'N/A'}"
        )

    def _on_distro_override(self, choice: str) -> None:
        if choice in DISTRO_FAMILY_MAP:
            self.iso_info["family"] = DISTRO_FAMILY_MAP[choice]
            self.iso_info["label"] = choice
        self._refresh_compat_badge()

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

        if self.sys_info.get("secure_boot") == "On":
            self.log(format_th_log("TH-1003"))
            proceed = messagebox.askyesno(
                "TH-1003: Secure Boot Enabled",
                "Secure Boot is currently ENABLED on this PC.\n\n"
                "Unsigned grubx64.efi will be blocked by UEFI until you disable Secure Boot "
                "in your BIOS/UEFI settings.\n\n"
                "Continue staging anyway?",
            )
            if not proceed:
                self.status_lbl.configure(text="Staging cancelled (TH-1003 Secure Boot)")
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
            # 1. Pre-flight BitLocker guard (TH-1001)
            self.after(0, lambda: self.status_lbl.configure(text="Checking BitLocker status..."))
            check_bitlocker_guard()

            # 2. Pre-flight Disk Space guard: ISO size + 2 GB (TH-1002)
            self.after(0, lambda: self.status_lbl.configure(text="Verifying C: free disk space..."))
            check_disk_space_guard(self.iso_size_bytes)

            # 3. Resolve C: NTFS partition UUID for GRUB2 (TH-2002)
            self.after(0, lambda: self.status_lbl.configure(text="Resolving C: partition UUID..."))
            c_drive_uuid = get_c_drive_uuid()
            self.log(f"[UUID] Resolved C: NTFS UUID = {c_drive_uuid}")

            # 4. Chunked ISO staging (4 MB chunks)
            self.log(f"[Stage] Copying {self.iso_path} -> {STAGING_ISO} in 4 MB chunks...")
            self.after(0, lambda: self.status_lbl.configure(text="Staging Linux ISO to C:\\TuxHop\\target.iso..."))
            stage_iso_chunked(
                self.iso_path,
                self.iso_size_bytes,
                lambda f, t: self.after(0, lambda frac=f, txt=t: self.progress_bar.set_progress(frac, txt, active=True)),
            )

            # 5. Generate C:\TuxHop\tuxhop-optimize.sh
            family = self.iso_info.get("family", "apt")
            write_optimize_script(build_optimize_script(family))
            self.log(f"[Optimizer] Generated C:\\TuxHop\\tuxhop-optimize.sh (family={family})")

            # 6. EFI & GRUB2 loopback setup (TH-2001, always unmounts S:)
            self.after(0, lambda: self.status_lbl.configure(text="Configuring UEFI GRUB2 loopback..."))
            grub_cfg = build_grub_cfg(self.iso_info, c_drive_uuid)
            install_efi_grub(grub_src, grub_cfg, self.log)

            # 7. Safe One-Time Boot Entry (TH-3001)
            self.after(0, lambda: self.status_lbl.configure(text="Creating one-time UEFI boot entry..."))
            register_bootsequence(self.log)

            self.after(0, lambda: self.progress_bar.set_progress(1.0, "100%  Ready to Reboot", active=False))
            self.after(0, lambda: self.status_lbl.configure(text="TuxHop boot entry configured!"))
            self.after(0, self._show_completion_dialog)

        except TuxHopError as exc:
            self.log(exc.log_line)
            self.after(0, lambda: self.progress_bar.reset(f"Blocked: {exc.code}"))
            self.after(0, lambda c=exc.code: self.status_lbl.configure(text=f"Failed ({c}) — see logs"))
            self.after(0, lambda e=exc: messagebox.showerror(f"{e.code}: {e.title}", e.message))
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
    # One-Click Cleanup / Unstage ("Bites the Dust")
    # -----------------------------------------------------------------------
    def bites_the_dust_cleanup(self) -> None:
        """One-click cleanup of S:\\EFI\\TuxHop, C:\\TuxHop\\target.iso, and BCD bootsequence."""
        if self.is_busy:
            return
        if not messagebox.askyesno(
            "Confirm Unstage / Cleanup",
            "Remove S:\\EFI\\TuxHop, C:\\TuxHop\\target.iso, and reset pending TuxHop boot entries?",
        ):
            return
        self._set_busy(True)
        self.status_lbl.configure(text="Unstaging TuxHop files and boot entries...")
        threading.Thread(target=self._cleanup_worker, daemon=True).start()

    def _cleanup_worker(self) -> None:
        errors = cleanup_tuxhop_staging(self.log)

        def _done():
            self._set_busy(False)
            self.progress_bar.reset("Ready")
            if errors:
                self.status_lbl.configure(text="Cleanup finished with warnings")
                messagebox.showwarning("Cleanup Warnings", "\n".join(errors))
            else:
                self.status_lbl.configure(text="Unstage / Cleanup complete")
                messagebox.showinfo(
                    "Cleanup Complete",
                    "S:\\EFI\\TuxHop, C:\\TuxHop\\target.iso, and TuxHop boot entries were cleanly removed.",
                )

        self.after(0, _done)


def main() -> None:
    elevate_if_needed()
    app = TuxHopApp()
    app.mainloop()


if __name__ == "__main__":
    main()
