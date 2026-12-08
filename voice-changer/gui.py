"""The app window: a dark, resizable window with four tabs.

Voices        big buttons for every voice (built-in and your own)
Soundboard    a button per sound in the sounds folder
Make a voice  sliders to build your own voice, saved by name
Settings      hear yourself, headphones, microphone
"""

import queue
import sys
import tkinter as tk
from tkinter import messagebox, ttk

import numpy as np

import custom_voices
import soundboard as soundboard_mod
import recorder
from hotkeys import NAMES, start_hotkeys
from presets import OFF, PRESETS

BG = "#15161b"
PANEL = "#1f2128"
TILE = "#2a2d36"
TILE_HOVER = "#373b47"
TEXT = "#f3f3f6"
MUTED = "#9aa0ad"
VOICE = "#ff4f8b"  # pink: the voice you're using
SOUND = "#8b6cff"  # purple: sounds
GOOD = "#3ddc97"
TRYING = "Your voice (trying it out)"


def font(size, bold=False):
    family = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
    return (family, size, "bold") if bold else (family, size)


def show_error(text):
    """Shows an error even when there's no console (the .exe has none)."""
    print(text, file=sys.stderr)
    if sys.stderr is None or getattr(sys, "frozen", False):
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Voice changer", text)
            root.destroy()
        except Exception:
            pass
    elif sys.platform == "win32":
        input("Press Enter to close...")


class Tile(tk.Frame):
    """A big clickable button with a title and a small hint line."""

    def __init__(self, parent, title, hint, accent, command, scale):
        super().__init__(parent, bg=TILE, cursor="hand2", highlightthickness=0)
        self.accent = accent
        self.command = command
        self.selected = False
        self.hover = False
        pad = int(10 * scale)
        self.title = tk.Label(self, text=title, bg=TILE, fg=TEXT, font=font(11, True), anchor="w")
        self.title.pack(fill="x", padx=pad, pady=(pad, 0))
        self.hint = tk.Label(self, text=hint or " ", bg=TILE, fg=MUTED, font=font(8), anchor="w")
        self.hint.pack(fill="x", padx=pad, pady=(0, pad))
        for widget in (self, self.title, self.hint):
            widget.bind("<Button-1>", self._click)
            widget.bind("<Enter>", lambda _e: self._set_hover(True))
            widget.bind("<Leave>", lambda _e: self._set_hover(False))

    def _click(self, _event=None):
        self.command()

    def _set_hover(self, on):
        self.hover = on
        self._paint()

    def set_selected(self, on):
        self.selected = on
        self._paint()

    def flash(self, ms=250):
        self.set_selected(True)
        self.after(ms, lambda: self.set_selected(False))

    def _paint(self):
        bg = self.accent if self.selected else (TILE_HOVER if self.hover else TILE)
        fg_hint = TEXT if self.selected else MUTED
        for widget in (self, self.title, self.hint):
            widget.configure(bg=bg)
        self.hint.configure(fg=fg_hint)


