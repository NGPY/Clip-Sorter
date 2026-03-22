"""
clip_sorter.py — A clip viewing and renaming tool.

Usage:
    python clip_sorter.py

Requirements:
    - Python 3.x (standard library only — tkinter is included)
    - VLC media player installed on your system
    - FFmpeg (optional) — required for trimming

How it works:
    1. Choose a folder containing video clips
    2. Each clip opens in VLC automatically
    3. Drag the trim handles to set in/out points (optional)
    4. Type a new name in the text box (or leave blank to keep the original)
    5. Press Rename & Next (or Enter) to rename/trim and move to the next clip
    6. Skip a clip without renaming using the Skip button
    7. Repeat until all clips are sorted or you exit
"""

import json
import os
import shutil
import subprocess
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import platform
import time

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv",
    ".webm", ".m4v", ".mpg", ".mpeg", ".ts", ".mts",
}

# ---------------------------------------------------------------------------
# Theme
# ---------------------------------------------------------------------------

THEME = {
    "bg":           "#18181b",   # window / outer background
    "surface":      "#27272a",   # card panels
    "surface2":     "#3f3f46",   # inputs, secondary surfaces
    "border":       "#52525b",   # subtle borders
    "text":         "#fafafa",   # primary text
    "text_muted":   "#71717a",   # secondary / hint text
    "accent":       "#6366f1",   # indigo — VLC button, trim active region
    "accent_hover": "#4f46e5",
    "success":      "#22c55e",   # green — Rename & Next
    "success_hover":"#16a34a",
    "font":         ("Segoe UI", 9),
    "font_bold":    ("Segoe UI", 9, "bold"),
    "font_mono":    ("Consolas", 9),
    "font_large":   ("Segoe UI", 11, "bold"),
    "font_small":   ("Segoe UI", 8),
    "font_label":   ("Segoe UI", 7, "bold"),
}


def find_vlc():
    """Return the path to the VLC executable, or None if not found."""
    system = platform.system()
    candidates = []

    if system == "Windows":
        candidates = [
            r"C:\Program Files\VideoLAN\VLC\vlc.exe",
            r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
        ]
    elif system == "Darwin":
        candidates = ["/Applications/VLC.app/Contents/MacOS/VLC"]
    else:
        candidates = ["/usr/bin/vlc", "/usr/local/bin/vlc", "/snap/bin/vlc"]

    for path in candidates:
        if os.path.isfile(path):
            return path

    try:
        result = subprocess.run(
            ["which", "vlc"] if system != "Windows" else ["where", "vlc"],
            capture_output=True, text=True
        )
        path = result.stdout.strip().splitlines()[0]
        if path and os.path.isfile(path):
            return path
    except Exception:
        pass

    return None


def find_ffmpeg():
    """Return the path to the ffmpeg executable, or None if not found."""
    system = platform.system()
    candidates = []

    if system == "Windows":
        candidates = [
            r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
            r"C:\ffmpeg\bin\ffmpeg.exe",
        ]
    elif system == "Darwin":
        candidates = ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"]
    else:
        candidates = ["/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"]

    for path in candidates:
        if os.path.isfile(path):
            return path

    try:
        result = subprocess.run(
            ["which", "ffmpeg"] if system != "Windows" else ["where", "ffmpeg"],
            capture_output=True, text=True
        )
        path = result.stdout.strip().splitlines()[0]
        if path and os.path.isfile(path):
            return path
    except Exception:
        pass

    return None


# ---------------------------------------------------------------------------
# Trim bar widget
# ---------------------------------------------------------------------------

