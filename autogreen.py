import ctypes
import json
import os
import sys
import threading
import time
import tkinter as tk
import urllib.request
from tkinter import messagebox, colorchooser

import customtkinter as ctk
import keyboard
import mss
import numpy as np
from PIL import Image
from pynput import mouse as pmouse


# ---------------------------- SETTINGS ----------------------------

FONT_FAMILY = "Cheeky Rabbit"   # overwritten by _set_active_theme

WHITE_THRESHOLD = 200
GREEN_THRESHOLD = 120
GREEN_DOMINANCE = 1.4

CAPTURE_INTERVAL = 0.006
PREVIEW_INTERVAL_MS = 10

MACRO_KEY_DELAY = 0.020

# How often the UI polls detector state. The detector thread never touches
# Tk widgets; the UI reads shared state on this fixed tick instead.
UI_TICK_MS = 16

TUNING_DEFAULTS = {
    "white_threshold": WHITE_THRESHOLD,
    "green_threshold": GREEN_THRESHOLD,
    "green_dominance": GREEN_DOMINANCE,
    "capture_interval": CAPTURE_INTERVAL,
    "preview_interval_ms": PREVIEW_INTERVAL_MS,
    "macro_key_delay": MACRO_KEY_DELAY,
}


def apply_tuning_settings(values):
    global WHITE_THRESHOLD, GREEN_THRESHOLD, GREEN_DOMINANCE
    global CAPTURE_INTERVAL, PREVIEW_INTERVAL_MS, MACRO_KEY_DELAY
    WHITE_THRESHOLD = int(values["white_threshold"])
    GREEN_THRESHOLD = int(values["green_threshold"])
    GREEN_DOMINANCE = float(values["green_dominance"])
    CAPTURE_INTERVAL = float(values["capture_interval"])
    PREVIEW_INTERVAL_MS = int(values["preview_interval_ms"])
    MACRO_KEY_DELAY = float(values["macro_key_delay"])


# ---------------------------- AUTO-UPDATE ----------------------------

APP_VERSION = "1.0.0"

# The repo is expected to contain these two files on the `main` branch:
#   autogreen.py   - the app itself (with APP_VERSION = "x.y.z" near the top)
#   version.txt    - just the newest version number, e.g. 1.0.1
UPDATE_REPO = "driftedlover/practical-tools"
UPDATE_BRANCH = "main"
UPDATE_SCRIPT_NAME = "autogreen.py"
UPDATE_VERSION_FILE = "version.txt"
UPDATE_TIMEOUT = 8


def _raw_url(name):
    return f"https://raw.githubusercontent.com/{UPDATE_REPO}/{UPDATE_BRANCH}/{name}"


def _http_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "autogreen-updater"})
    with urllib.request.urlopen(req, timeout=UPDATE_TIMEOUT) as resp:
        return resp.read()


def _parse_version(text):
    parts = []
    for piece in str(text).strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def check_for_update():
    """Returns the newest version string if it is newer than APP_VERSION, else None."""
    latest = _http_get(_raw_url(UPDATE_VERSION_FILE)).decode("utf-8").strip()
    if _parse_version(latest) > _parse_version(APP_VERSION):
        return latest
    return None


def download_and_install_update():
    """Downloads the new script, sanity-checks it, and swaps it in. Keeps a .bak copy.
    Returns the path of the script that was replaced."""
    if getattr(sys, "frozen", False):
        raise RuntimeError("Auto-update only works when running the .py file, "
                           "not a packaged .exe.")
    script_path = os.path.abspath(__file__)
    data = _http_get(_raw_url(UPDATE_SCRIPT_NAME))
    text = data.decode("utf-8")

    # Refuse to install anything that isn't valid Python or isn't this app.
    compile(text, UPDATE_SCRIPT_NAME, "exec")
    if "class App(" not in text or "APP_VERSION" not in text:
        raise RuntimeError("Downloaded file doesn't look like autogreen.")

    tmp_path = script_path + ".new"
    with open(tmp_path, "wb") as f:
        f.write(data)
    try:
        if os.path.exists(script_path + ".bak"):
            os.remove(script_path + ".bak")
        os.replace(script_path, script_path + ".bak")
        os.replace(tmp_path, script_path)
    except Exception:
        if os.path.exists(script_path + ".bak") and not os.path.exists(script_path):
            os.replace(script_path + ".bak", script_path)
        raise
    return script_path


def launch_new_instance():
    """Start a fresh copy of this script (the caller then closes the old one)."""
    import subprocess
    subprocess.Popen([sys.executable] + sys.argv)


# ---------------------------- TIMING (Windows) ----------------------------