class TileGrid(tk.Frame):
    """A scrollable area whose tiles wrap into as many columns as fit."""

    def __init__(self, parent, scale, tile_width=180):
        super().__init__(parent, bg=BG)
        self.scale = scale
        self.tile_width = int(tile_width * scale)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=BG)
        self.window = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.bar.pack(side="right", fill="y")
        self.tiles = []
        self.columns = 0
        self.canvas.bind("<Configure>", self._resize)
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

    def _wheel(self, event):
        if self.inner.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def _resize(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        columns = max(1, event.width // self.tile_width)
        if columns != self.columns:
            self.columns = columns
            self._layout()

    def _layout(self):
        columns = max(1, self.columns)
        gap = int(4 * self.scale)
        for c in range(12):
            self.inner.columnconfigure(c, weight=1 if c < columns else 0, uniform="tile" if c < columns else "")
        for i, tile in enumerate(self.tiles):
            tile.grid(row=i // columns, column=i % columns, sticky="nsew", padx=gap, pady=gap)

    def set_tiles(self, tiles):
        for tile in self.tiles:
            tile.destroy()
        self.tiles = tiles
        self._layout()


def trim_dialog(root, scale, audio, samplerate, devices, name, title="Save clip", save_text="Save clip"):
    """Shows the sound wave of a clip; drag across it to keep only that part.
    Returns (name, audio to keep), or None if cancelled."""
    win = tk.Toplevel(root, bg=BG)
    win.title(title)
    win.transient(root)
    win.geometry(f"{int(720 * scale)}x{int(380 * scale)}")
    win.minsize(int(480 * scale), int(320 * scale))
    pad = int(12 * scale)
    total = len(audio) / samplerate
    state = {"start": 0.0, "end": 0.0, "anchor": None}
    result = {"value": None}

    tk.Label(win, text="Pick the part to keep", bg=BG, fg=TEXT, font=font(13, True)).pack(
        anchor="w", padx=pad, pady=(pad, 0))
    help_text = tk.StringVar(value=f"Drag across the wave to choose. If you don't pick anything, all "
                                   f"{total:.1f} seconds are kept.")
    tk.Label(win, textvariable=help_text, bg=BG, fg=MUTED, font=font(9)).pack(anchor="w", padx=pad, pady=(2, 6))
    bottom = tk.Frame(win, bg=BG)
    bottom.pack(side="bottom", fill="x", padx=pad, pady=pad)
    buttons = tk.Frame(win, bg=BG)
    buttons.pack(side="bottom", fill="x", padx=pad, pady=(8, 0))
    wave = tk.Canvas(win, bg=PANEL, highlightthickness=0, cursor="crosshair", height=int(120 * scale))
    wave.pack(fill="both", expand=True, padx=pad)
    value = tk.StringVar(value=name)

    def picked():
        if state["end"] - state["start"] >= 0.1:
            return audio[int(state["start"] * samplerate): int(state["end"] * samplerate)]
        return audio

    def draw():
        wave.delete("all")
        w, h = max(1, wave.winfo_width()), max(1, wave.winfo_height())
        if state["end"] > state["start"]:
            x0, x1 = state["start"] / total * w, state["end"] / total * w
            wave.create_rectangle(x0, 0, x1, h, fill="#4a2a3a", width=0)
            wave.create_line(x0, 0, x0, h, fill=VOICE, width=2)
            wave.create_line(x1, 0, x1, h, fill=VOICE, width=2)
        if len(audio):
            step = max(1, len(audio) // w)
            usable = step * (len(audio) // step)
            peaks = np.abs(audio[:usable]).reshape(-1, step).max(axis=1)
            peaks = peaks / max(float(peaks.max()), 1e-6)
            mid = h / 2
            for x, p in enumerate(peaks[:w]):
                inside = state["start"] <= x / w * total <= state["end"]
                wave.create_line(x, mid - p * mid * 0.9, x, mid + p * mid * 0.9,
                                 fill=VOICE if inside and state["end"] > state["start"] else SOUND)
        for second in range(0, int(total) + 1, 5 if total > 12 else 1):
            x = second / total * w if total else 0
            wave.create_text(x + 3, h - 3, text=f"{second}s", anchor="sw", fill=MUTED, font=font(8))

    def to_seconds(x):
        return min(total, max(0.0, x / max(1, wave.winfo_width()) * total))

    def press(event):
        state["anchor"] = to_seconds(event.x)
        state["start"] = state["end"] = state["anchor"]
        draw()

    def drag(event):
        if state["anchor"] is None:
            return
        state["start"], state["end"] = sorted((state["anchor"], to_seconds(event.x)))
        length = state["end"] - state["start"]
        help_text.set(f"Keeping {state['start']:.1f} s to {state['end']:.1f} s ({length:.1f} seconds). "
                      "Drag again to change it.")
        draw()

    def done(keep):
        devices["stop_preview"]()
        if keep:
            result["value"] = (value.get().strip() or name, picked())
        win.destroy()

    wave.bind("<Button-1>", press)
    wave.bind("<B1-Motion>", drag)
    wave.bind("<Configure>", lambda _e: draw())
    ttk.Button(buttons, text="Hear it", command=lambda: devices["preview"](picked())).pack(side="left")
    ttk.Button(buttons, text="Stop", command=devices["stop_preview"]).pack(side="left", padx=(6, 0))

    def keep_all():
        state["start"] = state["end"] = 0.0
        help_text.set(f"Keeping all {total:.1f} seconds. Drag across the wave to pick a part.")
        draw()

    ttk.Button(buttons, text="Keep all", command=keep_all).pack(side="left", padx=(6, 0))
    tk.Label(bottom, text="Name", bg=BG, fg=TEXT, font=font(10)).pack(side="left", padx=(0, 8))
    entry = ttk.Entry(bottom, textvariable=value, width=28, font=font(11))
    entry.pack(side="left")
    entry.select_range(0, "end")
    entry.focus_set()
    ttk.Button(bottom, text=save_text, style="Accent.TButton", command=lambda: done(True)).pack(side="right")
    ttk.Button(bottom, text="Cancel", command=lambda: done(False)).pack(side="right", padx=(0, 6))
    win.bind("<Return>", lambda _e: done(True))
    win.bind("<Escape>", lambda _e: done(False))
    win.protocol("WM_DELETE_WINDOW", lambda: done(False))
    win.grab_set()
    root.wait_window(win)
    return result["value"]


def open_cutter(root, scale, folder, sb, devices, replay_state, on_saved):
    """A window to pick a recording, select a part and save it as a sound."""
    win = tk.Toplevel(root, bg=BG)
    win.title("Cut a clip")
    win.geometry(f"{int(760 * scale)}x{int(420 * scale)}")
    win.minsize(int(520 * scale), int(340 * scale))
    pad = int(12 * scale)
    state = {"audio": None, "start": 0.0, "end": 0.0, "files": []}
    sr = sb.samplerate

    top = ttk.Frame(win, padding=pad)
    top.pack(fill="both", expand=True)
    top.columnconfigure(1, weight=1)
    top.rowconfigure(1, weight=1)
    ttk.Label(top, text="Recordings", style="Head.TLabel").grid(row=0, column=0, sticky="w")
    files_box = tk.Listbox(
        top, bg=PANEL, fg=TEXT, selectbackground=VOICE, highlightthickness=0, bd=0,
        font=font(10), width=24, activestyle="none", exportselection=False,
    )
    files_box.grid(row=1, column=0, rowspan=3, sticky="ns", padx=(0, pad))
    hint = tk.StringVar(value="Pick a recording on the left.")
    ttk.Label(top, textvariable=hint, style="Muted.TLabel").grid(row=0, column=1, sticky="w")
    wave = tk.Canvas(top, bg=PANEL, highlightthickness=0, height=int(160 * scale), cursor="crosshair")
    wave.grid(row=1, column=1, sticky="nsew")
    picked = tk.StringVar(value="Drag across the wave to pick a part (up to 30 s).")
    ttk.Label(top, textvariable=picked, style="Muted.TLabel").grid(row=2, column=1, sticky="w", pady=(6, 0))
    actions = ttk.Frame(top)
    actions.grid(row=3, column=1, sticky="ew", pady=(8, 0))
    name = tk.StringVar()

    def refresh():
        disk = replay_state.get("disk")
        if disk is not None:
            disk.new_file()  # finish the file being written so it can be opened
        win.after(600 if disk is not None else 0, fill_list)

    def fill_list():
        state["files"] = list(reversed(recorder.list_recordings(folder)))
        files_box.delete(0, "end")
        for path in state["files"]:
            files_box.insert("end", path.stem)
        if not state["files"]:
            hint.set("No recordings yet. Choose Keep on disk and tick Instant replay.")

    def load(_event=None):
        sel = files_box.curselection()
        if not sel:
            return
        path = state["files"][sel[0]]
        try:
            state["audio"] = recorder.load_recording(path, sr)
        except Exception as exc:
            hint.set(f"Couldn't open it (it may still be recording): {exc}")
            return
        state["start"] = state["end"] = 0.0
        minutes = len(state["audio"]) / sr / 60
        hint.set(f"{path.stem}, {minutes:.1f} min")
        draw()

    def draw():
        wave.delete("all")
        audio = state["audio"]
        if audio is None or len(audio) == 0:
            return
        w, h = max(1, wave.winfo_width()), max(1, wave.winfo_height())
        total = len(audio) / sr
        if state["end"] > state["start"]:
            x0, x1 = state["start"] / total * w, state["end"] / total * w
            wave.create_rectangle(x0, 0, x1, h, fill="#4a2a3a", width=0)
        step = max(1, len(audio) // w)
        peaks = np.abs(audio[: step * (len(audio) // step)]).reshape(-1, step).max(axis=1)
        peaks = peaks / max(float(peaks.max()), 1e-6)
        mid = h / 2
        for x, p in enumerate(peaks[:w]):
            wave.create_line(x, mid - p * mid * 0.9, x, mid + p * mid * 0.9, fill=SOUND)

    def to_seconds(x):
        audio = state["audio"]
        total = len(audio) / sr
        return min(total, max(0.0, x / max(1, wave.winfo_width()) * total))

    def press(event):
        if state["audio"] is None:
            return
        state["anchor"] = to_seconds(event.x)
        state["start"] = state["end"] = state["anchor"]
        draw()

    def drag(event):
        if state["audio"] is None or "anchor" not in state:
            return
        here = to_seconds(event.x)
        start, end = sorted((state["anchor"], here))
        if end - start > 30:
            if here > state["anchor"]:
                end = start + 30
            else:
                start = end - 30
        state["start"], state["end"] = start, end
        picked.set(f"Picked {start:.1f} s to {end:.1f} s ({end - start:.1f} s)")
        draw()

    def selection():
        audio = state["audio"]
        if audio is None or state["end"] - state["start"] < 0.2:
            picked.set("Drag across the wave first to pick a part.")
            return None
        return audio[int(state["start"] * sr) : int(state["end"] * sr)]

    def play():
        part = selection()
        if part is not None:
            devices["preview"](part)

    def save():
        part = selection()
        if part is None:
            return
        path = recorder.save_selection(part, sr, sb.clips_folder, name.get() or recorder.default_clip_name())
        on_saved(path)
        picked.set(f"Saved \"{path.stem}\" to Soundboard > Clips.")

    wave.bind("<Button-1>", press)
    wave.bind("<B1-Motion>", drag)
    wave.bind("<Configure>", lambda _e: draw())
    files_box.bind("<<ListboxSelect>>", load)
    ttk.Button(actions, text="Play", command=play).pack(side="left")
    ttk.Button(actions, text="Stop", command=devices["stop_preview"]).pack(side="left", padx=(6, 0))
    save_row = ttk.Frame(top)
    save_row.grid(row=4, column=1, sticky="ew", pady=(8, 0))
    ttk.Label(save_row, text="Name").pack(side="left", padx=(0, 6))
    ttk.Entry(save_row, textvariable=name, width=22, font=font(10)).pack(side="left")
    ttk.Button(save_row, text="Save as clip", style="Accent.TButton", command=save).pack(side="left", padx=(6, 0))
    bottom = ttk.Frame(top)
    bottom.grid(row=4, column=0, sticky="w", pady=(8, 0))
    ttk.Button(bottom, text="Refresh", command=refresh).pack(side="left")
    ttk.Button(bottom, text="Open folder", command=lambda: devices["open_folder"](folder)).pack(side="left", padx=(6, 0))
    win.protocol("WM_DELETE_WINDOW", lambda: (devices["stop_preview"](), win.destroy()))
    refresh()


def style_ttk(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        ".", background=BG, foreground=TEXT, fieldbackground=PANEL, font=font(10),
        bordercolor=BG, lightcolor=BG, darkcolor=BG, focuscolor=BG, troughcolor=PANEL,
    )
    style.configure("TFrame", background=BG)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", foreground=MUTED, font=font(9))
    style.configure("Head.TLabel", font=font(12, True))
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 6, 0, 0))
    style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(16, 8), font=font(10, True), borderwidth=0,
                    bordercolor=BG, lightcolor=PANEL)
    style.map(
        "TNotebook.Tab", background=[("selected", VOICE), ("active", TILE)],
        foreground=[("selected", TEXT)], lightcolor=[("selected", VOICE)],
        expand=[("selected", (0, 0, 0, 0))],
    )
    style.configure("TButton", background=TILE, foreground=TEXT, borderwidth=0, padding=(12, 7), font=font(10, True))
    style.map("TButton", background=[("active", TILE_HOVER), ("pressed", VOICE)])
    style.configure("Accent.TButton", background=VOICE)
    style.map("Accent.TButton", background=[("active", "#ff6d9f"), ("pressed", "#e03d76")])
    style.configure("Stop.TButton", background="#e5484d")
    style.map("Stop.TButton", background=[("active", "#f06469")])
    style.configure(
        "TCheckbutton", background=BG, foreground=TEXT, indicatorbackground=PANEL,
        indicatorforeground=TEXT, upperbordercolor=TILE, lowerbordercolor=TILE,
    )
    style.map("TCheckbutton", background=[("active", BG)], indicatorbackground=[("selected", VOICE)])
    style.configure("Horizontal.TScale", background=VOICE, troughcolor=TILE, borderwidth=0, lightcolor=VOICE, darkcolor=VOICE,
                    bordercolor=TILE, gripcount=0)
    style.configure("Sound.Horizontal.TScale", background=SOUND, lightcolor=SOUND, darkcolor=SOUND)
    style.configure(
        "TCombobox", fieldbackground=PANEL, background=TILE, foreground=TEXT, arrowcolor=TEXT,
        bordercolor=TILE, selectbackground=PANEL, selectforeground=TEXT, padding=4,
    )
    style.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)])
    style.configure("TEntry", fieldbackground=PANEL, foreground=TEXT, insertcolor=TEXT, padding=6, bordercolor=TILE)
    style.map("TEntry", bordercolor=[("focus", VOICE)], lightcolor=[("focus", PANEL)])
    style.configure(
        "Vertical.TScrollbar", background=TILE, troughcolor=BG, borderwidth=0, arrowcolor=MUTED,
        bordercolor=BG, lightcolor=TILE, darkcolor=TILE, gripcount=0,
    )
    style.map("Vertical.TScrollbar", background=[("active", TILE_HOVER)])
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", VOICE)


def run_gui(vc, device_text, sb, devices):
    """devices: helpers from engine, so this file needs no sound hardware."""
    if sys.platform == "win32":
        try:  # sharp text on high-resolution screens
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    events = queue.Queue()  # hotkeys arrive on another thread
    root = tk.Tk()
    root.report_callback_exception = lambda *exc: show_error(f"Something went wrong:\n\n{exc[1]}")
    root.title("Voice changer")
    root.configure(bg=BG)
    scale = root.winfo_fpixels("1i") / 96
    root.geometry(f"{int(840 * scale)}x{int(720 * scale)}")
    root.minsize(int(460 * scale), int(460 * scale))
    style_ttk(root)
    pad = int(14 * scale)

    # ---- header: current voice, mic level, volume --------------------
    header = tk.Frame(root, bg=PANEL)
    header.pack(fill="x")
    header.columnconfigure(0, weight=1)
    tk.Label(header, text="VOICE CHANGER", bg=PANEL, fg=MUTED, font=font(9, True)).grid(
        row=0, column=0, sticky="w", padx=pad, pady=(pad, 0)
    )
    now = tk.StringVar()
    tk.Label(header, textvariable=now, bg=PANEL, fg=VOICE, font=font(18, True)).grid(
        row=1, column=0, sticky="w", padx=pad, pady=(0, pad)
    )
    right = tk.Frame(header, bg=PANEL)
    right.grid(row=0, column=1, rowspan=2, sticky="e", padx=pad)
    tk.Label(right, text="Mic", bg=PANEL, fg=MUTED, font=font(9)).grid(row=0, column=0, sticky="w")
    meter_w, meter_h = int(150 * scale), int(10 * scale)
    meter = tk.Canvas(right, width=meter_w, height=meter_h, bg=TILE, highlightthickness=0)
    meter.grid(row=0, column=1, sticky="w", padx=(8, 0), pady=4)
    meter_bar = meter.create_rectangle(0, 0, 0, meter_h, fill=GOOD, width=0)
    tk.Label(right, text="Volume", bg=PANEL, fg=MUTED, font=font(9)).grid(row=1, column=0, sticky="w")
    volume = tk.DoubleVar(value=vc.volume * 100)
    ttk.Scale(
        right, from_=0, to=200, variable=volume, length=meter_w,
        command=lambda v: setattr(vc, "volume", float(v) / 100),
    ).grid(row=1, column=1, sticky="w", padx=(8, 0), pady=4)

    tabs = ttk.Notebook(root)
    tabs.pack(fill="both", expand=True, padx=pad, pady=(0, pad))

    # ---- Voices tab ----------------------------------------------------
    voices_tab = ttk.Frame(tabs, padding=(0, pad, 0, 0))
    tabs.add(voices_tab, text="Voices")
    ttk.Label(voices_tab, text="Click a voice, or press Ctrl+Alt+number in any app.", style="Muted.TLabel").pack(
        anchor="w", pady=(0, 6)
    )
    voice_grid = TileGrid(voices_tab, scale)
    voice_grid.pack(fill="both", expand=True)
    voice_tiles = {}
    saved = custom_voices.load()
    for name, settings in saved.items():
        PRESETS.setdefault(name, custom_voices.build(settings))

    def pick(name):
        if name != OFF and name not in PRESETS:
            name = OFF
        vc.set_preset(name)
        now.set("Normal voice" if name == OFF else name)
        for tile_name, tile in voice_tiles.items():
            tile.set_selected(tile_name == name)

    def build_voice_tiles():
        voice_tiles.clear()
        tiles = []
        for i, name in enumerate(NAMES):
            hint = f"Ctrl+Alt+{i}" if i < 10 else ""
            label = "Normal voice" if name == OFF else name
            voice_tiles[name] = Tile(voice_grid.inner, label, hint, VOICE, lambda n=name: pick(n), scale)
            tiles.append(voice_tiles[name])
        for name in saved:
            voice_tiles[name] = Tile(voice_grid.inner, name, "Your voice", VOICE, lambda n=name: pick(n), scale)
            tiles.append(voice_tiles[name])
        voice_grid.set_tiles(tiles)
        for tile_name, tile in voice_tiles.items():
            tile.set_selected(tile_name == vc.preset_name)

    # ---- Soundboard tab ------------------------------------------------
    board_tab = ttk.Frame(tabs, padding=(0, pad, 0, 0))
    tabs.add(board_tab, text="Soundboard")
    tools = ttk.Frame(board_tab)
    tools.pack(fill="x", pady=(0, 8))
    ttk.Button(tools, text="Stop all  (Ctrl+Shift+0)", style="Stop.TButton", command=sb.stop).pack(side="left")
    sound_volume = tk.DoubleVar(value=sb.volume * 100)
    ttk.Scale(
        tools, from_=0, to=150, variable=sound_volume, length=int(140 * scale), style="Sound.Horizontal.TScale",
        command=lambda v: setattr(sb, "volume", float(v) / 100),
    ).pack(side="right")
    ttk.Label(tools, text="Sound volume", style="Muted.TLabel").pack(side="right", padx=(0, 6))

    # Category switch: "My sounds" and "Clips"
    switch = tk.Frame(board_tab, bg=BG)
    switch.pack(fill="x", pady=(0, 6))
    category = tk.StringVar(value="sounds")
    pills = {}

    def pill(key):
        label = tk.Label(switch, bg=TILE, fg=TEXT, font=font(10, True), padx=int(14 * scale), pady=int(6 * scale),
                         cursor="hand2")
        label.pack(side="left", padx=(0, 6))
        label.bind("<Button-1>", lambda _e: show_category(key))
        pills[key] = label

    pill("sounds")
    pill("clips")
    folder_link = ttk.Button(switch, text="Open folder", command=lambda: devices["open_folder"](
        sb.folder if category.get() == "sounds" else sb.clips_folder))
    folder_link.pack(side="right")
    ttk.Button(switch, text="Reload", command=lambda: reload_sounds()).pack(side="right", padx=(0, 6))
    trimming = tk.BooleanVar(value=False)
    trim_toggle = ttk.Button(switch, text="Trim sounds", command=lambda: toggle_trimming())
    trim_toggle.pack(side="right", padx=(0, 6))

    def toggle_trimming():
        trimming.set(not trimming.get())
        trim_toggle.configure(text="Done trimming" if trimming.get() else "Trim sounds",
                              style="Accent.TButton" if trimming.get() else "TButton")
        build_sound_tiles()

    def trim_file(path, name, backup):
        try:
            audio = soundboard_mod.load_clip(path, sb.samplerate, max_seconds=600)
        except Exception as exc:
            sound_status.set(f"Couldn't open {path.name}: {exc}")
            return None
        answer = trim_dialog(root, scale, audio, sb.samplerate, devices, name, title="Trim sound", save_text="Save")
        if answer is None:
            return None
        new_name, part = answer
        try:
            new_path = recorder.replace_with_trimmed(path, part, sb.samplerate, new_name, backup)
        except OSError as exc:
            sound_status.set(f"Couldn't save it: {exc}")
            return None
        reload_sounds()
        return new_path
    sound_status = tk.StringVar()
    ttk.Label(board_tab, textvariable=sound_status, style="Muted.TLabel", wraplength=int(640 * scale)).pack(
        anchor="w", pady=(0, 6)
    )
    sound_grid = TileGrid(board_tab, scale)
    sound_grid.pack(fill="both", expand=True)

    def play_sound(index):
        """Hotkeys and My sounds tiles: index into your sounds; -1 stops."""
        if index < 0:
            sb.stop()
            return
        sb.play(index)
        if category.get() == "sounds" and index < len(sound_grid.tiles):
            sound_grid.tiles[index].flash()

    def play_recorded(index):
        if index < len(sb.recorded):
            sb.play_audio(sb.recorded[index][1])
            if category.get() == "clips" and index < len(sound_grid.tiles):
                sound_grid.tiles[index].flash()

    def show_category(key):
        category.set(key)
        build_sound_tiles()

    def build_sound_tiles():
        key = category.get()
        pills["sounds"].configure(text=f"My sounds  {len(sb.clips)}")
        pills["clips"].configure(text=f"Clips  {len(sb.recorded)}")
        for name, label in pills.items():
            label.configure(bg=SOUND if name == key else TILE)
        tiles = []
        if key == "sounds":
            for i, (name, clip) in enumerate(sb.clips):
                seconds = len(clip) / sb.samplerate
                if trimming.get():
                    hint = f"Click to trim   {seconds:.1f} s"
                    action = (lambda k=i: trim_file(sb.sound_paths[k], sb.clips[k][0],
                                                     sb.folder / soundboard_mod.ORIGINALS))
                else:
                    hint = (f"Ctrl+Shift+{i + 1}   " if i < 9 else "") + f"{seconds:.1f} s"
                    action = (lambda k=i: play_sound(k))
                tiles.append(Tile(sound_grid.inner, name, hint, VOICE if trimming.get() else SOUND, action, scale))
            if not sb.clips:
                note = "No sounds yet. Click Open folder, drop in .mp3 or .wav files, then click Reload."
            elif trimming.get():
                note = ("Click a sound to trim it. The untrimmed file is kept in sounds\\Originals. "
                        "Click Done trimming to play sounds again.")
            else:
                note = "Click to play into the call. Ctrl+Shift+1 to 9 play the first nine, in name order."
        else:
            for i, (name, clip, _path) in enumerate(sb.recorded):
                if trimming.get():
                    hint = f"Click to trim   {len(clip) / sb.samplerate:.1f} s"
                    action = (lambda k=i: trim_file(sb.recorded[k][2], sb.recorded[k][0], None))
                else:
                    hint = f"{len(clip) / sb.samplerate:.1f} s"
                    action = (lambda k=i: play_recorded(k))
                tiles.append(Tile(sound_grid.inner, name, hint, VOICE if trimming.get() else SOUND, action, scale))
            if not sb.recorded:
                note = "No clips yet. Record them on the Clips tab."
            else:
                note = "Your recorded clips, newest first. Rename or delete them on the Clips tab."
        if sb.errors:
            note += f"  {len(sb.errors)} file(s) couldn't be read: " + "; ".join(sb.errors)[:200]
        sound_status.set(note)
        sound_grid.set_tiles(tiles)

    def reload_sounds():
        sb.reload()
        build_sound_tiles()
        fill_clip_list()

    # ---- Clips tab -----------------------------------------------------
    # Replay is off until she starts it; memory only unless Keep on disk.
    clips_tab = ttk.Frame(tabs, padding=(0, pad, 0, 0))
    tabs.add(clips_tab, text="Clips")
    clips_tab.columnconfigure(0, weight=1)
    clips_tab.rowconfigure(2, weight=1)
    card_pad = int(12 * scale)

    def card(row, number, title, expand=False):
        frame = tk.Frame(clips_tab, bg=PANEL)
        frame.grid(row=row, column=0, sticky="nsew" if expand else "ew", pady=(0, 8))
        head = tk.Frame(frame, bg=PANEL)
        head.pack(fill="x", padx=card_pad, pady=(card_pad, 6))
        tk.Label(head, text=number, bg=SOUND, fg=TEXT, font=font(10, True), width=2).pack(side="left")
        tk.Label(head, text=title, bg=PANEL, fg=TEXT, font=font(12, True)).pack(side="left", padx=(8, 0))
        body = tk.Frame(frame, bg=PANEL)
        body.pack(fill="both", expand=True, padx=card_pad, pady=(0, card_pad))
        return body

    def panel_label(parent, text=None, var=None, muted=True, **grid):
        label = tk.Label(parent, text=text, textvariable=var, bg=PANEL, fg=MUTED if muted else TEXT,
                         font=font(9 if muted else 10), anchor="w", justify="left")
        label.grid(**grid)
        return label

    DISCORD_ONLY = "Discord only (recommended)"
    replay_state = {"listener": None, "disk": None}
    rec_folder = recorder.recordings_folder()
    keep_choices = {
        "No, memory only": 0,
        "Last 10 minutes": 10,
        "Last hour": 60,
        "Last 3 hours": 180,
        "Until I clear it": 10**9,
    }
    keep = tk.StringVar(value="No, memory only")
    listen_choices = [DISCORD_ONLY] + [f"Everything on {name}" for name in devices["list_loopbacks"]()]
    listen = tk.StringVar(value=DISCORD_ONLY)
    clip_seconds = tk.DoubleVar(value=10)
    listen_status = tk.StringVar(value="Not listening. Nothing is being kept.")

    # 1. Listen
    step1 = card(0, "1", "Listen")
    step1.columnconfigure(2, weight=1)
    listen_button = ttk.Button(step1, text="Start listening", style="Accent.TButton", width=16,
                               command=lambda: toggle_replay())
    listen_button.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, card_pad))
    panel_label(step1, "Listen to", row=0, column=1, sticky="w", padx=(0, 8))
    listen_box = ttk.Combobox(step1, values=listen_choices, textvariable=listen, state="readonly", width=34)
    listen_box.grid(row=0, column=2, sticky="w", pady=2)
    panel_label(step1, "Save to disk", row=1, column=1, sticky="w", padx=(0, 8))
    keep_box = ttk.Combobox(step1, values=list(keep_choices), textvariable=keep, state="readonly", width=34)
    keep_box.grid(row=1, column=2, sticky="w", pady=2)
    ttk.Button(step1, text="Clear memory", command=lambda: forget()).grid(row=0, column=3, sticky="e")
    status_dot = panel_label(step1, var=listen_status, muted=False, row=2, column=0, columnspan=4, sticky="w",
                             pady=(8, 0))

    # 2. Clip it
    step2 = card(1, "2", "Clip a funny moment")
    ttk.Button(step2, text="Clip it", style="Accent.TButton", width=16, command=lambda: clip_it(ask=True)).grid(
        row=0, column=0, rowspan=2, sticky="w", padx=(0, card_pad)
    )
    length_text = tk.StringVar(value="Saves the last 10 seconds")
    panel_label(step2, var=length_text, muted=False, row=0, column=1, sticky="w")
    ttk.Scale(
        step2, from_=3, to=30, variable=clip_seconds, length=int(200 * scale), style="Sound.Horizontal.TScale",
        command=lambda v: length_text.set(f"Saves the last {round(float(v))} seconds"),
    ).grid(row=0, column=2, sticky="w", padx=(10, 0))
    panel_label(step2, "You then pick the exact part to keep. In a game, press Ctrl+Shift+C and trim it later.",
                row=1, column=1, columnspan=2, sticky="w")

    # 3. Your clips
    step3 = card(2, "3", "Your clips", expand=True)
    step3.columnconfigure(0, weight=1)
    step3.rowconfigure(0, weight=1)
    clip_list = tk.Listbox(step3, bg=BG, fg=TEXT, selectbackground=SOUND, highlightthickness=0, bd=0,
                           font=font(10), activestyle="none", exportselection=False, height=5)
    clip_list.grid(row=0, column=0, columnspan=2, sticky="nsew")
    clip_buttons = tk.Frame(step3, bg=PANEL)
    clip_buttons.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
    rename_row = tk.Frame(step3, bg=PANEL)
    rename_row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
    clip_name = tk.StringVar()
    panel_label(rename_row, "Name", muted=False, row=0, column=0, sticky="w", padx=(0, 8))
    name_entry = ttk.Entry(rename_row, textvariable=clip_name, width=28, font=font(10))
    name_entry.grid(row=0, column=1, sticky="w")
    ttk.Button(rename_row, text="Rename", command=lambda: rename_selected()).grid(row=0, column=2, padx=(6, 0))
    clip_note = tk.StringVar()
    panel_label(step3, var=clip_note, row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
    name_entry.bind("<Return>", lambda _e: rename_selected())

    def selected_clip():
        sel = clip_list.curselection()
        if not sel or sel[0] >= len(sb.recorded):
            clip_note.set("Pick a clip in the list first.")
            return None
        return sel[0]

    def fill_clip_list(select_path=None):
        clip_list.delete(0, "end")
        for name, clip, _path in sb.recorded:
            clip_list.insert("end", f"  {name}   ({len(clip) / sb.samplerate:.1f} s)")
        target = 0 if select_path is None else next(
            (i for i, (_n, _c, p) in enumerate(sb.recorded) if p == select_path), 0)
        if sb.recorded:
            clip_list.selection_set(target)
            clip_list.see(target)
            on_select()
        else:
            clip_name.set("")

    def on_select(_event=None):
        sel = clip_list.curselection()
        if sel and sel[0] < len(sb.recorded):
            clip_name.set(sb.recorded[sel[0]][0])

    def rename_selected():
        index = selected_clip()
        if index is None:
            return
        old = sb.recorded[index][2]
        try:
            new = recorder.rename_clip(old, clip_name.get())
        except OSError as exc:
            clip_note.set(f"Couldn't rename it: {exc}")
            return
        reload_sounds()
        fill_clip_list(new)
        clip_note.set(f"Renamed to \"{new.stem}\".")

    def delete_selected():
        index = selected_clip()
        if index is None:
            return
        name, _clip, path = sb.recorded[index]
        if not messagebox.askyesno("Delete clip", f"Delete \"{name}\"? This can't be undone.", parent=root):
            return
        try:
            path.unlink()
        except OSError as exc:
            clip_note.set(f"Couldn't delete it: {exc}")
            return
        reload_sounds()
        clip_note.set(f"Deleted \"{name}\".")

    def trim_selected():
        index = selected_clip()
        if index is None:
            return
        name, audio, path = sb.recorded[index]
        new_path = trim_file(path, name, None)
        if new_path is not None:
            fill_clip_list(new_path)
            clip_note.set(f"Trimmed \"{new_path.stem}\".")

    def hear_selected():
        index = selected_clip()
        if index is not None:
            devices["preview"](sb.recorded[index][1])

    def send_selected():
        index = selected_clip()
        if index is not None:
            play_recorded(index)

    for text, command in (
        ("Hear it", hear_selected),
        ("Trim", trim_selected),
        ("Play in call", send_selected),
        ("Delete", delete_selected),
        ("Cut from recordings...", lambda: open_cutter(
            root, scale, rec_folder, sb, devices, replay_state, lambda path: (reload_sounds(), fill_clip_list(path))
        )),
    ):
        side = "right" if text == "Cut from recordings..." else "left"
        ttk.Button(clip_buttons, text=text, command=command).pack(side=side, padx=(0, 6) if side == "left" else (6, 0))
    clip_list.bind("<<ListboxSelect>>", on_select)
    clip_list.bind("<Double-Button-1>", lambda _e: hear_selected())

    def start_replay():
        stop_replay()
        replay = recorder.ReplayBuffer(sb.samplerate)
        listener = None
        what = listen.get()
        note = ""
        if what == DISCORD_ONLY:
            pid = devices["discord_pid"]()
            if pid is None:
                note = " Discord isn't running, so it's hearing your whole headset instead."
            else:
                listener = devices["app_listener"](replay, pid)
                listener.start()
                listener.started.wait(4)
                if listener.error:
                    note = f" Couldn't hear Discord on its own ({listener.error}), so it's hearing your whole headset."
                    listener.stop()
                    listener = None
                else:
                    replay.voice_always = True
                    what = "Discord"
            if listener is None:
                device = devices["default_loopback"]()
                listener = recorder.LoopbackListener(replay, device)
                listener.start()
                what = device
        else:
            device = what.removeprefix("Everything on ")
            listener = recorder.LoopbackListener(replay, device)
            listener.start()
            what = f"everything on {device}"
        replay_state["listener"] = listener
        start_disk(replay)
        vc.replay = replay
        where = "memory only" if replay.sink is None else f"also saving to disk, {keep.get().lower()}"
        listen_status.set(f"●  Listening to {what} and your voice ({where}).{note}")
        status_dot.configure(fg=VOICE)
        listen_button.configure(text="Stop listening", style="Stop.TButton")

    def start_disk(replay):
        minutes = keep_choices[keep.get()]
        if minutes:
            disk = recorder.DiskRecorder(sb.samplerate, rec_folder, minutes)
            disk.start()
            replay_state["disk"] = disk
            replay.sink = disk

    def stop_disk():
        if vc.replay is not None:
            vc.replay.sink = None
        if replay_state["disk"]:
            replay_state["disk"].stop()
            replay_state["disk"] = None

    def stop_replay():
        stop_disk()
        vc.replay = None
        if replay_state["listener"]:
            replay_state["listener"].stop()
            replay_state["listener"] = None

    def toggle_replay():
        if vc.replay is None:
            start_replay()
        else:
            stop_replay()
            listen_status.set("Not listening. Nothing is being kept.")
            status_dot.configure(fg=TEXT)
            listen_button.configure(text="Start listening", style="Accent.TButton")

    listen_box.bind("<<ComboboxSelected>>", lambda _e: vc.replay is not None and start_replay())
    keep_box.bind("<<ComboboxSelected>>", lambda _e: vc.replay is not None and start_replay())

    def clip_it(ask):
        replay = vc.replay
        if replay is None:
            clip_note.set("Click Start listening first. Then clip it right after something funny happens.")
            tabs.select(clips_tab)
            return
        audio = replay.last(clip_seconds.get())  # grab it before the dialog, so the moment isn't lost
        name = recorder.default_clip_name()
        if ask:
            audio = recorder.trim_silence(audio, replay.samplerate)
            if len(audio) < replay.samplerate // 4:
                clip_note.set("That was silent, so nothing was saved.")
                return
            answer = trim_dialog(root, scale, audio, replay.samplerate, devices, name)
            if answer is None:
                clip_note.set("Not saved.")
                return
            name, audio = answer
        path = recorder.save_clip(audio, replay.samplerate, sb.clips_folder, name)
        if path is None:
            clip_note.set("That was silent, so nothing was saved.")
            return
        reload_sounds()
        fill_clip_list(path)
        if ask:
            clip_note.set(f"Saved \"{path.stem}\". It's in Soundboard > Clips.")
        else:
            clip_note.set(f"Saved \"{path.stem}\". Click Trim to keep only the part you want and name it.")

    def forget():
        files = recorder.list_recordings(rec_folder)
        if files and not messagebox.askyesno(
            "Clear memory", f"Also delete the {len(files)} recording file(s) saved to disk?", parent=root
        ):
            files = []
        if vc.replay is not None:
            vc.replay.clear()
        if files:
            disk_on = replay_state["disk"] is not None
            stop_disk()
            deleted = recorder.delete_recordings(rec_folder)
            if disk_on and vc.replay is not None:
                start_disk(vc.replay)
            clip_note.set(f"Memory cleared and {deleted} recording file(s) deleted. Your saved clips are kept.")
        else:
            clip_note.set("Memory cleared. Your saved clips are kept.")

    # ---- Make a voice tab ----------------------------------------------
    make_tab = ttk.Frame(tabs, padding=(0, pad, 0, 0))
    tabs.add(make_tab, text="Make a voice")
    make_tab.columnconfigure(1, weight=1)
    ttk.Label(
        make_tab, style="Muted.TLabel",
        text="Move the sliders and you hear the result right away (turn on Hear myself in Settings).",
    ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
    values = {}
    readouts = {}
    pending = {"job": None}

    def try_it():
        pending["job"] = None
        PRESETS[TRYING] = custom_voices.build(current_settings())
        pick(TRYING)

    def changed(*_args):
        for key, var in values.items():
            if key in readouts:
                v = round(var.get())
                readouts[key].set(f"{v:+d}" if v and custom_voices.SLIDERS[key][1] < 0 else str(v))
        if pending["job"]:
            root.after_cancel(pending["job"])
        pending["job"] = root.after(200, try_it)

    def current_settings():
        return {key: (bool(var.get()) if key in custom_voices.SWITCHES else round(var.get())) for key, var in values.items()}

    row = 1
    for key, (label, low, high, help_text) in custom_voices.SLIDERS.items():
        ttk.Label(make_tab, text=label, font=font(10, True)).grid(row=row, column=0, sticky="w", padx=(0, 12))
        values[key] = tk.DoubleVar(value=0)
        ttk.Scale(make_tab, from_=low, to=high, variable=values[key], command=changed).grid(
            row=row, column=1, sticky="ew", pady=3
        )
        readouts[key] = tk.StringVar(value="0")
        ttk.Label(make_tab, textvariable=readouts[key], width=4, anchor="e").grid(row=row, column=2, sticky="e")
        ttk.Label(make_tab, text=help_text, style="Muted.TLabel").grid(row=row, column=3, sticky="w", padx=(10, 0))
        row += 1
    for key, label in custom_voices.SWITCHES.items():
        values[key] = tk.BooleanVar(value=False)
        ttk.Checkbutton(make_tab, text=label, variable=values[key], command=changed).grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(6, 0)
        )
        row += 1

    save_row = ttk.Frame(make_tab)
    save_row.grid(row=row, column=0, columnspan=4, sticky="ew", pady=(14, 0))
    ttk.Label(save_row, text="Name").pack(side="left")
    voice_name = tk.StringVar()
    ttk.Entry(save_row, textvariable=voice_name, width=22, font=font(10)).pack(side="left", padx=(8, 8))
    ttk.Button(save_row, text="Save voice", style="Accent.TButton", command=lambda: save_voice()).pack(side="left")
    ttk.Button(save_row, text="Start over", command=lambda: load_settings(custom_voices.DEFAULT)).pack(
        side="left", padx=(6, 0)
    )
    row += 1

    edit_row = ttk.Frame(make_tab)
    edit_row.grid(row=row, column=0, columnspan=4, sticky="ew", pady=(10, 0))
    ttk.Label(edit_row, text="Your voices").pack(side="left")
    chosen = tk.StringVar()
    chosen_box = ttk.Combobox(edit_row, textvariable=chosen, state="readonly", width=22)
    chosen_box.pack(side="left", padx=(8, 8))
    ttk.Button(edit_row, text="Edit", command=lambda: edit_voice()).pack(side="left")
    ttk.Button(edit_row, text="Delete", command=lambda: delete_voice()).pack(side="left", padx=(6, 0))
    row += 1
    make_status = tk.StringVar()
    ttk.Label(make_tab, textvariable=make_status, style="Muted.TLabel").grid(
        row=row, column=0, columnspan=4, sticky="w", pady=(8, 0)
    )

    def refresh_saved():
        chosen_box["values"] = list(saved)
        if chosen.get() not in saved:
            chosen.set(next(iter(saved), ""))
        build_voice_tiles()

    def load_settings(settings):
        for key, var in values.items():
            var.set(settings.get(key, custom_voices.DEFAULT[key]))
        changed()

    def save_voice():
        name = voice_name.get().strip()
        if not name:
            make_status.set("Give your voice a name first.")
            return
        if name == OFF or name == TRYING or name in NAMES:
            make_status.set("That name is taken by a built-in voice. Pick another.")
            return
        saved[name] = current_settings()
        try:
            custom_voices.save(saved)
        except OSError as exc:
            make_status.set(f"Couldn't save: {exc}")
            return
        PRESETS[name] = custom_voices.build(saved[name])
        chosen.set(name)
        refresh_saved()
        pick(name)
        make_status.set(f"Saved \"{name}\". It's on the Voices tab now.")

    def edit_voice():
        name = chosen.get()
        if name in saved:
            voice_name.set(name)
            load_settings(saved[name])
            make_status.set(f"Editing \"{name}\". Click Save voice to keep your changes.")

    def delete_voice():
        name = chosen.get()
        if name not in saved or not messagebox.askyesno("Delete voice", f"Delete \"{name}\"?", parent=root):
            return
        del saved[name]
        PRESETS.pop(name, None)
        custom_voices.save(saved)
        if vc.preset_name == name:
            pick(OFF)
        refresh_saved()
        make_status.set(f"Deleted \"{name}\".")

    # ---- Settings tab --------------------------------------------------
    settings_tab = ttk.Frame(tabs, padding=(0, pad, 0, 0))
    tabs.add(settings_tab, text="Settings")
    settings_tab.columnconfigure(0, weight=1)
    monitor = tk.BooleanVar(value=vc.monitor)

    def toggle_monitor():
        try:
            vc.set_monitor(monitor.get())
        except Exception as exc:
            monitor.set(False)
            vc.monitor = False
            show_error(f"Couldn't play to your headphones:\n\n{exc}")

    ttk.Label(settings_tab, text="Hear yourself", style="Head.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Checkbutton(
        settings_tab, text="Let me hear myself (use headphones)", variable=monitor, command=toggle_monitor
    ).grid(row=1, column=0, sticky="w", pady=(4, 0))
    speakers = devices["list_outputs"]()
    speaker_names = [name for _, name in speakers]
    speaker = tk.StringVar(value=devices["monitor_name"]())
    ttk.Label(settings_tab, text="Play it on", style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=(8, 0))
    speaker_box = ttk.Combobox(settings_tab, values=speaker_names, textvariable=speaker, state="readonly", width=44)
    speaker_box.grid(row=3, column=0, sticky="w")

    def change_speaker(_event=None):
        index = speakers[speaker_names.index(speaker.get())][0]
        try:
            vc.set_monitor_device(index)
        except Exception as exc:
            monitor.set(False)
            vc.monitor = False
            show_error(f"Couldn't play to that device:\n\n{exc}")

    speaker_box.bind("<<ComboboxSelected>>", change_speaker)

    ttk.Label(settings_tab, text="Microphone", style="Head.TLabel").grid(row=4, column=0, sticky="w", pady=(18, 0))
    mics = devices["list_inputs"]()
    mic_names = [name for _, name in mics]
    mic = tk.StringVar(value=devices["input_name"]())
    mic_box = ttk.Combobox(settings_tab, values=mic_names, textvariable=mic, state="readonly", width=44)
    mic_box.grid(row=5, column=0, sticky="w", pady=(4, 0))

    def change_mic(_event=None):
        index = mics[mic_names.index(mic.get())][0]
        vc.stop()
        monitor.set(False)
        vc.input_device = index
        try:
            vc.start()
        except Exception as exc:
            show_error(f"Couldn't open that microphone:\n\n{exc}")

    mic_box.bind("<<ComboboxSelected>>", change_mic)
    ttk.Label(settings_tab, text="Discord", style="Head.TLabel").grid(row=6, column=0, sticky="w", pady=(18, 0))
    ttk.Label(
        settings_tab, style="Muted.TLabel", justify="left",
        text=f"In Discord, set Input Device to CABLE Output.\n{device_text}",
    ).grid(row=7, column=0, sticky="w", pady=(4, 0))

    # ---- start ---------------------------------------------------------
    refresh_saved()
    show_category("sounds")
    fill_clip_list()
    pick(vc.preset_name)

    def tick():
        while not events.empty():
            kind, value = events.get_nowait()
            if kind == "preset":
                pick(value)
            elif kind == "clip":
                clip_it(ask=False)
            else:
                play_sound(value)
        level = min(1.0, vc.level * 4)
        meter.coords(meter_bar, 0, 0, int(meter_w * level), meter_h)
        meter.itemconfigure(meter_bar, fill="#ffb020" if level > 0.9 else GOOD)
        root.after(50, tick)

    listener = start_hotkeys(
        lambda name: events.put(("preset", name)),
        lambda index: events.put(("sound", index)),
        lambda: events.put(("clip", None)),
    )
    tick()
    try:
        root.mainloop()
    finally:
        stop_replay()
        if listener:
            listener.stop()