class TrimBar(tk.Canvas):
    """
    A dual-handle range-slider that lets the user drag in-point and out-point
    handles to define a trim region on a video timeline.

    Public API:
        setup(duration)  — call when a new clip is loaded
        reset()          — call when no clip is active
        get_trim()       — returns (start_s, end_s), either may be None
    """

    _PAD   = 18   # horizontal padding (room for handles at the edges)
    _BAR_Y = 46   # bar vertical centre
    _BAR_H = 10   # bar thickness
    _HHH   = 16   # handle half-height
    _HHW   = 7    # handle half-width
    _LBL_Y = 14   # time-label vertical centre
    _TICK_Y_OFF = 5  # offset below bar bottom for tick labels

    def __init__(self, parent, **kwargs):
        kwargs.setdefault("height", 80)
        kwargs.setdefault("highlightthickness", 0)
        super().__init__(parent, **kwargs)

        self.duration = 1.0
        self.start    = 0.0
        self.end      = 1.0
        self._drag    = None    # "start" | "end" | None
        self._enabled = False

        self.bind("<Configure>",       lambda _: self._draw())
        self.bind("<Button-1>",        self._on_click)
        self.bind("<B1-Motion>",       self._on_motion)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Motion>",          self._on_hover)

    # ── Public API ──────────────────────────────────────────────────────────

    def setup(self, duration: float):
        """Initialise the bar for a new clip with the given duration (seconds)."""
        self.duration = max(duration, 0.001)
        self.start    = 0.0
        self.end      = self.duration
        self._enabled = True
        self._draw()

    def reset(self):
        """Disable and clear the bar (shown when no clip is active)."""
        self._enabled = False
        self.duration = 1.0
        self.start    = 0.0
        self.end      = 1.0
        self._draw()

    def get_trim(self):
        """
        Return (start_s, end_s).
        A value is None when the handle is at the clip edge (no trim on that side).
        """
        if not self._enabled:
            return None, None
        s = self.start if self.start > 0.05 else None
        e = self.end   if self.end   < self.duration - 0.05 else None
        return s, e

    # ── Geometry helpers ────────────────────────────────────────────────────

    def _xrange(self):
        return self._PAD, self.winfo_width() - self._PAD

    def _to_x(self, t: float) -> float:
        x0, x1 = self._xrange()
        return x0 + t / self.duration * (x1 - x0)

    def _to_t(self, x: float) -> float:
        x0, x1 = self._xrange()
        if x1 <= x0:
            return 0.0
        return max(0.0, min(self.duration, (x - x0) / (x1 - x0) * self.duration))

    @staticmethod
    def _fmt(t: float) -> str:
        h = int(t // 3600)
        m = int(t % 3600 // 60)
        s = t % 60
        return f"{h}:{m:02d}:{s:05.2f}" if h else f"{m}:{s:05.2f}"

    # ── Drawing ─────────────────────────────────────────────────────────────

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 1:
            return

        if not self._enabled:
            self.create_text(
                w // 2, self.winfo_height() // 2,
                text="Load a clip to enable trimming",
                fill=THEME["text_muted"],
                font=("Segoe UI", 9, "italic"),
            )
            return

        x0, x1 = self._xrange()
        sx = self._to_x(self.start)
        ex = self._to_x(self.end)
        by = self._BAR_Y
        bh = self._BAR_H // 2
        hh = self._HHH
        hw = self._HHW

        # ── Full timeline track ──
        self.create_rectangle(x0, by - bh, x1, by + bh,
                              fill=THEME["surface2"], outline="")

        # ── Kept region ──
        self.create_rectangle(sx, by - bh, ex, by + bh,
                              fill=THEME["accent"], outline="")

        # ── Handles ──
        for cx, tag in ((sx, "hs"), (ex, "he")):
            self.create_rectangle(
                cx - hw, by - hh, cx + hw, by + hh,
                fill=THEME["accent"], outline=THEME["accent_hover"], tags=tag,
            )
            # Three horizontal grip lines
            for dy in (-5, 0, 5):
                self.create_line(
                    cx - hw + 2, by + dy,
                    cx + hw - 2, by + dy,
                    fill="#ffffff", width=1,
                )

        # ── Time labels above handles ──
        min_gap = 54
        lx_s = max(sx, x0 + 28)
        lx_e = min(ex, x1 - 28)
        if lx_e - lx_s < min_gap:
            centre = (lx_s + lx_e) / 2
            lx_s   = centre - min_gap / 2
            lx_e   = centre + min_gap / 2

        for lx, t in ((lx_s, self.start), (lx_e, self.end)):
            self.create_text(
                lx, self._LBL_Y,
                text=self._fmt(t),
                anchor="center",
                fill=THEME["text"],
                font=("Consolas", 8, "bold"),
            )

        # ── Edge tick labels ──
        tick_y = by + bh + self._TICK_Y_OFF
        self.create_text(x0, tick_y, text="0:00.00",
                         anchor="n", fill=THEME["text_muted"], font=("Consolas", 7))
        self.create_text(x1, tick_y, text=self._fmt(self.duration),
                         anchor="n", fill=THEME["text_muted"], font=("Consolas", 7))

    # ── Mouse events ────────────────────────────────────────────────────────

    def _near(self, x, y):
        """Return 'start', 'end', or None for whichever handle is near (x, y)."""
        sx = self._to_x(self.start)
        ex = self._to_x(self.end)
        hw = self._HHW + 6
        hh = self._HHH + 6
        ns = abs(x - sx) <= hw and abs(y - self._BAR_Y) <= hh
        ne = abs(x - ex) <= hw and abs(y - self._BAR_Y) <= hh
        if ns and ne:
            return "start" if x <= (sx + ex) / 2 else "end"
        if ns:
            return "start"
        if ne:
            return "end"
        return None

    def _on_hover(self, event):
        if not self._enabled:
            return
        cursor = "sb_h_double_arrow" if self._near(event.x, event.y) else "arrow"
        self.config(cursor=cursor)

    def _on_click(self, event):
        if not self._enabled:
            return
        self._drag = self._near(event.x, event.y)

    def _on_motion(self, event):
        if not self._drag or not self._enabled:
            return
        t = self._to_t(event.x)
        if self._drag == "start":
            self.start = min(t, self.end - 0.5)
        else:
            self.end = max(t, self.start + 0.5)
        self._draw()

    def _on_release(self, _):
        self._drag = None


# ---------------------------------------------------------------------------
# Main Application
# ---------------------------------------------------------------------------

class ClipSorterApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Clip Sorter")
        self.root.resizable(False, False)
        self.root.configure(bg=THEME["bg"])

        self.vlc_path    = find_vlc()
        self.ffmpeg_path = find_ffmpeg()
        self.folder        = None
        self.output_folder = None
        self.skip_folder   = None
        self.clips: list[str] = []
        self.current_index    = 0
        self.vlc_process: subprocess.Popen | None = None
        self.skipped: list[str]             = []
        self.renamed: list[tuple[str, str]] = []

        self._build_ui()
        self._set_state("idle")

    # -----------------------------------------------------------------------
    # UI construction
    # -----------------------------------------------------------------------

    def _build_ui(self):
        T   = THEME
        PAD = 16

        # Configure ttk progress bar style
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Clip.Horizontal.TProgressbar",
            background=T["accent"],
            troughcolor=T["surface2"],
            bordercolor=T["bg"],
            lightcolor=T["accent"],
            darkcolor=T["accent"],
        )

        # ── Helpers ──────────────────────────────────────────────────────────
        def section_label(parent, text):
            tk.Label(parent, text=text, bg=T["bg"], fg=T["text_muted"],
                     font=T["font_label"]).pack(anchor="w", pady=(0, 3))

        def flat_btn(parent, text, command, bg, fg="#ffffff",
                     hover=None, font=None, padx=14, pady=7):
            b = tk.Button(
                parent, text=text, command=command,
                bg=bg, fg=fg,
                activebackground=hover or bg,
                activeforeground=fg,
                relief="flat", bd=0,
                padx=padx, pady=pady,
                cursor="hand2",
                font=font or T["font_bold"],
            )
            return b

        # ── Header ───────────────────────────────────────────────────────────
        header = tk.Frame(self.root, bg=T["surface"], pady=10, padx=PAD)
        header.pack(fill="x")

        tk.Label(header, text="Clip Sorter", bg=T["surface"], fg=T["text"],
                 font=("Segoe UI", 13, "bold")).pack(side="left")

        folder_row = tk.Frame(header, bg=T["surface"])
        folder_row.pack(side="right")

        self.folder_var = tk.StringVar(value="No folder selected")
        tk.Label(folder_row, textvariable=self.folder_var, bg=T["surface"],
                 fg=T["text_muted"], font=T["font_small"],
                 width=46, anchor="e").pack(side="left", padx=(0, 8))
        flat_btn(folder_row, "Browse File…", self._choose_file,
                 bg=T["surface2"], fg=T["text"], hover=T["border"],
                 padx=12, pady=5).pack(side="left", padx=(0, 6))
        flat_btn(folder_row, "Browse Folder…", self._choose_folder,
                 bg=T["accent"], hover=T["accent_hover"],
                 padx=12, pady=5).pack(side="left")

        # thin separator
        tk.Frame(self.root, bg=T["border"], height=1).pack(fill="x")

        # ── Output folder ────────────────────────────────────────────────────
        out_wrap = tk.Frame(self.root, bg=T["bg"], padx=PAD, pady=6)
        out_wrap.pack(fill="x")
        section_label(out_wrap, "OUTPUT")

        out_card = tk.Frame(out_wrap, bg=T["surface"], padx=10, pady=8)
        out_card.pack(fill="x")

        self.use_output_folder = tk.BooleanVar(value=False)
        self.out_check = tk.Checkbutton(
            out_card,
            text="Move renamed clips to output folder",
            variable=self.use_output_folder,
            command=self._on_output_toggle,
            bg=T["surface"], fg=T["text"],
            selectcolor=T["surface2"],
            activebackground=T["surface"], activeforeground=T["text"],
            font=T["font"],
        )
        self.out_check.pack(side="left")

        self.out_folder_var = tk.StringVar(value="(same folder as source)")
        tk.Label(out_card, textvariable=self.out_folder_var,
                 bg=T["surface"], fg=T["text_muted"], font=T["font_small"],
                 width=34, anchor="w").pack(side="left", padx=8)

        self.out_browse_btn = flat_btn(
            out_card, "Browse…", self._choose_output_folder,
            bg=T["surface2"], fg=T["text_muted"],
            hover=T["border"], padx=10, pady=4,
        )
        self.out_browse_btn.config(state="disabled")
        self.out_browse_btn.pack(side="left")

        skip_row = tk.Frame(out_card, bg=T["surface"])
        skip_row.pack(fill="x", pady=(6, 0))

        self.use_skip_folder = tk.BooleanVar(value=False)
        self.skip_check = tk.Checkbutton(
            skip_row,
            text="Move skipped clips to skip folder",
            variable=self.use_skip_folder,
            command=self._on_skip_folder_toggle,
            bg=T["surface"], fg=T["text"],
            selectcolor=T["surface2"],
            activebackground=T["surface"], activeforeground=T["text"],
            font=T["font"],
        )
        self.skip_check.pack(side="left")

        self.skip_folder_var = tk.StringVar(value="(same folder as source)")
        tk.Label(skip_row, textvariable=self.skip_folder_var,
                 bg=T["surface"], fg=T["text_muted"], font=T["font_small"],
                 width=34, anchor="w").pack(side="left", padx=8)

        self.skip_browse_btn = flat_btn(
            skip_row, "Browse…", self._choose_skip_folder,
            bg=T["surface2"], fg=T["text_muted"],
            hover=T["border"], padx=10, pady=4,
        )
        self.skip_browse_btn.config(state="disabled")
        self.skip_browse_btn.pack(side="left")

        # ── Progress ─────────────────────────────────────────────────────────
        prog_wrap = tk.Frame(self.root, bg=T["bg"], padx=PAD)
        prog_wrap.pack(fill="x", pady=(4, 0))

        self.progress_var = tk.StringVar(value="")
        tk.Label(prog_wrap, textvariable=self.progress_var,
                 bg=T["bg"], fg=T["text_muted"],
                 font=T["font_small"]).pack(side="left")

        self.progress_bar = ttk.Progressbar(
            prog_wrap, length=340, mode="determinate",
            style="Clip.Horizontal.TProgressbar",
        )
        self.progress_bar.pack(side="right", pady=2)

        # ── Current clip ─────────────────────────────────────────────────────
        clip_wrap = tk.Frame(self.root, bg=T["bg"], padx=PAD, pady=6)
        clip_wrap.pack(fill="x")
        section_label(clip_wrap, "CURRENT CLIP")

        clip_card = tk.Frame(clip_wrap, bg=T["surface"], padx=12, pady=10)
        clip_card.pack(fill="x")

        row_file = tk.Frame(clip_card, bg=T["surface"])
        row_file.pack(fill="x", pady=(0, 6))
        tk.Label(row_file, text="File", bg=T["surface"], fg=T["text_muted"],
                 font=T["font_label"], width=7, anchor="e").pack(side="left")
        self.current_name_var = tk.StringVar(value="—")
        tk.Label(row_file, textvariable=self.current_name_var,
                 bg=T["surface"], fg=T["text"], font=T["font_large"],
                 anchor="w").pack(side="left", padx=(8, 0))

        row_rename = tk.Frame(clip_card, bg=T["surface"])
        row_rename.pack(fill="x")
        tk.Label(row_rename, text="Rename", bg=T["surface"], fg=T["text_muted"],
                 font=T["font_label"], width=7, anchor="e").pack(side="left")
        self.new_name_var = tk.StringVar()
        self.name_entry = tk.Entry(
            row_rename, textvariable=self.new_name_var, width=44,
            bg=T["surface2"], fg=T["text"],
            insertbackground=T["text"],
            relief="flat", bd=0, font=T["font"],
            highlightthickness=1,
            highlightbackground=T["border"],
            highlightcolor=T["accent"],
        )
        self.name_entry.pack(side="left", padx=(8, 6), ipady=5)
        tk.Label(row_rename, text="extension kept automatically",
                 bg=T["surface"], fg=T["text_muted"],
                 font=T["font_small"]).pack(side="left")

        # ── Trim ─────────────────────────────────────────────────────────────
        trim_wrap = tk.Frame(self.root, bg=T["bg"], padx=PAD, pady=6)
        trim_wrap.pack(fill="x")
        section_label(trim_wrap, "TRIM")

        trim_card = tk.Frame(trim_wrap, bg=T["surface"], padx=12, pady=8)
        trim_card.pack(fill="x")

        self.trim_bar = TrimBar(trim_card, bg=T["surface"])
        self.trim_bar.pack(fill="x", pady=(0, 6))

        self.keep_untrimmed = tk.BooleanVar(value=True)
        tk.Checkbutton(
            trim_card,
            text="Keep untrimmed backup in source folder  (name_untrimmed.ext)",
            variable=self.keep_untrimmed,
            bg=T["surface"], fg=T["text_muted"],
            selectcolor=T["surface2"],
            activebackground=T["surface"], activeforeground=T["text"],
            font=T["font_small"],
        ).pack(anchor="w")

        # ── Buttons ───────────────────────────────────────────────────────────
        btn_wrap = tk.Frame(self.root, bg=T["bg"], padx=PAD, pady=8)
        btn_wrap.pack(fill="x")

        self.rename_btn = flat_btn(
            btn_wrap, "Rename & Next", self._rename_and_next,
            bg=T["success"], hover=T["success_hover"],
            font=("Segoe UI", 10, "bold"), padx=20, pady=9,
        )
        self.rename_btn.pack(side="left", padx=(0, 8))

        self.open_btn = flat_btn(
            btn_wrap, "Open in VLC", self._open_vlc,
            bg=T["accent"], hover=T["accent_hover"],
            padx=14, pady=9,
        )
        self.open_btn.pack(side="left", padx=(0, 8))

        self.skip_btn = flat_btn(
            btn_wrap, "Skip", self._skip,
            bg=T["surface2"], fg=T["text"], hover=T["border"],
            padx=14, pady=9,
        )
        self.skip_btn.pack(side="left", padx=(0, 8))

        self.reopen_btn = flat_btn(
            btn_wrap, "Reopen", self._open_vlc,
            bg=T["surface2"], fg=T["text"], hover=T["border"],
            padx=14, pady=9,
        )
        self.reopen_btn.pack(side="left")

        # ── Log ───────────────────────────────────────────────────────────────
        log_wrap = tk.Frame(self.root, bg=T["bg"], padx=PAD)
        log_wrap.pack(fill="both", expand=True, pady=(0, PAD))
        section_label(log_wrap, "LOG")

        log_card = tk.Frame(log_wrap, bg=T["surface"])
        log_card.pack(fill="both", expand=True)

        self.log = tk.Text(
            log_card, height=7, state="disabled",
            wrap="word", font=T["font_mono"],
            bg=T["surface"], fg=T["text_muted"],
            insertbackground=T["text"],
            relief="flat", bd=0, padx=10, pady=8,
            selectbackground=T["surface2"],
        )
        scroll = tk.Scrollbar(
            log_card, command=self.log.yview,
            bg=T["surface2"], troughcolor=T["surface"],
            relief="flat", bd=0, width=10,
        )
        self.log.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)

        # ── Keyboard shortcut ─────────────────────────────────────────────────
        self.root.bind("<Return>", lambda _: self._rename_and_next())

        if not self.vlc_path:
            messagebox.showwarning(
                "VLC Not Found",
                "VLC media player was not found on your system.\n"
                "Please install VLC and restart the app, or update the "
                "VLC path in the script (find_vlc function)."
            )

    # -----------------------------------------------------------------------
    # State management
    # -----------------------------------------------------------------------

    def _set_state(self, state: str):
        """Enable/disable controls based on app state."""
        T = THEME
        clip_ready = state == "clip_ready"

        for widget, en_bg, en_fg in [
            (self.rename_btn, T["success"],  "#ffffff"),
            (self.open_btn,   T["accent"],   "#ffffff"),
            (self.skip_btn,   T["surface2"], T["text"]),
            (self.reopen_btn, T["surface2"], T["text"]),
        ]:
            if clip_ready:
                widget.config(state="normal", bg=en_bg, fg=en_fg)
            else:
                widget.config(state="disabled", bg=T["surface"], fg=T["border"])

        self.name_entry.config(
            state="normal" if clip_ready else "disabled",
            bg=T["surface2"] if clip_ready else T["surface"],
        )

    # -----------------------------------------------------------------------
    # Folder selection & clip loading
    # -----------------------------------------------------------------------

    def _on_output_toggle(self):
        enabled = self.use_output_folder.get()
        self.out_browse_btn.config(state="normal" if enabled else "disabled")
        if not enabled:
            self.output_folder = None
            self.out_folder_var.set("(same folder as source)")

    def _choose_output_folder(self):
        folder = filedialog.askdirectory(title="Select output folder for renamed clips")
        if not folder:
            return
        self.output_folder = folder
        self.out_folder_var.set(folder)

    def _on_skip_folder_toggle(self):
        enabled = self.use_skip_folder.get()
        self.skip_browse_btn.config(state="normal" if enabled else "disabled")
        if not enabled:
            self.skip_folder = None
            self.skip_folder_var.set("(same folder as source)")

    def _choose_skip_folder(self):
        folder = filedialog.askdirectory(title="Select folder for skipped clips")
        if not folder:
            return
        self.skip_folder = folder
        self.skip_folder_var.set(folder)

    def _choose_folder(self):
        folder = filedialog.askdirectory(title="Select folder containing clips")
        if not folder:
            return
        self.folder = folder
        self.folder_var.set(folder)
        self._load_clips()

    def _choose_file(self):
        exts = sorted(VIDEO_EXTENSIONS)
        filetypes = [
            ("Video files", " ".join(f"*{e}" for e in exts)),
            ("All files", "*.*"),
        ]
        file_path = filedialog.askopenfilename(
            title="Select a clip to edit", filetypes=filetypes
        )
        if not file_path:
            return
        self.folder = os.path.dirname(file_path)
        filename = os.path.basename(file_path)
        self.folder_var.set(file_path)
        self.clips = [filename]
        self.current_index = 0
        self.skipped.clear()
        self.renamed.clear()
        self._log(f"Single clip selected: {filename}")
        self._load_current_clip()

    def _load_clips(self):
        self.clips = sorted(
            (f for f in os.listdir(self.folder)
            if os.path.splitext(f)[1].lower() in VIDEO_EXTENSIONS
               and os.path.isfile(os.path.join(self.folder, f))),
            key=lambda f: os.path.getmtime(os.path.join(self.folder, f)),
            reverse=True,
        )
        self.current_index = 0
        self.skipped.clear()
        self.renamed.clear()
        self._log(f"Found {len(self.clips)} clip(s) in folder.")

        if not self.clips:
            messagebox.showinfo("No clips", "No supported video files found in that folder.")
            self._set_state("idle")
            return

        self._load_current_clip()

    def _load_current_clip(self):
        if self.current_index >= len(self.clips):
            self._finish()
            return

        name = self.clips[self.current_index]
        stem = os.path.splitext(name)[0]
        self.current_name_var.set(name)
        self.new_name_var.set(stem)

        total = len(self.clips)
        done  = self.current_index
        self.progress_var.set(f"Clip {done + 1} of {total}")
        self.progress_bar["maximum"] = total
        self.progress_bar["value"]   = done

        self._set_state("clip_ready")
        self.name_entry.focus_set()
        self.name_entry.select_range(0, "end")
        self._log(f"[{done+1}/{total}] Ready: {name}")

        # Probe duration and configure trim bar
        file_path = os.path.normpath(os.path.join(self.folder, name))
        duration = self._get_duration(file_path)
        if duration:
            self.trim_bar.setup(duration)
        else:
            self.trim_bar.reset()

        # Auto-open VLC
        self._open_vlc()

    # -----------------------------------------------------------------------
    # VLC
    # -----------------------------------------------------------------------

    def _open_vlc(self):
        if not self.vlc_path:
            messagebox.showerror("VLC Not Found", "Cannot open VLC — executable not found.")
            return
        if self.current_index >= len(self.clips):
            return

        if self.vlc_process and self.vlc_process.poll() is None:
            self.vlc_process.terminate()

        clip_path = os.path.normpath(os.path.join(self.folder, self.clips[self.current_index]))
        try:
            self.vlc_process = subprocess.Popen(
                [self.vlc_path, "--no-one-instance", clip_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self._log(f"Opened in VLC: {self.clips[self.current_index]}")
        except Exception as e:
            messagebox.showerror("VLC Error", f"Failed to open VLC:\n{e}")

    def _close_vlc(self):
        if self.vlc_process and self.vlc_process.poll() is None:
            self.vlc_process.terminate()
            self.vlc_process = None

    # -----------------------------------------------------------------------
    # Rename / Skip / Finish
    # -----------------------------------------------------------------------

    def _rename_and_next(self):
        if self.current_index >= len(self.clips):
            return

        # Close VLC first so it releases its file lock before any file operations.
        self._close_vlc()

        old_name = self.clips[self.current_index]
        new_stem = self.new_name_var.get().strip()
        ext      = os.path.splitext(old_name)[1]

        if not new_stem:
            messagebox.showwarning("Empty name", "Please enter a name for the clip.")
            return

        # Sanitise: remove characters that are illegal in filenames
        illegal   = r'\/:*?"<>|'
        sanitised = "".join(c for c in new_stem if c not in illegal)
        if sanitised != new_stem:
            self._log(f"Removed illegal characters from name → '{sanitised}'")
            new_stem = sanitised

        new_name = new_stem + ext

        if new_name != old_name:
            old_path = os.path.join(self.folder, old_name)
            new_path = os.path.join(self.folder, new_name)

            if os.path.exists(new_path):
                if not messagebox.askyesno(
                    "Name conflict",
                    f"'{new_name}' already exists. Overwrite?"
                ):
                    return
            try:
                os.rename(old_path, new_path)
                self.renamed.append((old_name, new_name))
                self._log(f"Renamed: '{old_name}' → '{new_name}'")
                self.clips[self.current_index] = new_name
            except OSError as e:
                messagebox.showerror("Rename Error", f"Could not rename file:\n{e}")
                return
        else:
            self._log(f"Kept name: '{old_name}'")

        # Apply trim if either handle has been moved from the clip edge
        start_s, end_s = self.trim_bar.get_trim()
        if start_s is not None or end_s is not None:
            if not self.ffmpeg_path:
                messagebox.showerror(
                    "FFmpeg Not Found",
                    "FFmpeg is required for trimming.\n"
                    "Install FFmpeg and make sure it is on your PATH."
                )
                return
            file_path = os.path.normpath(
                os.path.join(self.folder, self.clips[self.current_index])
            )
            if self.keep_untrimmed.get():
                backup_name = new_stem + "_untrimmed" + ext
                backup_path = os.path.normpath(os.path.join(self.folder, backup_name))
                try:
                    shutil.copy2(file_path, backup_path)
                    self._log(f"Backup saved: '{backup_name}'")
                except OSError as e:
                    self._log(f"Could not create untrimmed backup: {e}")

            self._log("Trimming… please wait")
            self.root.update()
            if not self._trim_clip(file_path, start_s, end_s):
                return
            s_str = TrimBar._fmt(start_s) if start_s is not None else "start"
            e_str = TrimBar._fmt(end_s)   if end_s   is not None else "end"
            self._log(f"Trimmed: {s_str} → {e_str}")

        # Move to output folder if the option is enabled
        if self.use_output_folder.get() and self.output_folder:
            current_name = self.clips[self.current_index]
            src = os.path.normpath(os.path.join(self.folder, current_name))
            dst = os.path.normpath(os.path.join(self.output_folder, current_name))
            if os.path.exists(dst):
                if not messagebox.askyesno(
                    "Name conflict",
                    f"'{current_name}' already exists in the output folder. Overwrite?"
                ):
                    return
            try:
                shutil.move(src, dst)
                self._log(f"Moved to output folder: '{current_name}'")
            except OSError as e:
                messagebox.showerror("Move Error", f"Could not move file:\n{e}")
                return

        self.current_index += 1
        self._load_current_clip()

    def _skip(self):
        if self.current_index >= len(self.clips):
            return
        name = self.clips[self.current_index]
        self._close_vlc()

        if self.use_skip_folder.get() and self.skip_folder:
            src = os.path.normpath(os.path.join(self.folder, name))
            dst = os.path.normpath(os.path.join(self.skip_folder, name))
            if os.path.exists(dst):
                if not messagebox.askyesno(
                    "Name conflict",
                    f"'{name}' already exists in the skip folder. Overwrite?"
                ):
                    self._open_vlc()
                    return
            try:
                shutil.move(src, dst)
                self._log(f"Skipped → moved to skip folder: '{name}'")
            except OSError as e:
                messagebox.showerror("Move Error", f"Could not move skipped clip:\n{e}")
                self._open_vlc()
                return
        else:
            self._log(f"Skipped: '{name}'")

        self.skipped.append(name)
        self.current_index += 1
        self._load_current_clip()

    # -----------------------------------------------------------------------
    # Trim / duration helpers
    # -----------------------------------------------------------------------

    def _get_duration(self, file_path: str):
        """Return video duration in seconds via ffprobe, or None on failure."""
        if not self.ffmpeg_path:
            return None
        ffprobe_name = "ffprobe.exe" if platform.system() == "Windows" else "ffprobe"
        ffprobe = os.path.join(os.path.dirname(self.ffmpeg_path), ffprobe_name)
        if not os.path.isfile(ffprobe):
            ffprobe = ffprobe_name  # fall back to PATH
        try:
            result = subprocess.run(
                [ffprobe, "-v", "quiet", "-print_format", "json",
                 "-show_format", file_path],
                capture_output=True, text=True, timeout=10,
            )
            data = json.loads(result.stdout)
            return float(data["format"]["duration"])
        except Exception:
            return None

    def _trim_clip(self, file_path: str, start_s, end_s) -> bool:
        """Trim file_path in-place with ffmpeg. Returns True on success."""
        base, ext = os.path.splitext(file_path)
        tmp_path  = base + "_trimtmp" + ext

        cmd = [self.ffmpeg_path, "-y"]
        if start_s is not None:
            cmd += ["-ss", str(start_s)]
        if end_s is not None:
            cmd += ["-to", str(end_s)]
        cmd += ["-i", file_path, "-c", "copy", tmp_path]

        try:
            result = subprocess.run(cmd, capture_output=True, timeout=300)
        except subprocess.TimeoutExpired:
            messagebox.showerror("Trim Error", "FFmpeg timed out.")
            return False

        if result.returncode != 0:
            err = result.stderr.decode(errors="replace")
            messagebox.showerror("Trim Error", f"FFmpeg failed:\n{err[-500:]}")
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            return False

        try:
            os.remove(file_path)
        except OSError as e:
            messagebox.showerror("Trim Error", f"Failed to replace file:\n{e}")
            return False

        # Retry rename — on Windows, AV/indexer can briefly lock the new file.
        for attempt in range(10):
            try:
                os.rename(tmp_path, file_path)
                return True
            except OSError:
                if attempt == 9:
                    messagebox.showerror("Trim Error", "Failed to replace file: still locked after retries.")
                    return False
                time.sleep(0.3)

    def _finish(self):
        self._set_state("idle")
        self.trim_bar.reset()
        self.current_name_var.set("—")
        self.new_name_var.set("")
        self.progress_var.set("Done!")
        self.progress_bar["value"] = len(self.clips)

        summary = (
            f"All done!\n\n"
            f"  Renamed : {len(self.renamed)}\n"
            f"  Skipped : {len(self.skipped)}\n"
            f"  Total   : {len(self.clips)}"
        )
        self._log("=" * 40)
        self._log(summary)
        messagebox.showinfo("Finished", summary)

    # -----------------------------------------------------------------------
    # Logging
    # -----------------------------------------------------------------------

    def _log(self, message: str):
        self.log.config(state="normal")
        self.log.insert("end", message + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    # -----------------------------------------------------------------------
    # Cleanup on exit
    # -----------------------------------------------------------------------

    def on_close(self):
        self._close_vlc()
        self.root.destroy()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    root = tk.Tk()
    app  = ClipSorterApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