def _enable_precise_timing():
    """Ask Windows for 1 ms timer resolution and above-normal priority so the
    capture loop runs at a steady rate even when a game is hogging the CPU."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception:
        pass
    try:
        k32 = ctypes.windll.kernel32
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x00008000)  # ABOVE_NORMAL
    except Exception:
        pass


def _disable_precise_timing():
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.winmm.timeEndPeriod(1)
    except Exception:
        pass


# ---------------------------- THEMES ----------------------------

THEME_PRESETS = {
    "cozy": {
        "label": "Cozy (default)",
        "font_family": "Cheeky Rabbit",
        "bg": "#FDFBF7", "surface": "#FFFFFF", "surface_2": "#F2EFE9",
        "border": "#E6E0D4", "text": "#4A4036", "text_dim": "#9C9186",
        "accent": "#FF9E9E", "danger": "#FF7B7B",
    },
    "midnight": {
        "label": "Midnight",
        "font_family": "Segoe UI",
        "bg": "#1E1E22", "surface": "#2A2A30", "surface_2": "#242429",
        "border": "#3A3A42", "text": "#ECE9E4", "text_dim": "#9C94A0",
        "accent": "#7DA7FF", "danger": "#FF6B6B",
    },
    "mint": {
        "label": "Mint",
        "font_family": "Segoe UI",
        "bg": "#F4FBF7", "surface": "#FFFFFF", "surface_2": "#E6F4EC",
        "border": "#CCE5D6", "text": "#2F4A3E", "text_dim": "#7F9C8C",
        "accent": "#4CC38A", "danger": "#FF7B7B",
    },
    "rose": {
        "label": "Rose",
        "font_family": "Georgia",
        "bg": "#FFF6F8", "surface": "#FFFFFF", "surface_2": "#FBE6EC",
        "border": "#EBC9D3", "text": "#4A2F39", "text_dim": "#A77F8E",
        "accent": "#F06292", "danger": "#E53950",
    },
    "ocean": {
        "label": "Ocean",
        "font_family": "Segoe UI",
        "bg": "#F2F8FC", "surface": "#FFFFFF", "surface_2": "#E0EEF7",
        "border": "#C0D6E5", "text": "#274A5E", "text_dim": "#7799AD",
        "accent": "#3F9FD9", "danger": "#FF7B7B",
    },
    "mono": {
        "label": "Monochrome",
        "font_family": "Consolas",
        "bg": "#F7F7F7", "surface": "#FFFFFF", "surface_2": "#EDEDED",
        "border": "#D6D6D6", "text": "#2E2E2E", "text_dim": "#8A8A8A",
        "accent": "#4A4A4A", "danger": "#C0392B",
    },
}

THEME_DEFAULTS = {k: v for k, v in THEME_PRESETS["cozy"].items() if k != "label"}
THEME_TOKENS = ["bg", "surface", "surface_2", "border", "text", "text_dim",
                "accent", "danger", "font_family"]
# tokens that are actual colors (get a color picker row)
COLOR_TOKENS = [t for t in THEME_TOKENS if t != "font_family"]

BG        = THEME_DEFAULTS["bg"]
SURFACE   = THEME_DEFAULTS["surface"]
SURFACE_2 = THEME_DEFAULTS["surface_2"]
BORDER    = THEME_DEFAULTS["border"]
TEXT      = THEME_DEFAULTS["text"]
TEXT_DIM  = THEME_DEFAULTS["text_dim"]
ACCENT    = THEME_DEFAULTS["accent"]
DANGER    = THEME_DEFAULTS["danger"]


def _set_active_theme(theme):
    global BG, SURFACE, SURFACE_2, BORDER, TEXT, TEXT_DIM, ACCENT, DANGER, FONT_FAMILY
    BG          = theme.get("bg", THEME_DEFAULTS["bg"])
    SURFACE     = theme.get("surface", THEME_DEFAULTS["surface"])
    SURFACE_2   = theme.get("surface_2", THEME_DEFAULTS["surface_2"])
    BORDER      = theme.get("border", THEME_DEFAULTS["border"])
    TEXT        = theme.get("text", THEME_DEFAULTS["text"])
    TEXT_DIM    = theme.get("text_dim", THEME_DEFAULTS["text_dim"])
    ACCENT      = theme.get("accent", THEME_DEFAULTS["accent"])
    DANGER      = theme.get("danger", THEME_DEFAULTS["danger"])
    FONT_FAMILY = theme.get("font_family", THEME_DEFAULTS["font_family"])


# ---------------------------- PERSISTENCE ----------------------------

def _settings_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "autogreen")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.path.expanduser("~")
    return d


SETTINGS_PATH = os.path.join(_settings_dir(), "settings.json")


def load_settings():
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        return data
    except Exception:
        return {}


def save_settings(data):
    try:
        tmp = SETTINGS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, SETTINGS_PATH)
    except Exception as e:
        print("save_settings failed:", repr(e))


PYNPUT_BTN_NAME = {
    pmouse.Button.left:   "left",
    pmouse.Button.right:  "right",
    pmouse.Button.middle: "middle",
    pmouse.Button.x1:     "x",
    pmouse.Button.x2:     "x2",
}

_MOUSE_SEND_MAP = {
    "x1":           pmouse.Button.x1,
    "x2":           pmouse.Button.x2,
    "mouse_left":   pmouse.Button.left,
    "mouse_right":  pmouse.Button.right,
    "mouse_middle": pmouse.Button.middle,
}


# ============================================================
# MACRO ENGINE
# ============================================================

class Macro:
    def __init__(self, name, keys, delay=MACRO_KEY_DELAY):
        self.name = name
        self.keys = list(keys)
        self.delay = delay
        self.binding = None
        self.binding_is_mouse = False
        self.running = False
        self._lock = threading.Lock()

    def run_async(self):
        with self._lock:
            if self.running:
                return
            self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def _send(self, key):
        btn = _MOUSE_SEND_MAP.get(key)
        if btn is not None:
            pmouse.Controller().click(btn)
        else:
            keyboard.send(key)

    def _run(self):
        try:
            for i, key in enumerate(self.keys):
                try:
                    self._send(key)
                except Exception:
                    pass
                if i < len(self.keys) - 1:
                    time.sleep(self.delay)
        finally:
            with self._lock:
                self.running = False


class MacroManager:
    def __init__(self):
        self.macros = [
            Macro("zxc", ["z", "x", "c"]),
            Macro("cxz", ["c", "x", "z"]),
            Macro("stepback", ["v", "v"]),
        ]
        self._listeners = []
        self._mouse_listener = None
        self._reload_lock = threading.Lock()
        self._start_mouse_listener()

    def _start_mouse_listener(self):
        def on_click(x, y, button, pressed):
            if not pressed:
                return
            name = PYNPUT_BTN_NAME.get(button)
            if name is None:
                return
            for m in self.macros:
                if m.binding_is_mouse and m.binding == name:
                    m.run_async()

        self._mouse_listener = pmouse.Listener(on_click=on_click)
        self._mouse_listener.daemon = True
        self._mouse_listener.start()

    def reload_hooks(self):
        with self._reload_lock:
            for h in self._listeners:
                try:
                    keyboard.unhook(h)
                except Exception:
                    pass
            self._listeners.clear()

            for m in self.macros:
                if m.binding and not m.binding_is_mouse:
                    try:
                        h = keyboard.on_press_key(
                            m.binding,
                            lambda _e, _m=m: _m.run_async(),
                            suppress=False,
                        )
                        self._listeners.append(h)
                    except Exception:
                        pass

    def shutdown(self):
        for h in self._listeners:
            try:
                keyboard.unhook(h)
            except Exception:
                pass
        self._listeners.clear()
        if self._mouse_listener is not None:
            try:
                self._mouse_listener.stop()
            except Exception:
                pass

    def to_dict(self):
        return {
            "macros": {
                m.name: {
                    "binding": m.binding,
                    "binding_is_mouse": m.binding_is_mouse,
                }
                for m in self.macros
            }
        }

    def apply_dict(self, data):
        if not isinstance(data, dict):
            print("apply_dict: data is not a dict:", type(data))
            return
        if "macros" in data and isinstance(data["macros"], dict):
            macros = data["macros"]
        elif all(isinstance(v, dict) for v in data.values()) and data:
            macros = data
        else:
            print("apply_dict: no 'macros' dict in saved data")
            return

        names_in_list = {m.name for m in self.macros}
        print("apply_dict: manager names:", sorted(names_in_list))
        print("apply_dict: json names:   ", sorted(macros.keys()))

        for m in self.macros:
            if m.name == "stepback":
                entry = macros.get("stepback")
                if not isinstance(entry, dict) or entry.get("binding") in (None, ""):
                    m.binding = "`"
                    m.binding_is_mouse = False
                    print("apply_dict: stepback -> default '`'")
                    break

        for m in self.macros:
            entry = macros.get(m.name)
            if not isinstance(entry, dict):
                print(f"apply_dict: no entry for {m.name!r}")
                continue
            binding = entry.get("binding")
            is_mouse = bool(entry.get("binding_is_mouse", False))
            if binding is None or not isinstance(binding, str):
                if not (m.name == "stepback" and m.binding == "`"):
                    m.binding = None
                    m.binding_is_mouse = False
            else:
                m.binding = binding
                m.binding_is_mouse = is_mouse
            print(f"apply_dict: {m.name} -> {m.binding!r} mouse={m.binding_is_mouse}")


# ============================================================
# THEME COLOR PICKER ROW
# ============================================================

class ColorRow(ctk.CTkFrame):
    def __init__(self, parent, token, label, value, on_change):
        super().__init__(parent, fg_color=SURFACE, corner_radius=12,
                         border_width=2, border_color=BORDER)
        self.token = token
        self._on_change = on_change
        self._value = value

        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self, text=label,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=TEXT, anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=(14, 8), pady=10)

        self.hex_label = ctk.CTkLabel(
            self, text=value,
            font=ctk.CTkFont(family="Consolas", size=12),
            text_color=TEXT_DIM, width=90,
        )
        self.hex_label.grid(row=0, column=1, padx=(0, 8))

        self.swatch = ctk.CTkButton(
            self, text="", width=40, height=26, corner_radius=8,
            fg_color=value, hover_color=value, border_width=2,
            border_color=BORDER, command=self._pick,
        )
        self.swatch.grid(row=0, column=2, padx=(0, 14))

    def _pick(self):
        rgb, hexval = colorchooser.askcolor(color=self._value)
        if not hexval:
            return
        self.set_color(hexval.upper())
        self._on_change(self.token, self._value)

    def set_color(self, value):
        self._value = value
        self.hex_label.configure(text=value)
        self.swatch.configure(fg_color=value, hover_color=value)

    def get_color(self):
        return self._value


# ============================================================
# DETECTOR VIEW
# ============================================================

class DetectorView(ctk.CTkFrame):
    def __init__(self, parent, settings=None):
        super().__init__(parent, fg_color=BG, corner_radius=0)

        self._settings = settings if isinstance(settings, dict) else {}

        self.region = None
        self.running = False
        self.stop_event = threading.Event()
        self.closing = False
        self.worker = None

        self.key_lock = threading.Lock()
        self.held_keys = set()
        self.auto_released = False

        self.baseline_lock = threading.Lock()
        self.baseline_gap = None

        # Shared state written by the detector thread, read by the UI tick.
        self.frame_lock = threading.Lock()
        self.latest_frame = None            # RGB frame (only captured when preview is on)
        self.latest_result = None           # (gap, green_y, white_y) for the preview overlay
        self.frame_id = 0
        self.latest_state = (False, None, 0.0, None)  # (active, result, progress, baseline)
        self._last_release = None           # (keys, progress) of the last auto-release
        self._pending_error = None

        # UI-side bookkeeping
        self._rendered_frame_id = -1
        self._last_preview_t = 0.0
        self._last_bar = None
        self._after_id = None

        self.threshold_pct = 85
        self.preview_enabled_flag = True
        self.preview_photo = None
        self.hook_handles = []

        self._apply_saved_settings()

        self._build_ui()
        self._install_keyboard_hooks()
        self._refresh_saved_widgets()
        self._after_id = self.after(UI_TICK_MS, self._refresh_ui)

    def _apply_saved_settings(self):
        s = self._settings.get("detector", {})
        if not isinstance(s, dict):
            return

        region = s.get("region")
        if isinstance(region, dict):
            try:
                r = {
                    "left":   int(region["left"]),
                    "top":    int(region["top"]),
                    "width":  int(region["width"]),
                    "height": int(region["height"]),
                }
                if r["width"] >= 6 and r["height"] >= 6:
                    self.region = r
            except Exception:
                pass

        try:
            tp = int(s.get("threshold_pct", self.threshold_pct))
            self.threshold_pct = max(1, min(100, tp))
        except Exception:
            pass

        try:
            self.preview_enabled_flag = bool(
                s.get("preview_enabled", self.preview_enabled_flag)
            )
        except Exception:
            pass

    def _refresh_saved_widgets(self):
        if self.region is not None:
            self.region_label.configure(
                text=f"{self.region['width']} × {self.region['height']} "
                     f"@ ({self.region['left']}, {self.region['top']})",
                text_color=TEXT,
            )
        if hasattr(self, "threshold_display"):
            self.threshold_display.configure(text=f"{self.threshold_pct}%")
        if hasattr(self, "threshold_slider"):
            try:
                self.threshold_slider.set(self.threshold_pct)
            except Exception:
                pass
        if hasattr(self, "preview_var"):
            try:
                self.preview_var.set(bool(self.preview_enabled_flag))
            except Exception:
                pass
        if not self.preview_enabled_flag:
            try:
                self.preview_label.configure(image=None,
                                             text="preview off",
                                             text_color=TEXT_DIM)
            except Exception:
                pass

    def to_dict(self):
        return {
            "detector": {
                "region": self.region,
                "threshold_pct": int(self.threshold_pct),
                "preview_enabled": bool(self.preview_enabled_flag),
            }
        }

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=0, minsize=300)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        left.grid(row=0, column=0, sticky="nsew", padx=(16, 8), pady=16)
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            left, text="autogreen",
            font=ctk.CTkFont(family=FONT_FAMILY, size=22, weight="bold"),
            text_color=TEXT, anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 2))

        self.header_state = ctk.CTkLabel(
            left, text="idle",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14),
            text_color=TEXT_DIM, anchor="w",
        )
        self.header_state.grid(row=1, column=0, sticky="w", pady=(0, 16))

        ctk.CTkLabel(
            left, text="region",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=TEXT, anchor="w",
        ).grid(row=2, column=0, sticky="w", pady=(0, 4))

        self.region_label = ctk.CTkLabel(
            left, text="not selected",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=TEXT_DIM, anchor="w",
        )
        self.region_label.grid(row=3, column=0, sticky="w", pady=(0, 6))

        ctk.CTkButton(
            left, text="Select region",
            command=self.select_region,
            fg_color=SURFACE, hover_color=SURFACE_2,
            text_color=TEXT, border_width=2, border_color=BORDER,
            height=36, corner_radius=12,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
        ).grid(row=4, column=0, sticky="ew", pady=(0, 18))

        ctk.CTkLabel(
            left, text="release at",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=TEXT, anchor="w",
        ).grid(row=5, column=0, sticky="w", pady=(0, 4))

        self.threshold_display = ctk.CTkLabel(
            left, text=f"{self.threshold_pct}%",
            font=ctk.CTkFont(family=FONT_FAMILY, size=16, weight="bold"),
            text_color=ACCENT, anchor="w",
        )
        self.threshold_display.grid(row=6, column=0, sticky="w", pady=(0, 2))

        self.threshold_slider = ctk.CTkSlider(
            left, from_=1, to=100, number_of_steps=99,
            command=self._on_threshold_change,
            progress_color=ACCENT, button_color=ACCENT,
            button_hover_color=DANGER, fg_color=SURFACE_2,
            height=16, corner_radius=8,
        )
        self.threshold_slider.set(self.threshold_pct)
        self.threshold_slider.grid(row=7, column=0, sticky="ew", pady=(0, 18))

        self.preview_var = tk.BooleanVar(value=self.preview_enabled_flag)
        ctk.CTkCheckBox(
            left, text="show preview",
            variable=self.preview_var,
            command=self._on_preview_toggle,
            fg_color=ACCENT, hover_color=DANGER,
            checkmark_color=BG, text_color=TEXT,
            border_color=BORDER, border_width=2,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14),
            checkbox_width=20, checkbox_height=20, corner_radius=6,
        ).grid(row=8, column=0, sticky="w", pady=(0, 18))

        self.progress_label = ctk.CTkLabel(
            left, text="--",
            font=ctk.CTkFont(family=FONT_FAMILY, size=32, weight="bold"),
            text_color=TEXT, anchor="w",
        )
        self.progress_label.grid(row=9, column=0, sticky="w", pady=(0, 4))

        self.progress_bar = ctk.CTkProgressBar(
            left, height=12, corner_radius=6,
            progress_color=ACCENT, fg_color=SURFACE_2,
        )
        self.progress_bar.set(0.0)
        self.progress_bar.grid(row=10, column=0, sticky="ew", pady=(0, 8))

        self.gap_label = ctk.CTkLabel(
            left, text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=TEXT_DIM, anchor="w",
        )
        self.gap_label.grid(row=11, column=0, sticky="w", pady=(0, 4))

        self.state_label = ctk.CTkLabel(
            left, text="waiting for input",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=TEXT_DIM, anchor="w", justify="left", wraplength=260,
        )
        self.state_label.grid(row=12, column=0, sticky="w")

        self.key_label = ctk.CTkLabel(
            left, text="keys: none",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=TEXT_DIM, anchor="w",
        )
        self.key_label.grid(row=13, column=0, sticky="w", pady=(2, 0))

        self.start_btn = ctk.CTkButton(
            left, text="Start",
            command=self.toggle_monitor,
            fg_color=ACCENT, hover_color=DANGER,
            text_color=BG, height=44, corner_radius=12,
            font=ctk.CTkFont(family=FONT_FAMILY, size=18, weight="bold"),
        )
        self.start_btn.grid(row=14, column=0, sticky="ew", pady=(18, 8))

        ctk.CTkLabel(
            left,
            text="hold E or Space to scan. released automatically at threshold.",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=TEXT_DIM, anchor="w", justify="left", wraplength=260,
        ).grid(row=15, column=0, sticky="w", pady=(4, 0))

        right = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=16,
                             border_width=2, border_color=BORDER)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 16), pady=16)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(0, weight=1)

        self.preview_label = ctk.CTkLabel(
            right, text="", fg_color=SURFACE_2, corner_radius=12,
            font=ctk.CTkFont(family=FONT_FAMILY, size=16),
        )
        self.preview_label.grid(row=0, column=0, sticky="nsew",
                                padx=10, pady=10)

    def _on_threshold_change(self, value):
        self.threshold_pct = int(round(float(value)))
        if hasattr(self, "threshold_display"):
            self.threshold_display.configure(text=f"{self.threshold_pct}%")
        self._save_now()

    def _on_preview_toggle(self):
        self.preview_enabled_flag = bool(self.preview_var.get())
        if not self.preview_enabled_flag:
            self.preview_label.configure(image=None,
                                         text="preview off",
                                         text_color=TEXT_DIM)
        else:
            self._rendered_frame_id = -1  # force a redraw on the next frame
        self._save_now()

    def _save_now(self):
        cb = getattr(self, "_on_change_callback", None)
        if cb is not None:
            try:
                cb()
            except Exception:
                pass

    def _install_keyboard_hooks(self):
        self.hook_handles = [
            keyboard.on_press_key("e", lambda _e: self._key_down("e"),
                                  suppress=False),
            keyboard.on_release_key("e", lambda _e: self._key_up("e"),
                                    suppress=False),
            keyboard.on_press_key("space", lambda _e: self._key_down("space"),
                                  suppress=False),
            keyboard.on_release_key("space", lambda _e: self._key_up("space"),
                                    suppress=False),
        ]

    def _key_down(self, key_name):
        with self.key_lock:
            was_idle = not self.held_keys
            self.held_keys.add(key_name)
            should_reset = was_idle and not self.auto_released
        if should_reset:
            self._last_release = None   # a new scan starts: forget the old release message
            self._reset_baseline()

    def _key_up(self, key_name):
        with self.key_lock:
            self.held_keys.discard(key_name)
            all_released = not self.held_keys
            if all_released:
                self.auto_released = False
        if all_released:
            self._reset_baseline()

    def _snapshot_keys(self):
        with self.key_lock:
            return set(self.held_keys), self.auto_released

    def _reset_baseline(self):
        with self.baseline_lock:
            self.baseline_gap = None

    def select_region(self):
        if self.running:
            messagebox.showinfo("Stop first",
                                "Stop monitoring before selecting a region.")
            return

        overlay = tk.Toplevel(self)
        overlay.attributes("-fullscreen", True)
        overlay.attributes("-topmost", True)
        overlay.attributes("-alpha", 0.3)
        overlay.configure(bg="black")
        overlay.title("select region")

        canvas = tk.Canvas(overlay, cursor="cross", bg="black",
                           highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        canvas.create_text(
            24, 24, anchor="nw", fill="white",
            text="drag to select · esc to cancel",
            font=(FONT_FAMILY, 18),
        )

        start = {"x": 0, "y": 0}
        rect_id = {"v": None}

        def on_press(event):
            start["x"], start["y"] = event.x, event.y
            if rect_id["v"] is not None:
                canvas.delete(rect_id["v"])
            rect_id["v"] = canvas.create_rectangle(
                event.x, event.y, event.x, event.y,
                outline=ACCENT, width=3,
            )

        def on_drag(event):
            if rect_id["v"] is not None:
                canvas.coords(rect_id["v"], start["x"], start["y"],
                              event.x, event.y)

        def on_release(event):
            x1, x2 = sorted((start["x"], event.x))
            y1, y2 = sorted((start["y"], event.y))
            w, h = x2 - x1, y2 - y1
            if w >= 6 and h >= 6:
                self.region = {"left": x1, "top": y1,
                               "width": w, "height": h}
                self.region_label.configure(
                    text=f"{w} × {h} @ ({x1}, {y1})",
                    text_color=TEXT,
                )
                self._reset_baseline()
                self._set_status("region set")
                self._save_now()
            else:
                self._set_status("selection too small")
            overlay.destroy()

        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_release)
        overlay.bind("<Escape>", lambda _e: overlay.destroy())

    def toggle_monitor(self):
        if self.running:
            self._stop_monitor()
        else:
            if not self.region:
                messagebox.showwarning("No region", "Select a region first.")
                return
            self._start_monitor()

    def _start_monitor(self):
        # A fresh Event per worker: an old worker that hasn't exited yet can
        # never be "revived" by clearing a shared event.
        self.stop_event = threading.Event()
        self.latest_state = (False, None, 0.0, None)
        self._last_release = None
        self._pending_error = None
        self.running = True
        self.start_btn.configure(text="Stop",
                                 fg_color=DANGER, hover_color=ACCENT)
        self.header_state.configure(text="monitoring", text_color=ACCENT)
        self._set_status("hold E or Space to scan")
        self.worker = threading.Thread(
            target=self._monitor_loop, args=(self.stop_event,), daemon=True
        )
        self.worker.start()

    def _stop_monitor(self):
        self.running = False
        self.stop_event.set()
        self.latest_state = (False, None, 0.0, None)
        self.start_btn.configure(text="Start",
                                 fg_color=ACCENT, hover_color=DANGER)
        self.header_state.configure(text="idle", text_color=TEXT_DIM)
        self._set_status("stopped")

    # -------------------- detection --------------------

    @staticmethod
    def _analyze(bgra):
        """bgra: HxWx4 uint8 array straight from mss (B, G, R, A order).
        Returns (gap, green_y, white_y) medians, or None."""
        if bgra is None or bgra.size == 0:
            return None
        h, w = bgra.shape[:2]
        if h < 3 or w < 3:
            return None

        b = bgra[:, :, 0]
        g = bgra[:, :, 1]
        r = bgra[:, :, 2]

        wt = WHITE_THRESHOLD
        white_mask = (r >= wt) & (g >= wt) & (b >= wt)
        if not white_mask.any():
            return None

        gf = g.astype(np.float32)
        rf = r.astype(np.float32)
        bf = b.astype(np.float32)
        dom = np.float32(GREEN_DOMINANCE)
        green_mask = ((g >= GREEN_THRESHOLD)
                      & (gf >= rf * dom)
                      & (gf >= bf * dom))
        if not green_mask.any():
            return None

        # First white pixel in every column (0 if the column has none).
        has_white = white_mask.any(axis=0)
        white_first = white_mask.argmax(axis=0)

        # Last green pixel above that white pixel, per column, fully vectorized.
        rows = np.arange(h)[:, None]
        green_above = green_mask & (rows < white_first[None, :])
        has_green = green_above.any(axis=0)
        last_green = (h - 1) - green_above[::-1].argmax(axis=0)

        valid = has_white & (white_first > 0) & has_green
        if not valid.any():
            return None

        wy = white_first[valid]
        gy = last_green[valid]
        gaps = np.maximum(0, wy - gy - 1)

        return (int(round(float(np.median(gaps)))),
                int(round(float(np.median(gy)))),
                int(round(float(np.median(wy)))))

    def _monitor_loop(self, stop_event):
        try:
            with mss.MSS() as sct:
                next_t = time.perf_counter()
                while not stop_event.is_set():
                    held, already_released = self._snapshot_keys()
                    active = bool(held) and not already_released
                    preview_on = self.preview_enabled_flag
                    region = self.region

                    # Nothing to do: wait cheaply (and wake instantly on Stop).
                    if region is None or (not active and not preview_on):
                        stop_event.wait(CAPTURE_INTERVAL)
                        next_t = time.perf_counter()
                        continue

                    bgra = np.asarray(sct.grab(region))
                    result = self._analyze(bgra) if active else None

                    progress = 0.0
                    baseline = None

                    if result:
                        gap = result[0]
                        with self.baseline_lock:
                            if self.baseline_gap is None:
                                self.baseline_gap = max(gap, 1)
                            baseline = self.baseline_gap

                        if baseline <= 1:
                            progress = 100.0
                        else:
                            progress = ((baseline - gap) / (baseline - 1)) * 100.0
                        progress = max(0.0, min(100.0, progress))

                    # Only pay for the RGB copy when the preview is shown.
                    if preview_on:
                        rgb = bgra[:, :, 2::-1].copy()
                        with self.frame_lock:
                            self.latest_frame = rgb
                            self.latest_result = result
                            self.frame_id += 1

                    self.latest_state = (active, result, progress, baseline)

                    if result and progress >= self.threshold_pct:
                        self._trigger_release(progress)

                    # Fixed-rate pacing without drift.
                    next_t += CAPTURE_INTERVAL
                    delay = next_t - time.perf_counter()
                    if delay > 0:
                        time.sleep(delay)
                    else:
                        next_t = time.perf_counter()  # fell behind: don't burst to catch up

        except Exception as exc:
            if not self.closing:
                self._pending_error = str(exc)

    def _trigger_release(self, progress):
        with self.key_lock:
            if self.auto_released:
                return
            self.auto_released = True
            keys_to_release = set(self.held_keys)
            self._last_release = (sorted(keys_to_release), progress)

        for k in keys_to_release:
            try:
                keyboard.release(k)
            except Exception:
                pass

    # -------------------- UI --------------------

    def _set_status(self, text):
        if not self.closing:
            self.state_label.configure(text=text)

    @staticmethod
    def _set_text(label, text, color=None):
        """Configure a label only if something actually changed."""
        if label.cget("text") != text or (
                color is not None and label.cget("text_color") != color):
            if color is None:
                label.configure(text=text)
            else:
                label.configure(text=text, text_color=color)

    def _set_progress(self, pct):
        self._set_text(self.progress_label, f"{pct:.1f}%")
        if self._last_bar != pct:
            self._last_bar = pct
            self.progress_bar.set(pct / 100.0)

    def _sync_scan_labels(self, auto_released):
        active, result, progress, baseline = self.latest_state
        release = self._last_release

        if auto_released and release:
            keys, pct = release
            self._set_text(self.header_state, "released", DANGER)
            self._set_text(self.state_label,
                           f"released {', '.join(keys) or 'key'} at {pct:.0f}%",
                           DANGER)
            self._set_progress(pct)
            return

        if active:
            self._set_text(self.header_state, "scanning", ACCENT)
            if result:
                baseline_txt = "—" if baseline is None else str(baseline)
                self._set_text(self.state_label, "scanning", TEXT_DIM)
                self._set_progress(progress)
                self._set_text(self.gap_label, f"gap {result[0]} · base {baseline_txt}")
            else:
                self._set_text(self.state_label, "waiting for green + white", TEXT_DIM)
            return

        # Idle: no keys held. Keep showing the last release until a new scan starts.
        self._set_text(self.header_state, "monitoring", ACCENT)
        if release:
            keys, pct = release
            self._set_text(self.state_label,
                           f"released {', '.join(keys) or 'key'} at {pct:.0f}%",
                           DANGER)
        else:
            self._set_text(self.state_label, "hold E or Space to scan", TEXT_DIM)

    def _refresh_ui(self):
        if self.closing:
            return
        try:
            self._tick()
        except Exception as exc:
            print("ui tick failed:", repr(exc))
        self._after_id = self.after(UI_TICK_MS, self._refresh_ui)

    def _tick(self):
        held, auto_released = self._snapshot_keys()
        self._set_text(self.key_label,
                       "keys: " + (", ".join(sorted(held)) or "none"),
                       TEXT if held else TEXT_DIM)

        err = self._pending_error
        if err is not None:
            self._pending_error = None
            self._stop_monitor()
            self._set_status(f"stopped due to error: {err}")

        if self.running:
            self._sync_scan_labels(auto_released)

        if self.preview_enabled_flag:
            now = time.perf_counter()
            if now - self._last_preview_t >= PREVIEW_INTERVAL_MS / 1000.0:
                with self.frame_lock:
                    fid = self.frame_id
                    frame = self.latest_frame
                    result = self.latest_result
                # Frames are replaced, never mutated, so no copy is needed here.
                if frame is not None and fid != self._rendered_frame_id:
                    self._rendered_frame_id = fid
                    self._last_preview_t = now
                    self._render_preview(frame, result)

    def _render_preview(self, rgb, result):
        display = rgb

        if result:
            display = rgb.copy()
            _gap, gy, wy = result
            h = display.shape[0]
            display[max(0, gy - 1):min(h, gy + 2), :, :] = (0, 200, 0)
            display[max(0, wy - 1):min(h, wy + 2), :, :] = (0, 200, 200)
            if wy > gy + 1:
                display[gy + 1:wy, :, :] = (
                    display[gy + 1:wy, :, :] * 0.6
                    + np.array([200, 130, 40]) * 0.4
                ).astype(np.uint8)

        pil = Image.fromarray(display)

        cw = max(self.preview_label.winfo_width(), 1)
        ch = max(self.preview_label.winfo_height(), 1)
        scale = min(cw / pil.width, ch / pil.height)
        new_size = (max(1, int(pil.width * scale)),
                    max(1, int(pil.height * scale)))
        pil = pil.resize(new_size, Image.Resampling.NEAREST)

        photo = ctk.CTkImage(light_image=pil, dark_image=pil, size=new_size)
        self.preview_photo = photo
        self.preview_label.configure(image=photo, text="")

    def shutdown(self):
        self.closing = True
        self.running = False
        self.stop_event.set()

        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

        for handle in getattr(self, "hook_handles", []):
            try:
                keyboard.unhook(handle)
            except Exception:
                pass


# ============================================================
# MACROS VIEW
# ============================================================

MOUSE_LABELS = {
    "left": "Left mouse button",
    "right": "Right mouse button",
    "middle": "Middle mouse button",
    "x": "Side mouse button 1",
    "x2": "Side mouse button 2",
}


def friendly_key_name(key_name):
    aliases = {
        "space": "Spacebar", "enter": "Enter", "esc": "Escape",
        "tab": "Tab", "backspace": "Backspace", "delete": "Delete",
        "left": "Left arrow", "right": "Right arrow",
        "up": "Up arrow", "down": "Down arrow",
        "`": "Tilde",
    }
    name = str(key_name).lower()
    return aliases.get(name, name.upper() if len(name) == 1 else name.title())


MACRO_DISPLAY = {
    "zxc": "spin right",
    "cxz": "spin left",
    "stepback": "double stepback",
}


class MacrosView(ctk.CTkFrame):
    def __init__(self, parent, manager):
        super().__init__(parent, fg_color=BG, corner_radius=0)
        self.manager = manager
        self._bind_watchers = {}
        self._stop_listening = threading.Event()
        self._on_change_callback = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        wrapper = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        wrapper.grid(row=0, column=0, sticky="nsew", padx=16, pady=16)
        wrapper.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            wrapper, text="macros",
            font=ctk.CTkFont(family=FONT_FAMILY, size=22, weight="bold"),
            text_color=TEXT, anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 2))

        ctk.CTkLabel(
            wrapper,
            text="choose a keyboard key or mouse button to run each action"
                 " you can change the timing in settings",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14),
            text_color=TEXT_DIM, anchor="w", justify="left", wraplength=560,
        ).grid(row=1, column=0, sticky="w", pady=(0, 18))

        self.rows = {}
        for i, m in enumerate(self.manager.macros):
            self._build_row(wrapper, m, row=2 + i)

        self._refresh_rows_from_manager()

    def _refresh_rows_from_manager(self):
        for m in self.manager.macros:
            self._update_row_label(m)

    def _update_row_label(self, macro):
        row = self.rows.get(macro.name)
        if row is None:
            return
        if macro.binding and macro.binding_is_mouse:
            display = MOUSE_LABELS.get(macro.binding, "mouse button")
            row["label"].configure(text=display, text_color=TEXT)
        elif macro.binding:
            row["label"].configure(
                text=f"Keyboard: {friendly_key_name(macro.binding)}",
                text_color=TEXT,
            )
        else:
            row["label"].configure(text="not assigned", text_color=TEXT_DIM)

    def _notify_change(self):
        cb = self._on_change_callback
        if cb is not None:
            try:
                cb()
            except Exception:
                pass

    def _build_row(self, parent, macro, row):
        card = ctk.CTkFrame(parent, fg_color=SURFACE, corner_radius=16,
                            border_width=2, border_color=BORDER)
        card.grid(row=row, column=0, sticky="ew", pady=(0, 12))
        card.grid_columnconfigure(1, weight=1)

        title_block = ctk.CTkFrame(card, fg_color="transparent")
        title_block.grid(row=0, column=0, padx=(20, 16), pady=16, sticky="w")

        heading_text = MACRO_DISPLAY.get(macro.name, macro.name)
        ctk.CTkLabel(
            title_block, text=heading_text,
            font=ctk.CTkFont(family=FONT_FAMILY, size=18, weight="bold"),
            text_color=TEXT, anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            title_block, text=" → ".join(k.upper() for k in macro.keys),
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            text_color=TEXT_DIM, anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        bind_label = ctk.CTkLabel(
            card, text="unbound",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14),
            text_color=TEXT_DIM,
        )
        bind_label.grid(row=0, column=1, sticky="w", pady=16)

        bind_btn = ctk.CTkButton(
            card, text="Bind",
            command=lambda m=macro: self._begin_bind(m),
            width=90, height=36, corner_radius=12,
            fg_color=ACCENT, hover_color=DANGER,
            text_color=BG, border_width=0,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
        )
        bind_btn.grid(row=0, column=2, padx=(12, 8), pady=16)

        clear_btn = ctk.CTkButton(
            card, text="Clear",
            command=lambda m=macro: self._clear_bind(m),
            width=80, height=36, corner_radius=12,
            fg_color=SURFACE_2, hover_color=BORDER,
            text_color=TEXT, border_width=0,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
        )
        clear_btn.grid(row=0, column=3, padx=(0, 20), pady=16)

        self.rows[macro.name] = {
            "label": bind_label,
            "bind_btn": bind_btn,
        }

    def _begin_bind(self, macro):
        row = self.rows[macro.name]
        row["label"].configure(
            text="press key/mouse…",
            text_color=ACCENT,
        )
        row["bind_btn"].configure(state="disabled",
                                  fg_color=SURFACE_2, text_color=TEXT_DIM)

        token = {"cancel": False}
        self._bind_watchers[macro.name] = token
        threading.Thread(
            target=self._listen_for_bind,
            args=(macro, token),
            daemon=True,
        ).start()

    def _listen_for_bind(self, macro, token):
        result = {"done": False, "key": None, "mouse": None,
                  "hook": None, "mouse_listener": None}
        done_evt = threading.Event()

        def finish(key_name=None, mouse_name=None):
            if result["done"]:
                return
            result["done"] = True
            result["key"] = key_name
            result["mouse"] = mouse_name
            done_evt.set()

        try:
            def on_key(e):
                if result["done"]:
                    return
                finish(key_name=e.name)
            result["hook"] = keyboard.on_press(on_key, suppress=False)
        except Exception:
            pass

        def on_click(x, y, button, pressed):
            if result["done"] or not pressed:
                return
            name = PYNPUT_BTN_NAME.get(button)
            if name is not None:
                finish(mouse_name=name)

        try:
            ml = pmouse.Listener(on_click=on_click)
            ml.daemon = True
            ml.start()
            result["mouse_listener"] = ml
        except Exception:
            pass

        while not done_evt.wait(timeout=0.05):
            if token["cancel"]:
                break

        try:
            if result["hook"] is not None:
                keyboard.unhook(result["hook"])
        except Exception:
            pass
        if result["mouse_listener"] is not None:
            try:
                result["mouse_listener"].stop()
            except Exception:
                pass

        self._bind_watchers.pop(macro.name, None)

        if token["cancel"]:
            self.after(0, self._finish_bind, macro, None, None)
        else:
            self.after(0, self._finish_bind, macro,
                       result["key"], result["mouse"])

    def _finish_bind(self, macro, key_name, mouse_name):
        row = self.rows[macro.name]
        row["bind_btn"].configure(state="normal",
                                  fg_color=ACCENT, text_color=BG)

        if key_name:
            macro.binding = key_name
            macro.binding_is_mouse = False
        elif mouse_name:
            macro.binding = mouse_name
            macro.binding_is_mouse = True
        else:
            row["label"].configure(text="Binding cancelled", text_color=TEXT_DIM)
            self.manager.reload_hooks()
            return

        self._update_row_label(macro)
        self.manager.reload_hooks()
        self._notify_change()

    def _clear_bind(self, macro):
        token = self._bind_watchers.pop(macro.name, None)
        if token:
            token["cancel"] = True
        macro.binding = None
        macro.binding_is_mouse = False
        self._update_row_label(macro)
        self.manager.reload_hooks()
        self._notify_change()

    def shutdown(self):
        self._stop_listening.set()
        for token in self._bind_watchers.values():
            token["cancel"] = True


# ============================================================
# SETTINGS VIEW (tabbed: Detection / Timing / Themes)
# ============================================================

class SettingsView(ctk.CTkFrame):
    DETECTION_FIELDS = [
        ("white_threshold", "white pixel brightness",
         "how bright a pixel must be to count as white", "0–255", (0, 255), int),
        ("green_threshold", "green pixel brightness",
         "minimum green-channel brightness for a green pixel", "0–255", (0, 255), int),
        ("green_dominance", "green color strength",
         "how much stronger green must be than red and blue", "0.1–5.0", (0.1, 5.0), float),
    ]

    TIMING_FIELDS = [
        ("capture_interval", "screen scan interval (s)",
         "how often the detector checks the selected area", "0.001–1.0", (0.001, 1.0), float),
        ("preview_interval_ms", "preview refresh rate (ms)",
         "how often the on-screen preview refreshes", "1–1000", (1, 1000), int),
        ("macro_key_delay", "macro key spacing (s)",
         "pause between each key in a macro", "0–1.0", (0.0, 1.0), float),
    ]

    def __init__(self, parent, initial=None, macro_manager=None,
                 theme_getter=None, theme_setter=None,
                 theme_provider=None):
        super().__init__(parent, fg_color=BG, corner_radius=0)
        self.macro_manager = macro_manager
        self._on_change_callback = None
        self._on_update_callback = None
        self._theme_getter = theme_getter or (lambda: dict(THEME_DEFAULTS))
        self._theme_setter = theme_setter or (lambda t: None)
        self._theme_provider = theme_provider or (lambda: THEME_PRESETS)
        self.vars = {}
        self.color_rows = {}
        self.font_var = tk.StringVar(value=self._theme_getter().get(
            "font_family", THEME_DEFAULTS["font_family"]))

        values = dict(TUNING_DEFAULTS)
        if isinstance(initial, dict):
            for key in values:
                if key in initial:
                    values[key] = initial[key]
        self._initial = values
        # The values actually in effect (what's saved to disk and carried over
        # when the UI is rebuilt). Typing in a box doesn't change this until Apply.
        self._applied = dict(values)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.subtabs = ctk.CTkTabview(
            self, fg_color=BG,
            segmented_button_fg_color=SURFACE,
            segmented_button_selected_color=ACCENT,
            segmented_button_selected_hover_color=DANGER,
            segmented_button_unselected_color=SURFACE,
            segmented_button_unselected_hover_color=SURFACE_2,
            text_color=TEXT, corner_radius=16,
            border_width=2, border_color=BORDER,
        )
        self.subtabs.pack(fill="both", expand=True, padx=8, pady=8)

        self.detection_tab = self.subtabs.add("Detection")
        self.timing_tab = self.subtabs.add("Timing")
        self.themes_tab = self.subtabs.add("Themes")

        self._build_fields_tab(self.detection_tab, self.DETECTION_FIELDS, values)
        self._build_fields_tab(self.timing_tab, self.TIMING_FIELDS, values)
        self._build_themes_tab(self.themes_tab)

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=12, pady=(0, 12))
        footer.grid_columnconfigure(0, weight=1)

        self.status = ctk.CTkLabel(
            footer, text="changes to detection/timing are saved when you press apply",
            font=ctk.CTkFont(family=FONT_FAMILY, size=12),
            text_color=TEXT_DIM, anchor="w",
        )
        self.status.grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            footer, text=f"Updates (v{APP_VERSION})",
            command=self._request_update_check,
            fg_color=SURFACE_2, hover_color=BORDER, text_color=TEXT,
            height=40, corner_radius=12, width=170,
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
        ).grid(row=0, column=1, sticky="e", padx=(12, 0))

        ctk.CTkButton(
            footer, text="Defaults",
            command=self.reset_tuning,
            fg_color=SURFACE_2, hover_color=BORDER, text_color=TEXT,
            height=40, corner_radius=12, width=100,
            font=ctk.CTkFont(family=FONT_FAMILY, size=15, weight="bold"),
        ).grid(row=0, column=2, sticky="e", padx=(8, 0))

        ctk.CTkButton(
            footer, text="Apply settings",
            command=self.apply,
            fg_color=ACCENT, hover_color=DANGER, text_color=BG,
            height=40, corner_radius=12, width=160,
            font=ctk.CTkFont(family=FONT_FAMILY, size=15, weight="bold"),
        ).grid(row=0, column=3, sticky="e", padx=(8, 0))

        try:
            for btn in self.subtabs._segmented_button._buttons_dict.values():
                btn.configure(
                    font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold")
                )
        except Exception:
            pass

    def _build_fields_tab(self, parent, fields, values):
        parent.grid_columnconfigure(0, weight=1)
        scroll = ctk.CTkScrollableFrame(
            parent, fg_color=BG, corner_radius=0,
            scrollbar_button_color=BORDER,
        )
        scroll.pack(fill="both", expand=True, padx=4, pady=4)
        scroll.grid_columnconfigure(0, weight=1)

        for i, (key, title, help_text, hint, limits, _cast) in enumerate(fields):
            card = ctk.CTkFrame(
                scroll, fg_color=SURFACE, corner_radius=14,
                border_width=2, border_color=BORDER,
            )
            card.grid(row=i, column=0, sticky="ew", pady=(0, 8))
            card.grid_columnconfigure(0, weight=1)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 2))
            top.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(
                top, text=title,
                font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
                text_color=TEXT, anchor="w",
            ).grid(row=0, column=0, sticky="w")
            ctk.CTkLabel(
                top, text=hint,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11),
                text_color=TEXT_DIM,
            ).grid(row=0, column=1, sticky="e")

            ctk.CTkLabel(
                card, text=help_text,
                font=ctk.CTkFont(family=FONT_FAMILY, size=12),
                text_color=TEXT_DIM, anchor="w", justify="left",
                wraplength=560,
            ).grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 6))

            var = tk.StringVar(value=str(values[key]))
            var.trace_add("write", self._on_entry_edited)
            self.vars[key] = var

            entry = ctk.CTkEntry(
                card, textvariable=var, height=32, width=140,
                fg_color=BG, border_color=BORDER, text_color=TEXT,
                font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            )
            entry.grid(row=2, column=0, sticky="w", padx=14, pady=(0, 12))
            entry.bind("<Return>", lambda _e: self.apply())

    def _request_update_check(self):
        if self._on_update_callback is not None:
            self._on_update_callback()

    def _on_entry_edited(self, *_args):
        if hasattr(self, "status"):
            self.status.configure(text="unapplied changes — press Apply",
                                  text_color=ACCENT)

    def _build_themes_tab(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        scroll = ctk.CTkScrollableFrame(
            parent, fg_color=BG, corner_radius=0,
            scrollbar_button_color=BORDER,
        )
        scroll.pack(fill="both", expand=True, padx=4, pady=4)
        scroll.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            scroll, text="presets",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=TEXT, anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(4, 8))

        presets = self._theme_provider()
        row = 1
        for key, preset in presets.items():
            btn = ctk.CTkButton(
                scroll, text=preset.get("label", key.title()),
                command=lambda k=key: self._apply_preset(k),
                height=36, corner_radius=12, anchor="w",
                fg_color=SURFACE, hover_color=SURFACE_2,
                text_color=TEXT, border_width=2, border_color=BORDER,
                font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            )
            btn.grid(row=row, column=0, sticky="ew", pady=(0, 6))
            row += 1

        ctk.CTkLabel(
            scroll, text="custom",
            font=ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold"),
            text_color=TEXT, anchor="w",
        ).grid(row=row, column=0, sticky="w", pady=(12, 8))
        row += 1

        current = self._theme_getter()

        # ---- font family picker ----
        font_card = ctk.CTkFrame(
            scroll, fg_color=SURFACE, corner_radius=12,
            border_width=2, border_color=BORDER,
        )
        font_card.grid(row=row, column=0, sticky="ew", pady=(0, 6))
        font_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            font_card, text="font family",
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
            text_color=TEXT, anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=(14, 8), pady=10)

        font_options = ["Cheeky Rabbit", "Segoe UI", "Georgia", "Consolas",
                        "Comic Sans MS", "Tahoma", "Verdana", "Courier New"]
        current_font = current.get("font_family", THEME_DEFAULTS["font_family"])
        if current_font not in font_options:
            font_options.insert(0, current_font)
        self.font_var.set(current_font)

        ctk.CTkOptionMenu(
            font_card, values=font_options, variable=self.font_var,
            command=self._on_font_changed,
            fg_color=SURFACE_2, button_color=ACCENT, button_hover_color=DANGER,
            text_color=TEXT, dropdown_fg_color=SURFACE,
            dropdown_text_color=TEXT, dropdown_hover_color=SURFACE_2,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13),
            width=200, height=30, corner_radius=8,
        ).grid(row=0, column=1, padx=(0, 14), pady=10)
        row += 1

        # ---- color rows ----
        for token in COLOR_TOKENS:
            label = token.replace("_", " ").title()
            row_widget = ColorRow(
                scroll, token, label,
                current.get(token, THEME_DEFAULTS[token]),
                self._on_color_changed,
            )
            row_widget.grid(row=row, column=0, sticky="ew", pady=(0, 6))
            self.color_rows[token] = row_widget
            row += 1

        ctk.CTkButton(
            scroll, text="Reset theme to default",
            command=self._reset_theme,
            height=36, corner_radius=12,
            fg_color=SURFACE_2, hover_color=BORDER,
            text_color=TEXT,
            font=ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold"),
        ).grid(row=row, column=0, sticky="ew", pady=(10, 4))

    def _collect_theme(self):
        theme = {}
        for tok in THEME_TOKENS:
            if tok == "font_family":
                theme[tok] = self.font_var.get()
            elif tok in self.color_rows:
                theme[tok] = self.color_rows[tok].get_color()
            else:
                theme[tok] = THEME_DEFAULTS[tok]
        return theme

    def _apply_preset(self, preset_key):
        preset = self._theme_provider().get(preset_key)
        if not preset:
            return
        new_theme = {tok: preset.get(tok, THEME_DEFAULTS[tok]) for tok in THEME_TOKENS}
        for tok, c in new_theme.items():
            if tok in self.color_rows:
                self.color_rows[tok].set_color(c)
        self.font_var.set(new_theme["font_family"])
        self._theme_setter(new_theme)

    def _on_color_changed(self, _token, _value):
        self._theme_setter(self._collect_theme())

    def _on_font_changed(self, _value):
        self._theme_setter(self._collect_theme())

    def _reset_theme(self):
        for tok in COLOR_TOKENS:
            if tok in self.color_rows:
                self.color_rows[tok].set_color(THEME_DEFAULTS[tok])
        self.font_var.set(THEME_DEFAULTS["font_family"])
        self._theme_setter(dict(THEME_DEFAULTS))

    def get_values(self):
        try:
            values = {}
            for fields in (self.DETECTION_FIELDS, self.TIMING_FIELDS):
                for key, _t, _h, _hint, _lim, cast in fields:
                    values[key] = cast(self.vars[key].get().strip())
        except (TypeError, ValueError):
            raise ValueError("Please enter a valid number in every setting.")

        for fields in (self.DETECTION_FIELDS, self.TIMING_FIELDS):
            for key, title, _h, _hint, limits, _cast in fields:
                if not limits[0] <= values[key] <= limits[1]:
                    raise ValueError(
                        f"{title} must be between {limits[0]} and {limits[1]}."
                    )
        return values

    def apply(self):
        try:
            values = self.get_values()
        except ValueError as exc:
            messagebox.showerror("Check your settings", str(exc))
            return

        apply_tuning_settings(values)
        self._applied = dict(values)
        if self.macro_manager is not None:
            for macro in self.macro_manager.macros:
                macro.delay = values["macro_key_delay"]

        # Show the normalized values back in the boxes (e.g. "0.50" -> "0.5").
        for key, val in values.items():
            if key in self.vars:
                self.vars[key].set(str(val))

        self.status.configure(text="Settings applied and saved.", text_color=TEXT)
        if self._on_change_callback is not None:
            self._on_change_callback()

    def reset_tuning(self):
        for key, val in TUNING_DEFAULTS.items():
            if key in self.vars:
                self.vars[key].set(str(val))
        self.apply()

    def to_dict(self):
        # Always the applied values, never half-typed text from the entry boxes.
        return dict(self._applied)


# ============================================================
# APP
# ============================================================

class App(ctk.CTk):
    def __init__(self):
        print("App.__init__: start")
        super().__init__()

        self._save_job = None

        self.title("autogreen")
        self.geometry("900x760")
        self.minsize(860, 580)
        self.configure(fg_color=BG)
        ctk.set_appearance_mode("light")

        self._saved = load_settings()
        print("App.__init__: settings file:", SETTINGS_PATH)
        print("App.__init__: saved keys:", list(self._saved.keys()))

        # theme: apply BEFORE building views
        saved_theme = self._saved.get("theme")
        if isinstance(saved_theme, dict):
            theme = {tok: saved_theme.get(tok, THEME_DEFAULTS[tok])
                     for tok in THEME_TOKENS}
        else:
            theme = dict(THEME_DEFAULTS)
        self._theme = theme
        _set_active_theme(theme)
        self.configure(fg_color=BG)

        self.macro_manager = MacroManager()
        try:
            self.macro_manager.apply_dict(self._saved)
        except Exception as e:
            print("apply_dict failed:", repr(e))
        try:
            self.macro_manager.reload_hooks()
        except Exception:
            pass

        self.tabs = ctk.CTkTabview(
            self, fg_color=BG,
            segmented_button_fg_color=SURFACE,
            segmented_button_selected_color=ACCENT,
            segmented_button_selected_hover_color=DANGER,
            segmented_button_unselected_color=SURFACE,
            segmented_button_unselected_hover_color=SURFACE_2,
            text_color=TEXT, corner_radius=16,
            border_width=2, border_color=BORDER,
        )
        self.tabs.pack(fill="both", expand=True, padx=16, pady=16)

        self.detector_tab = self.tabs.add("detector")
        self.macros_tab = self.tabs.add("macros")
        self.settings_tab = self.tabs.add("settings")

        tuning = dict(TUNING_DEFAULTS)
        if isinstance(self._saved.get("tuning"), dict):
            tuning.update(self._saved["tuning"])
        try:
            apply_tuning_settings(tuning)
        except (TypeError, ValueError, KeyError):
            tuning = dict(TUNING_DEFAULTS)
            apply_tuning_settings(tuning)

        # Macros are created before the saved tuning is loaded, so push the
        # saved key delay onto them (otherwise it only took effect after
        # pressing Apply in the current session).
        for m in self.macro_manager.macros:
            m.delay = MACRO_KEY_DELAY

        self._build_views(tuning)

        try:
            for btn in self.tabs._segmented_button._buttons_dict.values():
                btn.configure(
                    font=ctk.CTkFont(family=FONT_FAMILY, size=16, weight="bold")
                )
        except Exception:
            pass

        if not os.path.exists(SETTINGS_PATH):
            self.save_now()

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(1500, lambda: self.check_updates(manual=False))
        print("App.__init__: done")

    def _build_views(self, tuning):
        for attr in ("detector_view", "macros_view", "settings_view"):
            old = getattr(self, attr, None)
            if old is not None:
                try:
                    old.shutdown()
                except Exception:
                    pass
                old.destroy()

        self.detector_view = DetectorView(self.detector_tab, settings=self._saved)
        self.detector_view.pack(fill="both", expand=True)

        self.macros_view = MacrosView(self.macros_tab, self.macro_manager)
        self.macros_view.pack(fill="both", expand=True)

        self.settings_view = SettingsView(
            self.settings_tab,
            initial=tuning,
            macro_manager=self.macro_manager,
            theme_getter=lambda: dict(self._theme),
            theme_setter=self._apply_theme,
            theme_provider=lambda: THEME_PRESETS,
        )
        self.settings_view.pack(fill="both", expand=True)

        # Slider drags fire constantly, so detector changes are saved with a
        # short debounce instead of rewriting the file on every tick.
        self.detector_view._on_change_callback = self.save_soon
        self.macros_view._on_change_callback = self.save_now
        self.settings_view._on_change_callback = self.save_now
        self.settings_view._on_update_callback = lambda: self.check_updates(manual=True)
        print("App._build_views: views built")

    def _apply_theme(self, theme):
        print("App._apply_theme:", theme)
        self._theme = {tok: theme.get(tok, THEME_DEFAULTS[tok])
                       for tok in THEME_TOKENS}
        _set_active_theme(self._theme)
        self.configure(fg_color=BG)
        try:
            self.tabs.configure(
                fg_color=BG,
                segmented_button_fg_color=SURFACE,
                segmented_button_selected_color=ACCENT,
                segmented_button_selected_hover_color=DANGER,
                segmented_button_unselected_color=SURFACE,
                segmented_button_unselected_hover_color=SURFACE_2,
                text_color=TEXT,
                border_color=BORDER,
            )
        except Exception as e:
            print("tabs configure failed:", repr(e))

        # Flush any pending (debounced) save first, so the rebuilt views
        # start from the current region/threshold/preview state.
        self.save_now()

        tuning = dict(TUNING_DEFAULTS)
        try:
            tuning.update(self.settings_view.to_dict())
        except Exception:
            tuning = dict(TUNING_DEFAULTS)
        self._build_views(tuning)

        # re-apply the main tab button font with the new family
        try:
            for btn in self.tabs._segmented_button._buttons_dict.values():
                btn.configure(
                    font=ctk.CTkFont(family=FONT_FAMILY, size=16, weight="bold")
                )
        except Exception:
            pass

        try:
            self.settings_view.subtabs.set("Themes")
        except Exception:
            pass

        self.save_now()

    # -------------------- auto-update --------------------

    def check_updates(self, manual=False):
        """Check GitHub in a background thread; the result is picked up by polling
        (worker threads never touch Tk directly)."""
        if getattr(self, "_update_checking", False):
            return
        self._update_checking = True
        self._update_result = None

        def work():
            try:
                self._update_result = ("ok", check_for_update())
            except Exception as exc:
                self._update_result = ("error", str(exc))

        threading.Thread(target=work, daemon=True).start()
        self.after(200, lambda: self._poll_update_check(manual))

    def _poll_update_check(self, manual):
        result = getattr(self, "_update_result", None)
        if result is None:
            self.after(200, lambda: self._poll_update_check(manual))
            return
        self._update_checking = False
        kind, value = result
        if kind == "error":
            if manual:
                messagebox.showerror("Update check failed",
                                     f"Couldn't reach the update server:\n{value}")
            return
        if value is None:
            if manual:
                messagebox.showinfo("Up to date",
                                    f"You're on the latest version (v{APP_VERSION}).")
            return
        if messagebox.askyesno(
                "Update available",
                f"Version {value} is available (you have v{APP_VERSION}).\n\n"
                "Download and install it now? autogreen will restart."):
            self._install_update()

    def _install_update(self):
        try:
            download_and_install_update()
        except Exception as exc:
            messagebox.showerror("Update failed",
                                 f"The update wasn't installed:\n{exc}")
            return
        self.save_now()
        try:
            launch_new_instance()
        except Exception as exc:
            messagebox.showinfo("Update installed",
                                f"Updated. Please restart autogreen manually.\n({exc})")
            return
        self.close()

    def save_soon(self, delay_ms=300):
        if self._save_job is not None:
            try:
                self.after_cancel(self._save_job)
            except Exception:
                pass
        self._save_job = self.after(delay_ms, self._run_save_job)

    def _run_save_job(self):
        self._save_job = None
        self.save_now()

    def save_now(self):
        if self._save_job is not None:
            try:
                self.after_cancel(self._save_job)
            except Exception:
                pass
            self._save_job = None
        try:
            data = {}
            try:
                data["macros"] = self.macro_manager.to_dict().get("macros", {})
            except Exception as e:
                print("macros to_dict failed:", repr(e))
                data["macros"] = self._saved.get("macros", {})
            try:
                data["detector"] = self.detector_view.to_dict().get("detector", {})
            except Exception as e:
                print("detector to_dict failed:", repr(e))
                data["detector"] = self._saved.get("detector", {})
            try:
                data["tuning"] = self.settings_view.to_dict()
            except Exception as e:
                print("tuning to_dict failed:", repr(e))
                data["tuning"] = self._saved.get("tuning", dict(TUNING_DEFAULTS))
            data["theme"] = dict(self._theme)
            save_settings(data)
            self._saved = data
        except Exception as e:
            print("save_now failed:", repr(e))

    def close(self):
        try:
            self.save_now()
        except Exception:
            pass
        for attr in ("detector_view", "macros_view"):
            try:
                getattr(self, attr).shutdown()
            except Exception:
                pass
        try:
            self.macro_manager.shutdown()
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    print("creating app…")
    _enable_precise_timing()
    try:
        app = App()
        print("app created — entering mainloop")

        def _probe():
            try:
                print("---- probe ----")
                print("current tab:", app.tabs.get())
                print("window size:", app.winfo_width(), "x", app.winfo_height())
                print("window viewable:", app.winfo_viewable())
                print("window state:", app.state())
                print("detector_view:", hasattr(app, "detector_view"))
                print("macros_view:  ", hasattr(app, "macros_view"))
                print("settings_view:", hasattr(app, "settings_view"))
                print("---------------")
            except Exception as e:
                print("probe failed:", repr(e))

        app.after(1000, _probe)
        app.mainloop()
        print("mainloop exited")
    finally:
        _disable_precise_timing()
