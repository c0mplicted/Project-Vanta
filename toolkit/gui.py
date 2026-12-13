"""Main window (English / Arabic).

Export page: an import area, selectable video queue, and processing settings.
plan.make_plan() decides the processing details from the source video;
technical options live in the Advanced settings dialog.
"""

import json
import math
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import webbrowser
from dataclasses import asdict, replace
from tkinter import filedialog, messagebox, ttk

from . import __version__, dnd, linkcheck, motionblur
from . import theme as T
from .color import color_filter
from .encode import ENCODERS, ENHANCE, GRADE_MAX, GRADE_MIN, NO_WINDOW, UPSCALE, find_tool, parse_time
from .i18n import Translator
from .inspector import inspect
from .pipeline import Options, run
from .plan import analyze, make_plan, quality_name
from .preview import make_preview
from .motion import frame as schedule_frame, cancel, Spring
from .widgets import Button, ProgressLine, Segmented, Switch

try:
    from PIL import Image, ImageTk
except ImportError:  # pragma: no cover
    Image = None
    ImageTk = None

VIDEO_TYPES = "*.mp4 *.MP4 *.mov *.MOV *.m4v *.mkv *.webm *.avi"
TIKTOK_UPLOAD_URL = "https://www.tiktok.com/tiktokstudio/upload?from=webapp&tab=video"


def _ease(t):
    t = max(0.0, min(1.0, t))
    # Critically damped ease-out: settles quickly without a stiff stop or bounce.
    k = 7.5
    end = 1 - (1 + k) * math.exp(-k)
    return (1 - (1 + k * t) * math.exp(-k * t)) / end


def _blend(a, b, amount):
    amount = max(0.0, min(1.0, amount))
    av = tuple(int(a[i:i + 2], 16) for i in (1, 3, 5))
    bv = tuple(int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(av, bv))


# ------------------------------------------------------------------ helpers


def settings_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "TikTokToolkit", "settings.json")


def load_settings():
    try:
        with open(settings_path(), encoding="utf-8") as f:
            data = json.load(f)
        known = Options.__dataclass_fields__
        opts = Options(**{k: v for k, v in data.items() if k in known and k != "extra"})
        if opts.suffix in ("_tiktok", ".tiktok"):
            opts.suffix = ".vanta"
        for k in ("saturation", "contrast", "brightness"):  # older versions allowed up to 2.0
            setattr(opts, k, min(GRADE_MAX, max(GRADE_MIN, float(getattr(opts, k)))))
        return opts
    except Exception:
        return Options()


def save_settings(opts):
    try:
        os.makedirs(os.path.dirname(settings_path()), exist_ok=True)
        data = asdict(opts)
        data.pop("extra", None)
        with open(settings_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def resource_path(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, name)


def downloads_dir():
    d = os.path.join(os.path.expanduser("~"), "Videos", "TikTok Toolkit")
    os.makedirs(d, exist_ok=True)
    return d


def open_path(path):
    if sys.platform == "win32" and path:
        os.startfile(path)  # noqa: S606 - opening the user's own output


def fmt_time(seconds):
    if seconds is None:
        return ""
    m, s = divmod(seconds, 60)
    return f"{int(m)}:{s:04.1f}" if m else f"{s:g}"


def fmt_duration(seconds):
    seconds = int(round(seconds or 0))
    return f"{seconds // 60}:{seconds % 60:02d}"


def thumbnail(path, src):
    """One frame of the video as a PIL image (HDR already tone-mapped)."""
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg or Image is None:
        return None
    tmp = tempfile.mkdtemp(prefix="tt_thumb_")
    try:
        vf = []
        if src["colour"]["kind"] != "sdr":
            vf += [color_filter(src["colour"], tmp), "scale=in_color_matrix=bt709:in_range=tv"]
        vf.append("scale=w=720:h=720:force_original_aspect_ratio=decrease")
        at = min(1.0, (src["duration"] or 0) * 0.3)
        out = os.path.join(tmp, "frame.png")
        subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", path, "-frames:v", "1",
                        "-vf", ",".join(vf), out], cwd=tmp, capture_output=True, timeout=60, creationflags=NO_WINDOW)
        img = Image.open(out)
        img.load()
        return img.convert("RGB")
    except Exception:
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class _DropSink:
    """Adapter so dropped paths arrive in the app's event queue as ('drop', paths)."""

    def __init__(self, events):
        self.events = events

    def put(self, paths):
        self.events.put(("drop", paths))


class Choice:
    """A readonly combobox over (key -> translated label)."""

    def __init__(self, parent, t, keys, prefix, value, width):
        self.labels = {k: t(prefix + k) for k in keys}
        self.var = tk.StringVar(value=self.labels.get(value, next(iter(self.labels.values()))))
        self.widget = ttk.Combobox(parent, textvariable=self.var, values=list(self.labels.values()),
                                   state="readonly", width=width)

    def get(self):
        return {v: k for k, v in self.labels.items()}[self.var.get()]


# ----------------------------------------------------------------------- app


class App:
    def __init__(self, files=()):
        self.root = tk.Tk()
        self.root.geometry("1420x880")
        self.root.minsize(1120, 760)
        try:
            self._icon = tk.PhotoImage(file=resource_path("icon.png"))
            self.root.iconphoto(True, self._icon)
            if sys.platform == "win32":
                self.root.iconbitmap(resource_path("Vanta.ico"))
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Vanta.Video.1")
        except Exception:
            self._icon = None
        T.apply(self.root)
        T.dark_title_bar(self.root)

        self.events = queue.Queue()
        self.cancel_flag = threading.Event()
        self.busy = False
        self.opts = load_settings()
        self.files, self.infos, self.current = [], {}, 0
        self.log_lines = []
        self.page = "export"
        self.last_output_dir = None
        self.last_output_file = None
        self.exports_by_source = {}
        self.last_download_dir = None
        self.check_result = None
        self.log_win = None
        self.container = None
        self._transition_id = None
        self._active_page = None
        self._nav_anim_id = None
        self._nav_y = None
        self._stage_anim_id = None
        self._queue_new_paths = set()
        self._drop_reset_id = None
        self._drop_hover_id = None
        self._drop_hover_level = 0.0
        self._badge_anim_id = None
        self._auto_properties_path = None
        self._brand_images = {}
        self.build()
        self.add_files(files)
        try:
            dnd.enable(self.root, _DropSink(self.events))
        except Exception:
            pass
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self.poll)
        if not find_tool("ffmpeg"):
            self.log(self.t("ffmpeg_missing"))

    # ------------------------------------------------------------- building

    def build(self):
        if self.container is not None:
            for name in ("_page_spring", "_nav_spring"):
                spring = getattr(self, name, None)
                if spring and spring.pending:
                    cancel(self.root, spring.pending)
                if spring:
                    delattr(self, name)
            self.container.destroy()
        t = self.t = Translator(self.opts.language)
        self.rtl = t.rtl
        self.side, self.far = ("right", "left") if self.rtl else ("left", "right")
        self.anchor = "e" if self.rtl else "w"
        self.justify = "right" if self.rtl else "left"
        self.root.title(f"Vanta {__version__}")
        self.container = tk.Frame(self.root, bg=T.BG)
        self.container.pack(fill="both", expand=True)
        rail = tk.Frame(self.container, bg=T.RAIL, width=182)
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        brand = tk.Frame(rail, bg=T.RAIL)
        brand.pack(fill="x", padx=18, pady=(23, 26))
        self.brand_mark = self._brand_image(32)
        tk.Label(brand, image=self.brand_mark, bg=T.RAIL).pack(side="left")
        self.label(brand, "Vanta", 18, bold=True).pack(side="left", padx=8)
        nav_group = tk.Frame(rail, bg=T.RAIL)
        nav_group.pack(fill="x", padx=12)
        self.nav_buttons = {}
        for key, title, glyph in (("export", t("nav_export"), "↗"), ("check", t("nav_check"), "⌕")):
            row = tk.Frame(nav_group, bg=T.RAIL, height=46, cursor="hand2", takefocus=True)
            row.pack(fill="x", pady=(0, 4))
            row.pack_propagate(False)
            icon = self.label(row, glyph, 13, T.MUTED, width=3)
            icon.pack(side="left", padx=(6, 0))
            label = self.label(row, title, 10, T.MUTED, bold=True)
            label.pack(side="left")
            row.bind("<Return>", lambda e, k=key: self.show_page(k))
            row.bind("<space>", lambda e, k=key: self.show_page(k))
            row.bind("<FocusIn>", lambda e, r=row, k=key: self._nav_hover(r, k, True))
            row.bind("<FocusOut>", lambda e, r=row, k=key: self._nav_hover(r, k, False))
            for widget in (row, icon, label):
                widget.bind("<Button-1>", lambda e, k=key: self.show_page(k))
                widget.bind("<Enter>", lambda e, r=row, k=key: self._nav_hover(r, k, True))
                widget.bind("<Leave>", lambda e, r=row, k=key: self._nav_hover(r, k, False))
            self.nav_buttons[key] = (row, icon, label)
        self.nav_indicator = tk.Frame(nav_group, bg=T.ACCENT, width=3, height=22)
        self.nav_indicator.place(x=0, y=12)
        self.sidebar_status = self.label(rail, "Ready", 9, T.MUTED, wraplength=142)
        self.sidebar_status.pack(side="bottom", anchor="w", padx=20, pady=20)

        self.workspace = tk.Frame(self.container, bg=T.BG)
        self.workspace.pack(side="left", fill="both", expand=True)
        hdr = tk.Frame(self.workspace, bg=T.BG)
        hdr.pack(fill="x", padx=30, pady=(22, 12))
        title_group = tk.Frame(hdr, bg=T.BG)
        title_group.pack(side="left", fill="x", expand=True)
        self.page_title = tk.Label(title_group, text="Export Studio", bg=T.BG, fg=T.FG,
                                   font=(T.FONT, 27, "bold"), anchor="w")
        self.page_title.pack(anchor="w")
        self.page_subtitle = tk.Label(title_group, text="Import your clips, choose a profile, and export.",
                                      bg=T.BG, fg=T.MUTED, font=(T.FONT, 10), anchor="w")
        self.page_subtitle.pack(anchor="w", pady=(3, 0))
        tools = tk.Frame(hdr, bg=T.BG)
        tools.pack(side="right")
        Button(tools, t("help"), lambda: messagebox.showinfo(t("help"), t("help_text")), kind="ghost",
               bg=T.BG).pack(side="left", padx=(0, 8))
        Segmented(tools, [("en", "EN"), ("ar", "AR")], t.lang, self.change_language, bg=T.BG,
                  rtl=self.rtl, height=32, min_w=43).pack(side="left")

        body = tk.Frame(self.workspace, bg=T.BG)
        body.pack(fill="both", expand=True, padx=30, pady=(6, 22))
        self.page_host = body
        self.pages = {"export": self.build_export(body), "check": self.build_check(body)}
        self.root.after_idle(self._position_nav_indicator)
        self.show_page(self.page)
        self.refresh()
        self.set_busy(self.busy)

    def _reset_activity_mark(self):
        self.activity_mark.delete("all")
        icon = self._brand_image(28)
        if icon:
            self.activity_mark.create_image(23, 23, image=icon)

    def _brand_image(self, size):
        cached = self._brand_images.get(size)
        if cached:
            return cached
        try:
            if Image is not None and ImageTk is not None:
                image = Image.open(resource_path("icon.png")).convert("RGBA")
                image = image.resize((size, size), Image.Resampling.LANCZOS)
                result = ImageTk.PhotoImage(image)
            else:
                result = tk.PhotoImage(file=resource_path("icon.png"))
        except Exception:
            return None
        self._brand_images[size] = result
        return result

    def _nav_hover(self, row, key, entering):
        if self.page == key:
            return
        color = T.PANEL2 if entering else T.RAIL
        for w in (row, *self.nav_buttons[key][1:]):
            w.configure(bg=color)

    def _position_nav_indicator(self):
        if not self.page in self.nav_buttons:
            return
        row = self.nav_buttons[self.page][0]
        target = row.winfo_y() + 12
        if not hasattr(self, "_nav_spring"):
            self._nav_spring = Spring(self.root, (target,), self._move_nav, frequency=28)
            self._move_nav((target,))
        else:
            self._nav_spring.to((target,))

    def _move_nav(self, value):
        self.nav_indicator.place_configure(y=round(value[0]))

    def pad(self, before=0, after=0):
        return (after, before) if self.rtl else (before, after)

    def label(self, parent, text, size=10, color=None, bold=False, **kw):
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color or T.FG,
                        font=(T.FONT, size, "bold" if bold else "normal"), justify=self.justify, **kw)

    def rounded_surface(self, parent, fill, outline, radius=14, clickable=False):
        """Draw a low-cost rounded surface below a panel's normal Tk children."""
        surface = tk.Canvas(parent, bg=parent.master["bg"], highlightthickness=0, bd=0)
        def redraw(_event=None):
            w, h = max(1, surface.winfo_width()), max(1, surface.winfo_height())
            r = min(radius, w / 2, h / 2)
            pts = [r, 1, w-r, 1, w-1, 1, w-1, r, w-1, h-r, w-1, h-1,
                   w-r, h-1, r, h-1, 1, h-1, 1, h-r, 1, r, 1, 1]
            surface.delete("surface")
            surface.create_polygon(pts, smooth=True, splinesteps=18, fill=fill, outline=surface.round_outline,
                                   width=1, tags="surface")
        surface.round_outline = outline
        surface.place(x=0, y=0, relwidth=1, relheight=1)
        surface.bind("<Configure>", redraw)
        if clickable:
            surface.bind("<Button-1>", lambda _e: self.browse())
            surface.bind("<Enter>", lambda _e: self._drop_hover(True))
            surface.bind("<Leave>", lambda _e: self._drop_hover(False))
        surface.tk.call("lower", surface._w)
        return surface

    @staticmethod
    def set_surface_outline(surface, color):
        surface.round_outline = color
        surface.event_generate("<Configure>")

    def show_page(self, key):
        if key not in self.pages:
            return
        if self._transition_id:
            try:
                cancel(self.root, self._transition_id)
            except Exception:
                pass
            self._transition_id = None
        self.page = key
        for k, (row, icon, label) in self.nav_buttons.items():
            active = k == key
            color = T.ACTIVE if active else T.RAIL
            fg = T.FG if active else T.MUTED
            for w in (row, icon, label):
                w.configure(bg=color)
            icon.configure(fg=T.ACCENT if active else T.MUTED)
            label.configure(fg=fg)
        self.page_title.configure(text="Export Studio" if key == "export" else self.t("nav_check"))
        self.page_subtitle.configure(text="Import your clips, choose a profile, and export." if key == "export"
                                     else self.t("check_intro"))
        self._position_nav_indicator()
        keys = list(self.pages)
        index = keys.index(key)
        self._active_page = key
        if not hasattr(self, "_page_spring"):
            self._page_spring = Spring(self.root, (index,), self._move_pages, frequency=24)
            self._move_pages((index,))
        else:
            self._page_spring.to((index,))

    def _move_pages(self, value):
        position = value[0]
        width = max(1, self.page_host.winfo_width())
        for index, (key, page) in enumerate(self.pages.items()):
            x = round((index - position) * width)
            if abs(x) >= width:
                page.place_forget()
            else:
                page.place(x=x, y=0, relwidth=1, relheight=1)

    # --------------------------------------------------------- export page

    def build_export(self, body):
        t = self.t
        page = tk.Frame(body, bg=T.BG)
        page.columnconfigure(0, weight=3, minsize=365)
        page.columnconfigure(1, weight=2, minsize=402)
        page.rowconfigure(0, weight=1)
        left = tk.Frame(page, bg=T.BG)
        right = tk.Frame(page, bg=T.PANEL, highlightthickness=1, highlightbackground=T.BORDER)
        right.configure(highlightthickness=0)
        self.rounded_surface(right, T.PANEL, T.BORDER, 18)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
        right.grid(row=0, column=1, sticky="nsew", padx=(9, 0))

        # Import area: large and calm, with the file queue immediately below.
        self.dropzone = tk.Frame(left, bg=T.FIELD, height=240, highlightthickness=1,
                                 highlightbackground=T.BORDER, cursor="hand2")
        self.dropzone.pack(fill="x")
        self.dropzone.configure(highlightthickness=0)
        self.dropzone.pack_propagate(False)
        self.dropzone_surface = self.rounded_surface(self.dropzone, T.FIELD, T.BORDER, 18, clickable=True)
        self.activity_mark = tk.Canvas(self.dropzone, width=46, height=46, bg=T.FIELD,
                                       highlightthickness=0, bd=0)
        self.activity_mark.pack(pady=(18, 3))
        self._reset_activity_mark()
        self.drop_title = tk.Label(self.dropzone, text="Drop videos to optimize", bg=T.FIELD, fg=T.FG,
                                   font=(T.FONT, 17, "bold"))
        self.drop_title.pack()
        self.drop_subtitle = tk.Label(self.dropzone, text="or browse your files · MP4, MOV, MKV, AVI",
                                      bg=T.FIELD, fg=T.MUTED, font=(T.FONT, 9))
        self.drop_subtitle.pack(pady=(4, 9))
        self.import_btn = Button(self.dropzone, "＋   Choose videos", self.browse,
                                 kind="secondary", bg=T.FIELD, height=36)
        self.import_btn.pack()
        self.clip_preview = tk.Label(self.dropzone, bg=T.FIELD, bd=0)
        self.preview_frame = None
        self.dropzone.bind("<Configure>", self.position_clip_preview, add="+")
        for widget in (self.dropzone, *self.dropzone.winfo_children()):
            if widget is not self.import_btn:
                widget.bind("<Button-1>", lambda e: self.browse())
                widget.bind("<Enter>", lambda e: self._drop_hover(True))
                widget.bind("<Leave>", lambda e: self._drop_hover(False))

        queue_head = tk.Frame(left, bg=T.BG)
        queue_head.pack(fill="x", pady=(16, 7))
        self.label(queue_head, "Video queue", 13, bold=True).pack(side="left")
        self.queue_count = tk.Label(queue_head, text="0 videos", bg=T.BG, fg=T.MUTED,
                                    font=(T.FONT, 9))
        self.queue_count.pack(side="left", padx=9)
        Button(queue_head, "＋ Add", self.browse, kind="ghost", bg=T.BG, height=31).pack(side="right")
        queue_card = tk.Frame(left, bg=T.PANEL, highlightthickness=1, highlightbackground=T.BORDER)
        queue_card.pack(fill="both", expand=True)
        queue_card.configure(highlightthickness=0)
        self.rounded_surface(queue_card, T.PANEL, T.BORDER, 17)
        self.queue_list = ttk.Treeview(queue_card, columns=("name", "details"), show="headings",
                                       height=6, selectmode="browse")
        self.queue_list.heading("name", text="VIDEO")
        self.queue_list.heading("details", text="DETAILS")
        self.queue_list.column("name", width=220, minwidth=120, stretch=True)
        self.queue_list.column("details", width=185, minwidth=100, stretch=True, anchor="e")
        scrollbar = ttk.Scrollbar(queue_card, orient="vertical", command=self.queue_list.yview)
        scrollbar.pack(side="right", fill="y", pady=9, padx=(0, 7))
        self.queue_list.configure(yscrollcommand=scrollbar.set)
        self.queue_list.pack(fill="both", expand=True, padx=(8, 3), pady=8)
        self.queue_empty = tk.Label(queue_card, text="Your imported clips will appear here.",
                                    bg=T.PANEL, fg=T.DIM, font=(T.FONT, 10), justify="center")
        self.queue_empty.place(relx=0.5, rely=0.52, anchor="center")
        self.queue_list.bind("<<TreeviewSelect>>", self._queue_selected)
        info_bar = tk.Frame(left, bg=T.BG)
        info_bar.pack(fill="x", pady=(9, 0))
        self.file_name = tk.Label(info_bar, text="No video selected", bg=T.BG, fg=T.FG,
                                  font=(T.FONT, 10, "bold"), anchor="w")
        self.file_name.pack(side="left", fill="x", expand=True)
        self.file_info = tk.Label(info_bar, text="", bg=T.BG, fg=T.MUTED,
                                  font=(T.FONT, 9), anchor="e")
        self.file_info.pack(side="right")
        btns = tk.Frame(left, bg=T.BG)
        btns.pack(fill="x", pady=(8, 0))
        self.remove_btn = Button(btns, t("remove"), self.remove_current)
        self.remove_btn.pack(side="left")
        self.inspect_btn = Button(btns, t("inspect"), self.inspect_current)
        self.inspect_btn.pack(side="left", padx=8)
        self.map_btn = Button(btns, t("buffer_map"), self.open_buffer_map)
        self.map_btn.pack(side="left")
        self.clear_btn = Button(btns, "Clear queue", self.clear_files, kind="ghost", bg=T.BG)
        self.clear_btn.pack(side="right")

        inner = tk.Frame(right, bg=T.PANEL)
        inner.pack(fill="both", expand=True, padx=22, pady=20)
        bottom = tk.Frame(inner, bg=T.PANEL)
        bottom.pack(side="bottom", fill="x")
        def caption(key, first=False):
            label = self.label(inner, t(key), 9, T.MUTED, bold=True)
            label.pack(anchor="w", pady=(0 if first else 12, 5))
            return label

        # The named patch identity anchors the two export profiles below it.
        heading = tk.Frame(inner, bg=T.PANEL)
        heading.pack(fill="x", pady=(0, 12))
        self.label(heading, t("export_title"), 15, bold=True).pack(side=self.side)
        self.label(heading, t("patch_name"), 9, T.ACCENT).pack(side=self.far, pady=(4, 0))
        self.method_segment = Segmented(
            inner,
            [("preserve", t("mode_preserve")), ("smooth", t("mode_smooth")), ("standard", t("mode_standard"))],
            self.upload_mode(), self.on_upload_mode, rtl=self.rtl, min_w=88,
        )
        self.method_segment.pack(anchor="w", fill="x", pady=(0, 9))

        self.orientation_caption = caption("orientation", first=True)
        row = tk.Frame(inner, bg=T.PANEL)
        row.pack(fill="x")
        self.orientation_row = row
        self.seg_orient = Segmented(row, [("vertical", t("o_vertical")), ("horizontal", t("o_horizontal"))],
                                    "vertical", self.on_orient, rtl=self.rtl, min_w=106,
                                    icons={"vertical": "portrait", "horizontal": "landscape"})
        self.seg_orient.pack(side="left")
        self.orient_note = self.label(row, "", 9, T.DIM)
        self.orient_note.pack(side="left", padx=8)
        self.quality_caption = caption("res_title")
        self.seg_quality = Segmented(inner, [("original", t("original"))], self.opts.out_quality,
                                     self.on_quality, rtl=self.rtl, min_w=65)
        self.seg_quality.pack(anchor="w")
        self.export_spec = self.label(inner, "1080p  ·  H.264  ·  MP4", 10, T.FG, bold=True)
        self.export_spec.pack(anchor="w")
        self.fps_caption = self.label(inner, t("fps_title"), 10, T.MUTED, bold=True)
        self.fps_caption.pack(anchor="w", pady=(12, 5))
        self.seg_fps = Segmented(inner, [("original", t("original"))], self.opts.out_fps, self.on_fps,
                                 rtl=self.rtl, min_w=65)
        self.seg_fps.pack(anchor="w")

        self.fps_divider = tk.Frame(inner, height=1, bg=T.BORDER)
        self.fps_divider.pack(fill="x", pady=(13, 6))
        self.sw_colour = self.switch_row(inner, "colour_switch", "colour_desc", self.opts.prep_color == "auto",
                                         self.on_colour)
        self.sw_sharpen = self.switch_row(inner, "sharpen_switch", "sharpen_desc", self.opts.sharpen,
                                          self.on_sharpen)
        self.switch_divider = tk.Frame(inner, height=1, bg=T.BORDER)
        self.switch_divider.pack(fill="x", pady=(8, 2))

        self.plan_box = tk.Frame(inner, bg=T.PANEL)
        self.plan_box.pack(fill="x", pady=(5, 4))

        actions = tk.Frame(bottom, bg=T.PANEL)
        actions.pack(fill="x")
        Button(actions, t("advanced"), self.open_advanced, kind="ghost").pack(side="left")
        self.export_btn = Button(actions, t("export_btn"), self.start, kind="primary", width=140, height=44)
        self.export_btn.pack(side="right")
        self.preview_btn = Button(actions, t("preview_short"), self.preview, height=44)
        self.preview_btn.pack(side="right", padx=(0, 7))
        # shown once an export finished
        self.upload_btn = Button(actions, "UPLOAD", self.upload_to_tiktok, height=44)
        self.upload_btn.pack_forget()
        status = tk.Frame(bottom, bg=T.PANEL)
        status.pack(fill="x", pady=(10, 0))
        self.progress = ProgressLine(status)
        self.progress.pack(fill="x")
        srow = tk.Frame(status, bg=T.PANEL)
        srow.pack(fill="x", pady=(6, 0))
        self.status = self.label(srow, t("status_ready"), 9, T.MUTED)
        self.status.pack(side="left")
        details = self.label(srow, t("show_details"), 10, T.MUTED, cursor="hand2")
        details.configure(font=(T.FONT, 10, "underline"))
        details.pack(side="right")
        details.bind("<Button-1>", lambda e: self.show_log())
        self.cancel_link = self.label(srow, t("cancel"), 9, T.ACCENT, cursor="hand2")
        self.cancel_link.bind("<Button-1>", lambda e: self.cancel_flag.set())
        self.open_link = self.label(srow, t("open_output"), 9, T.FG, cursor="hand2")
        self.open_link.configure(font=(T.FONT, 10, "underline"))
        self.open_link.bind("<Button-1>", lambda e: open_path(self.last_output_dir))
        self.open_link.pack_forget()
        if self.last_output_file and os.path.isfile(self.last_output_file):
            self.upload_btn.pack(side=self.far)
        return page

    def position_clip_preview(self, _event=None):
        if self.preview_frame is not None and self.dropzone.winfo_width() >= 500:
            self.clip_preview.place(relx=1, rely=1, x=-16, y=-15, anchor="se")
        else:
            self.clip_preview.place_forget()

    def switch_row(self, parent, title, desc, value, command):
        row = tk.Frame(parent, bg=T.PANEL)
        row.pack(fill="x", pady=5)
        sw = Switch(row, value, command)
        sw.pack(side="right")
        text = tk.Frame(row, bg=T.PANEL)
        text.pack(side="left", fill="x", expand=True)
        self.label(text, self.t(title), 9, bold=True).pack(anchor="w")
        self.label(text, self.t(desc), 8, T.MUTED, wraplength=230).pack(anchor="w", pady=(2, 0))
        return sw

    def _drop_hover(self, active):
        if self.busy:
            return
        if self._drop_hover_id:
            try:
                cancel(self.root, self._drop_hover_id)
            except tk.TclError:
                pass
        start = self._drop_hover_level
        target = 1.0 if active else 0.0
        began = time.perf_counter()
        def step():
            if not self.dropzone.winfo_exists():
                return
            p = min(1.0, (time.perf_counter() - began) / 0.18)
            self._drop_hover_level = start + (target - start) * _ease(p)
            color = _blend(T.FIELD, "#18200f", self._drop_hover_level)
            outline = _blend(T.BORDER, T.ACCENT, self._drop_hover_level)
            try:
                self.dropzone.configure(bg=color)
                self.set_surface_outline(self.dropzone_surface, outline)
                for widget in self.dropzone.winfo_children():
                    if isinstance(widget, (tk.Label, tk.Canvas, Button)):
                        widget.configure(bg=color)
            except tk.TclError:
                return
            if p < 1:
                self._drop_hover_id = schedule_frame(self.root, step)
            else:
                self._drop_hover_id = None
        step()

    def _queue_selected(self, _event=None):
        selected = self.queue_list.selection()
        if not selected:
            return
        try:
            idx = int(selected[0])
        except (TypeError, ValueError):
            return
        if 0 <= idx < len(self.files) and idx != self.current:
            self.current = idx
            self.refresh()

    def clear_files(self):
        if self.busy:
            return
        self.files.clear()
        self.exports_by_source.clear()
        self.infos.clear()
        self.current = 0
        self.last_output_file = None
        self.drop_title.configure(text="Drop videos to get started")
        self.drop_subtitle.configure(text="or browse your files · MP4, MOV, MKV, AVI")
        self._reset_activity_mark()
        self.refresh()
        self.set_busy(False)

    # ---------------------------------------------------------- check page

    def build_check(self, body):
        t = self.t
        page = tk.Frame(body, bg=T.BG)
        card = tk.Frame(page, bg=T.PANEL)
        card.pack(fill="both", expand=True)
        inner = tk.Frame(card, bg=T.PANEL)
        inner.pack(fill="both", expand=True, padx=32, pady=26)
        self.label(inner, t("nav_check"), 15, bold=True).pack(anchor=self.anchor)
        self.label(inner, t("check_intro"), 10, T.MUTED, wraplength=900).pack(anchor=self.anchor, pady=(4, 16))
        row = tk.Frame(inner, bg=T.PANEL)
        row.pack(fill="x")
        self.check_btn = Button(row, t("check"), lambda: self.check(False), kind="primary", width=140)
        self.check_btn.pack(side=self.far, padx=self.pad(12, 0))
        self.v_url = tk.StringVar(value=getattr(self, "_url", ""))
        e = ttk.Entry(row, textvariable=self.v_url, font=(T.FONT, 11))
        e.pack(side=self.side, fill="x", expand=True, ipady=6)
        e.bind("<Return>", lambda ev: self.check(False))

        self.result_box = tk.Frame(inner, bg=T.PANEL)
        self.result_box.pack(fill="x")
        self.verdict = tk.Frame(self.result_box, bg=T.FIELD)
        self.verdict_dot = tk.Canvas(self.verdict, width=14, height=14, bg=T.FIELD, highlightthickness=0)
        self.verdict_dot.pack(side=self.side, padx=16, pady=14)
        self.verdict_text = tk.Label(self.verdict, text="", bg=T.FIELD, fg=T.FG, font=(T.FONT, 12, "bold"),
                                     justify=self.justify)
        self.verdict_text.pack(side=self.side, pady=14)
        cols = ("name", "res", "fps", "codec", "rate", "size")
        heads = {"name": t("col_stream"), "res": t("col_res"), "fps": "FPS", "codec": t("col_codec"),
                 "rate": t("col_rate"), "size": t("col_size")}
        order = tuple(reversed(cols)) if self.rtl else cols
        self.tree = ttk.Treeview(self.result_box, columns=order, show="headings", height=6, selectmode="none")
        for c in order:
            self.tree.heading(c, text=heads[c], anchor="e" if self.rtl else "w")
            self.tree.column(c, width=220 if c == "name" else 120, anchor="e" if self.rtl else "w")

        acts = tk.Frame(inner, bg=T.PANEL)
        acts.pack(side="bottom", fill="x", pady=(16, 0))
        self.download_btn = Button(acts, t("download"), lambda: self.check(True))
        self.download_btn.pack(side=self.side)
        Button(acts, t("open_folder"), lambda: open_path(self.last_download_dir or downloads_dir()),
               kind="ghost").pack(side=self.side, padx=8)
        self.check_progress = ProgressLine(acts)
        self.check_progress.pack(side=self.side, fill="x", expand=True, padx=8)
        self.check_details = self.label(inner, "", 9, T.MUTED, wraplength=900)
        self.check_details.pack(side="bottom", anchor=self.anchor, pady=(12, 0))
        if self.check_result:
            self.show_check_result(*self.check_result)
        return page

    # ------------------------------------------------------------ state

    def src(self):
        if not self.files:
            return None
        info = self.infos.get(self.files[self.current])
        return info[0] if info else None

    def out_orient(self, src=None):
        src = src or self.src()
        if self.opts.out_orientation in ("vertical", "horizontal"):
            return self.opts.out_orientation
        return src["orientation"] if src else "vertical"

    def refresh(self):
        """Update the export page from the current video and choices."""
        t, src = self.t, self.src()
        selected_path = self.files[self.current] if self.files else None
        if selected_path and selected_path != self._auto_properties_path:
            # A new clip starts from its detected source properties; later manual
            # choices stay put until the user selects another clip.
            self.opts.out_quality = "original"
            self.opts.out_fps = "original"
            self._auto_properties_path = selected_path
        mode = self.upload_mode()
        source_mode = mode in ("preserve", "smooth")
        orient = src["orientation"] if source_mode and src else self.out_orient(src)
        self.seg_orient.set(orient)
        if src and orient != src["orientation"]:
            self.orient_note.configure(text=t("orient_changed"))
        else:
            self.orient_note.configure(text=t("orient_auto") if src else "")
        source_short = int(src["short"] or 0) if src else 0
        source_fps = float(src["fps"] or 0) if src else 0
        quality_options = [("original", t("orig_of", v=quality_name(min(source_short, 2160))) if source_short else t("original")),
                           ("1080", "1080p"), ("1440", "1440p"), ("2160", "4K")]
        quality_disabled = {key for key, _ in quality_options if key != "original"
                            and int(key) > source_short}
        if self.opts.out_quality not in {key for key, _ in quality_options}:
            self.opts.out_quality = "original"
        self.seg_quality.set_options(quality_options, disabled=quality_disabled)
        self.seg_quality.set(self.opts.out_quality)

        fps_options = [("original", t("orig_of", v=f"{min(source_fps, 120):g}") if source_fps else t("original")),
                       ("30", "30"), ("60", "60"), ("120", "120")]
        fps_disabled = {key for key, _ in fps_options if key != "original"
                        and float(key) > source_fps + 0.5}
        if self.opts.out_fps not in {key for key, _ in fps_options}:
            self.opts.out_fps = "original"
        self.seg_fps.set_options(fps_options, disabled=fps_disabled)
        self.seg_fps.set(self.opts.out_fps)
        self.method_segment.set(mode)
        entry = self.infos.get(selected_path)
        frame = entry[1] if entry else None
        if frame is not self.preview_frame:
            self.preview_frame = frame
            if frame is not None:
                scaled = frame.copy()
                scaled.thumbnail((144, 118), Image.Resampling.LANCZOS)
                self.clip_preview.image = ImageTk.PhotoImage(scaled)
                self.clip_preview.configure(image=self.clip_preview.image)
            else:
                self.clip_preview.configure(image="")
                self.clip_preview.image = None
        self.position_clip_preview()
        if mode == "preserve":
            self.quality_caption.configure(text=t("res_title"))
            self.export_spec.configure(text=t("preserve_spec"))
        elif mode == "smooth":
            self.quality_caption.configure(text=t("res_title"))
            self.export_spec.configure(text=f"{self._selected_quality_label(src)}  ·  H.264  ·  MP4  ·  {self._selected_fps_label(src)} fps")
        else:
            self.quality_caption.configure(text=t("res_title"))
            self.export_spec.configure(text=f"{self._selected_quality_label(src)}  ·  H.264  ·  MP4  ·  {self._selected_fps_label(src)} fps")
        if mode == "preserve":
            self.export_spec.configure(text=(
                f"{src['width']}×{src['height']}  ·  {src['fps']:.0f} fps  ·  OQM"
                if src else t("preserve_spec")
            ))
        if source_mode:
            self.orientation_caption.pack_forget()
            self.orientation_row.pack_forget()
            self.sw_colour.master.pack_forget()
            self.sw_sharpen.master.pack_forget()
        else:
            self.quality_caption.configure(text=t("res_title"))
            if not self.orientation_caption.winfo_manager():
                self.orientation_caption.pack(anchor=self.anchor, pady=(0, 5), before=self.quality_caption)
            if not self.orientation_row.winfo_manager():
                self.orientation_row.pack(fill="x", before=self.quality_caption)
            if not self.fps_caption.winfo_manager():
                self.fps_caption.pack(anchor=self.anchor, pady=(12, 5), before=self.fps_divider)
            if not self.seg_fps.winfo_manager():
                self.seg_fps.pack(anchor=self.anchor, before=self.fps_divider)
            if not self.sw_colour.master.winfo_manager():
                self.sw_colour.master.pack(fill="x", pady=3, before=self.switch_divider)
            if not self.sw_sharpen.master.winfo_manager():
                self.sw_sharpen.master.pack(fill="x", pady=3, before=self.switch_divider)

        if mode == "preserve":
            self.fps_caption.pack_forget()
            self.seg_fps.pack_forget()
        else:
            if not self.fps_caption.winfo_manager():
                self.fps_caption.pack(anchor=self.anchor, pady=(12, 5), before=self.fps_divider)
            if not self.seg_fps.winfo_manager():
                self.seg_fps.pack(anchor=self.anchor, before=self.fps_divider)

        if mode == "preserve":
            self.seg_quality.pack_forget()
        elif not self.seg_quality.winfo_manager():
            self.seg_quality.pack(anchor=self.anchor, before=self.export_spec)

        if not self.files:
            self.file_name.configure(text="No video selected")
            self.file_info.configure(text="")
        elif src is None:
            self.file_name.configure(text=os.path.basename(self.files[self.current]))
            self.file_info.configure(text="Analyzing video…")
        else:
            self.file_name.configure(text=os.path.basename(src["path"]))
            parts = [f"{src['width']}×{src['height']}", f"{src['fps']:.0f} fps", fmt_duration(src["duration"])]
            if src["colour"]["kind"] != "sdr":
                parts.append("HDR")
            self.file_info.configure(text="   ·   ".join(parts))
        self.queue_count.configure(text=f"{len(self.files)} video" + ("s" if len(self.files) != 1 else ""))
        self.queue_list.delete(*self.queue_list.get_children())
        for i, path in enumerate(self.files):
            info = self.infos.get(path)
            src_info = info[0] if info else None
            detail = (f"{src_info['width']}×{src_info['height']}   ·   {src_info['fps']:.0f} fps"
                      if src_info else "Reading video details…")
            tag = f"queue_in_{i}"
            is_new = path in self._queue_new_paths
            self.queue_list.tag_configure(tag, background="#3a4d20" if is_new else T.PANEL)
            self.queue_list.insert("", "end", iid=str(i), values=(os.path.basename(path), detail), tags=(tag,))
            if is_new:
                self._queue_new_paths.discard(path)
                self._animate_queue_row(tag)
        if self.files:
            self.queue_empty.place_forget()
            self.queue_list.selection_set(str(self.current))
            self.queue_list.see(str(self.current))
        else:
            self.queue_empty.place(relx=0.5, rely=0.52, anchor="center")
        self.remove_btn.set_enabled(bool(self.files))
        self.inspect_btn.set_enabled(bool(self.files))
        self.map_btn.set_enabled(bool(self.files))
        self.clear_btn.set_enabled(bool(self.files))
        self.render_plan(src)

    def _animate_queue_row(self, tag):
        began = time.perf_counter()
        start, end = "#3a4d20", T.PANEL
        def step():
            if not self.queue_list.winfo_exists():
                return
            p = min(1.0, (time.perf_counter() - began) / 0.34)
            self.queue_list.tag_configure(tag, background=_blend(start, end, _ease(p)))
            if p < 1:
                schedule_frame(self.root, step)
        step()
    def render_plan(self, src):
        for w in self.plan_box.winfo_children():
            w.destroy()
        if not src:
            self.label(self.plan_box, self.t("plan_empty"), 10, T.DIM).pack(anchor=self.anchor)
            return
        _, steps = make_plan(src, self.opts)
        warnings = sum(key.startswith("pl_warn") for key, _ in steps)
        Button(self.plan_box, self.t("plan_title"), lambda: self.show_plan(steps),
               kind="secondary", height=30).pack(side=self.side)
        if warnings:
            self.label(self.plan_box, f"⚠  {warnings}", 10, T.WARN).pack(side=self.side, padx=10)

    def show_plan(self, steps):
        window = self.dialog(self.t("plan_title"))
        body = tk.Frame(window, bg=T.PANEL, padx=24, pady=18)
        body.pack(fill="both", expand=True)
        self.label(body, self.t("plan_title"), 15, bold=True).pack(anchor=self.anchor, pady=(0, 9))
        for key, params in steps:
            params = dict(params)
            if "o" in params:
                params["o"] = self.t("o_" + params["o"])
            row = tk.Frame(body, bg=T.PANEL)
            row.pack(fill="x", pady=3)
            dot = tk.Canvas(row, width=10, height=10, bg=T.PANEL, highlightthickness=0)
            warn = key.startswith("pl_warn")
            dot.create_oval(1, 1, 9, 9, fill=T.WARN if warn else T.ACCENT, outline="")
            dot.pack(side=self.side, padx=self.pad(0, 10))
            self.label(row, self.t(key, **params), 10, wraplength=470).pack(side=self.side)
        Button(body, self.t("close"), window.destroy).pack(anchor="w" if self.rtl else "e", pady=(12, 0))

    # ------------------------------------------------------------ events

    def on_orient(self, key):
        src = self.src()
        self.opts.out_orientation = "auto" if (src and key == src["orientation"]) else key
        self.refresh()

    def on_fps(self, key):
        self.opts.out_fps = key
        self.refresh()

    def on_quality(self, key):
        self.opts.out_quality = key
        self.refresh()

    def _selected_quality_label(self, src):
        if not src:
            return "Source resolution"
        selected = min(int(src["short"] or 0), 2160) if self.opts.out_quality == "original" else int(self.opts.out_quality)
        selected = min(selected, int(src["short"] or selected), 2160)
        return f"{quality_name(selected)} (source-safe)"

    def _selected_fps_label(self, src):
        if not src:
            return "Source"
        selected = min(float(src["fps"] or 30), 120) if self.opts.out_fps == "original" else min(float(self.opts.out_fps), float(src["fps"] or 30), 120)
        return f"{selected:g}"

    def on_colour(self, value):
        self.opts.prep_color = "auto" if value else "off"
        self.refresh()

    def upload_mode(self):
        if self.opts.preserve_video:
            return "preserve"
        if self.opts.smooth_mobile:
            return "smooth"
        return "standard"

    def on_upload_mode(self, mode):
        self.opts.preserve_video = mode == "preserve"
        self.opts.smooth_mobile = mode == "smooth"
        self.refresh()

    def on_sharpen(self, value):
        self.opts.sharpen = value
        self.refresh()

    def change_language(self, key):
        self.opts.language = key
        self._url = self.v_url.get()
        save_settings(self.opts)
        self.build()

    def step_video(self, delta):
        if self.files:
            self.current = (self.current + delta) % len(self.files)
            self.refresh()

    def _phone_click(self):
        if not self.files:
            self.browse()

    def add_files(self, paths):
        added = []
        for p in paths:
            p = os.path.abspath(p)
            if os.path.isfile(p) and p not in self.files:
                self.files.append(p)
                added.append(p)
        if added:
            self._queue_new_paths.update(added)
            self.current = self.files.index(added[0])
            for p in added:
                threading.Thread(target=self._analyze, args=(p,), daemon=True).start()
            self.refresh()
            self.set_busy(self.busy)
            self.flash_dropzone(len(added))

    def flash_dropzone(self, count):
        if self._drop_reset_id:
            try:
                cancel(self.root, self._drop_reset_id)
            except tk.TclError:
                pass
        noun = "video" if count == 1 else "videos"
        self._set_stage(f"Added {count} {noun}", "Ready to process")
        self.set_surface_outline(self.dropzone_surface, T.ACCENT)
        self.animate_import_badge()
        self._drop_reset_id = self.root.after(900, self._reset_dropzone)

    def animate_import_badge(self):
        if self._badge_anim_id:
            try:
                cancel(self.root, self._badge_anim_id)
            except tk.TclError:
                pass
        began = time.perf_counter()
        def draw():
            if not self.activity_mark.winfo_exists():
                return
            p = min(1.0, (time.perf_counter() - began) / 0.46)
            eased = _ease(p)
            self.activity_mark.delete("all")
            radius = 7 + 12 * eased
            ring = _blend(T.ACCENT, T.FIELD, eased * 0.48)
            self.activity_mark.create_oval(23-radius, 23-radius, 23+radius, 23+radius,
                                           outline=ring, width=2)
            check = max(0.0, min(1.0, (p - 0.18) / 0.50))
            if check:
                joint = (16 + 6 * check, 23 + 6 * check)
                self.activity_mark.create_line(16, 23, *joint, fill=T.ACCENT,
                                               width=3, capstyle="round", joinstyle="round")
                if check > 0.48:
                    q = (check - 0.48) / 0.52
                    end = (joint[0] + 11 * q, joint[1] - 12 * q)
                    self.activity_mark.create_line(*joint, *end, fill=T.ACCENT,
                                                   width=3, capstyle="round", joinstyle="round")
            if p < 1:
                self._badge_anim_id = schedule_frame(self.root, draw)
            else:
                self._badge_anim_id = None
                self._reset_activity_mark()
        draw()

    def _reset_dropzone(self):
        self._drop_reset_id = None
        if self.busy or self.files:
            self._set_stage("Drop more videos here", "Add to your queue · MP4, MOV, MKV, AVI")
        else:
            self._set_stage("Drop videos to get started", "or browse your files · MP4, MOV, MKV, AVI")
        self.set_surface_outline(self.dropzone_surface, T.BORDER)

    def _set_stage(self, title, subtitle, color=None):
        if self._stage_anim_id:
            try:
                cancel(self.root, self._stage_anim_id)
            except tk.TclError:
                pass
        color = color or T.FG
        self.drop_title.configure(text=title, fg=T.DIM)
        self.drop_subtitle.configure(text=subtitle)
        began = time.perf_counter()
        def step():
            p = min(1.0, (time.perf_counter() - began) / 0.17)
            self.drop_title.configure(fg=_blend(T.DIM, color, _ease(p)))
            if p < 1:
                self._stage_anim_id = schedule_frame(self.root, step)
            else:
                self._stage_anim_id = None
        step()

    def _analyze(self, path):
        try:
            src = analyze(path)
            self.emit("analyzed", (path, src, thumbnail(path, src)))
        except Exception as e:
            self.emit("log", self.t("cannot_inspect", name=os.path.basename(path), msg=e))

    def browse(self):
        self.add_files(filedialog.askopenfilenames(
            title=self.t("add_videos"), filetypes=[("Video", VIDEO_TYPES), ("*", "*.*")]))

    def remove_current(self):
        if self.files and not self.busy:
            self.infos.pop(self.files.pop(self.current), None)
            self.current = max(0, min(self.current, len(self.files) - 1))
            self.refresh()
            self.set_busy(self.busy)

    def inspect_current(self):
        if not self.files:
            return
        path = self.files[self.current]
        try:
            for line in inspect(path)[1]:
                self.log(line)
        except Exception as e:
            self.log(self.t("cannot_inspect", name=os.path.basename(path), msg=e))
        self.show_log()

    def open_buffer_map(self):
        from .buffer_view import BufferView
        if self.files:
            path = self.files[self.current]
            BufferView(self, path, self.exports_by_source.get(path))

    # --------------------------------------------------------- dialogs

    def dialog(self, title):
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=T.PANEL)
        win.transient(self.root)
        T.dark_title_bar(win)
        return win

    def open_advanced(self):
        t, o = self.t, self.opts
        win = self.dialog(t("advanced"))
        win.resizable(False, False)
        frm = tk.Frame(win, bg=T.PANEL)
        frm.pack(fill="both", expand=True, padx=26, pady=22)
        lc, cc = (1, 0) if self.rtl else (0, 1)

        def row(r, key, widget, stretch=True):
            self.label(frm, t(key), 10, T.MUTED).grid(
                row=r, column=lc, sticky=self.anchor, padx=self.pad(0, 16), pady=6
            )
            widget.grid(row=r, column=cc, sticky="ew" if stretch else self.anchor, pady=6)

        encoder = Choice(frm, t, ENCODERS, "e_", o.prep_encoder, 28)
        row(0, "encoder", encoder.widget)
        trim = tk.Frame(frm, bg=T.PANEL)
        start_value = tk.StringVar(value=fmt_time(o.trim_start))
        end_value = tk.StringVar(value=fmt_time(o.trim_end))
        for widget in (
            self.label(trim, t("trim_from"), 10, T.MUTED),
            ttk.Entry(trim, textvariable=start_value, width=9),
            self.label(trim, t("trim_to"), 10, T.MUTED),
            ttk.Entry(trim, textvariable=end_value, width=9),
        ):
            widget.pack(side=self.side, padx=self.pad(0, 6))
        row(1, "trim", trim, stretch=False)

        output = tk.Frame(frm, bg=T.PANEL)
        output_value = tk.StringVar(value=o.out_dir or "")
        Button(output, t("browse"), lambda: output_value.set(
            filedialog.askdirectory(parent=win) or output_value.get()
        )).pack(side=self.far, padx=self.pad(8, 0))
        ttk.Entry(output, textvariable=output_value, width=30).pack(side=self.side, fill="x", expand=True)
        row(2, "output_title", output)
        self.label(frm, t("output_hint"), 9, T.DIM).grid(row=3, column=cc, sticky=self.anchor)
        fast_switch = Switch(frm, o.fast_4k)
        row(4, "fast_4k", fast_switch, stretch=False)
        self.label(frm, t("fast_4k_hint"), 9, T.MUTED, wraplength=280).grid(
            row=5, column=cc, sticky=self.anchor)

        def save():
            try:
                ts, te = parse_time(start_value.get()), parse_time(end_value.get())
                if ts and te and te <= ts:
                    raise ValueError(t("invalid", name=t("trim")))
                folder = output_value.get().strip() or None
                if folder and not os.path.isdir(folder):
                    raise ValueError(t("no_outdir"))
            except Exception as exc:
                messagebox.showerror(t("advanced"), str(exc), parent=win)
                return
            self.opts = replace(self.opts, prep_encoder=encoder.get(),
                                trim_start=ts, trim_end=te, out_dir=folder, fast_4k=fast_switch.get(),
                                frames_method="none", upscale_model="off",
                                motion_blur=False, prep_upscale="off", prep_interpolation="none")
            save_settings(self.opts)
            def close_dialog():
                began, start_height = time.perf_counter(), max(120, win.winfo_height())
                x, y, width = win.winfo_x(), win.winfo_y(), win.winfo_width()
                def collapse():
                    if not win.winfo_exists():
                        return
                    p = min(1.0, (time.perf_counter() - began) / 0.16)
                    h = max(42, round(start_height * (1 - _ease(p))))
                    win.geometry(f"{width}x{h}+{x}+{y + (start_height - h) // 2}")
                    if p < 1:
                        schedule_frame(win, collapse)
                    else:
                        win.destroy()
                        self.refresh()
                collapse()
            close_dialog()

        Button(frm, t("close"), save, kind="primary", width=140).grid(
            row=6, column=cc, sticky="w" if self.rtl else "e", pady=(20, 0)
        )
        win.update_idletasks()
        final_w, final_h = win.winfo_width(), win.winfo_height()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - final_w) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - final_h) // 2)
        win.geometry(f"{final_w}x72+{x}+{y + (final_h - 72) // 2}")
        began = time.perf_counter()
        def expand():
            if not win.winfo_exists():
                return
            p = min(1.0, (time.perf_counter() - began) / 0.2)
            h = round(72 + (final_h - 72) * _ease(p))
            win.geometry(f"{final_w}x{h}+{x}+{y + (final_h - h) // 2}")
            if p < 1:
                schedule_frame(win, expand)
        win.grab_set()
        expand()

    def show_log(self):
        if self.log_win is not None and self.log_win.winfo_exists():
            self.log_win.lift()
            return
        win = self.log_win = self.dialog(self.t("log_title"))
        win.geometry("820x460")
        frame = tk.Frame(win, bg=T.PANEL)
        frame.pack(fill="both", expand=True, padx=16, pady=16)
        self.log_text = tk.Text(frame, wrap="word", state="disabled")
        T.style_tk(self.log_text, mono=True)
        sb = ttk.Scrollbar(frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb.set)
        sb.pack(side=self.far, fill="y")
        self.log_text.pack(side=self.side, fill="both", expand=True)
        self.log_text.tag_configure("rtl", justify="right", font=(T.FONT, 10))
        for line in self.log_lines:
            self._append(self.log_text, line)

    def _append(self, widget, msg):
        widget.configure(state="normal")
        arabic = any("Ø€" <= c <= "Û¿" for c in msg)
        widget.insert("end", msg + "\n", ("rtl",) if arabic else ())
        widget.see("end")
        widget.configure(state="disabled")

    def log(self, msg):
        self.log_lines.append(msg)
        if self.log_win is not None and self.log_win.winfo_exists():
            self._append(self.log_text, msg)

    # ------------------------------------------------------------ actions

    def set_busy(self, busy):
        self.busy = busy
        self.export_btn.set_enabled(not busy)
        self.preview_btn.set_enabled(not busy and bool(self.files))
        self.check_btn.set_enabled(not busy)
        self.download_btn.set_enabled(not busy)
        self.clear_btn.set_enabled(not busy and bool(self.files))
        if busy:
            self.open_link.pack_forget()
            self.cancel_link.pack(side=self.far, padx=14)
            if self.page == "export":
                self._set_stage("Processing your video", "Live export progress is shown below")
                self.animate_activity()
        else:
            self.cancel_link.pack_forget()
            self._activity_angle = None

    def spawn(self, target, *args):
        self.cancel_flag.clear()
        self.set_busy(True)
        threading.Thread(target=target, args=args, daemon=True).start()

    def emit(self, kind, data=None):
        self.events.put((kind, data))

    def _tools_ok(self):
        if not find_tool("ffmpeg"):
            messagebox.showerror(self.t("export_btn"), self.t("need_ffmpeg"))
            return False
        return True

    def start(self):
        if not self.files:
            self.browse()
            return
        if not self._tools_ok():
            return
        save_settings(self.opts)
        self.progress["value"] = 0
        self._set_stage("Preparing your export", "Your selected processing mode and quality settings are preserved")
        self._reset_activity_mark()
        self.spawn(self.work, list(self.files), replace(self.opts))

    def animate_activity(self, angle=0):
        if not self.busy or self.page != "export":
            return
        self.activity_mark.delete("all")
        self.activity_mark.create_oval(5, 5, 41, 41, outline=T.BORDER, width=2)
        self.activity_mark.create_arc(5, 5, 41, 41, start=angle, extent=105, style="arc",
                                      outline=T.ACCENT, width=3)
        self._activity_angle = (angle + 18) % 360
        schedule_frame(self.root, lambda: self.animate_activity(self._activity_angle))

    def show_completion(self):
        self._set_stage("Export complete", "Your processed video is ready", color=T.GOOD)
        self.activity_mark.delete("all")
        began = time.perf_counter()
        def draw():
            p = min(1.0, (time.perf_counter() - began) / 0.48)
            eased = _ease(p)
            self.activity_mark.delete("all")
            ring_p = min(1.0, eased * 1.25)
            radius = 10 + 10 * ring_p
            ring = _blend(T.GOOD, T.FIELD, ring_p * 0.50)
            self.activity_mark.create_oval(23-radius, 23-radius, 23+radius, 23+radius,
                                           outline=ring, width=2)
            check_p = max(0.0, min(1.0, (eased - 0.14) / 0.62))
            if check_p:
                joint = (17 + 5 * check_p, 22 + 5 * check_p)
                self.activity_mark.create_line(17, 22, *joint, fill=T.GOOD,
                                               width=3, capstyle="round", joinstyle="round")
                if check_p > 0.45:
                    tail = (check_p - 0.45) / 0.55
                    end = (joint[0] + 10 * tail, joint[1] - 11 * tail)
                    self.activity_mark.create_line(*joint, *end, fill=T.GOOD,
                                                   width=3, capstyle="round", joinstyle="round")
            if p < 1:
                schedule_frame(self.root, draw)
        draw()

    def work(self, files, opts):
        ok, out, errors = 0, None, []
        for n, path in enumerate(files):
            if self.cancel_flag.is_set():
                break
            self.emit("status", self.t("status_working", n=n + 1, total=len(files)))
            self.emit("log", f"\n=== [{n + 1}/{len(files)}] {os.path.basename(path)}")
            try:
                info = self.infos.get(path)
                src = info[0] if info else analyze(path)
                run_opts, _ = make_plan(src, opts)
                if not run_opts.any_step():  # nothing to change: still produce a clean copy
                    run_opts = replace(run_opts, prepare=True)
                out = run(path, run_opts, log=lambda m: self.emit("log", m),
                          progress=lambda f, n=n: self.emit("progress", (n + f) / len(files)),
                          cancel=self.cancel_flag.is_set)
                self.emit("log", self.t("saved", path=out))
                self.emit("export_path", (path, out))
                ok += 1
            except Exception as e:
                self.emit("log", self.t("error", msg=e))
                errors.append(f"{os.path.basename(path)}:\n{e}")
        self.emit("done", (ok, len(files), out, errors))

    def preview(self):
        src = self.src()
        if not src or not self._tools_ok():
            return
        run_opts, _ = make_plan(src, self.opts)
        if not run_opts.prepare:
            messagebox.showinfo(self.t("preview_short"), self.t("pl_instant"))
            return
        self.progress["value"] = 0
        self.status.configure(text=self.t("rendering_preview", s=6), fg=T.MUTED)
        self.spawn(self.preview_work, src["path"], run_opts)

    def preview_work(self, path, opts):
        try:
            out = make_preview(path, opts, progress=lambda f: self.emit("progress", f),
                               cancel=self.cancel_flag.is_set, log=lambda m: self.emit("log", m))
            self.emit("preview_done", out)
        except Exception as e:
            self.emit("log", self.t("error", msg=e))
            self.emit("preview_done", None)

    def check(self, download):
        url = self.v_url.get().strip()
        if not url:
            return
        self.check_progress["value"] = 0
        self.verdict.pack_forget()
        self.tree.pack_forget()
        self.check_details.configure(text=self.t("checking"))
        self.spawn(self.check_work, url, download)

    def check_work(self, url, download):
        t = self.t
        try:
            info, session = linkcheck.check(url)
            best = info["best_fps"]
            lines = [f"@{info['author']}   {info['title']}",
                     t("via", src="TikTok" if info["source"] == "tiktok" else "tikwm.com")
                     + f"   Â·   {info['duration']}s"
                     + (f"   Â·   VQScore {info['vqscore']}" if info.get("vqscore") else "")]
            if download:
                folder = downloads_dir()
                name = f"tiktok_{info['url'].rstrip('/').split('/')[-1].split('?')[0]}.mp4"
                dest = os.path.join(folder, name)
                linkcheck.download(info, session, dest, progress=lambda f: self.emit("cprogress", f),
                                   cancel=self.cancel_flag.is_set)
                self.last_download_dir = folder
                result, _ = inspect(dest)
                v = result.get("video") or {}
                lines.append(t("saved_to", path=dest))
                if v:
                    lines.append(f"{v['width']}Ã—{v['height']}   Â·   {v['fps']:.2f} fps   Â·   {v['codec']}")
                if not best and v.get("fps"):
                    best = round(v["fps"])
            self.emit("check_result", (info, best, "\n".join(lines)))
        except Exception as e:
            self.emit("check_result", (None, 0, t("error", msg=e)))

    def show_check_result(self, info, best, details):
        self.check_result = (info, best, details)
        self.check_details.configure(text=details)
        if not info:
            return
        verdict = linkcheck.verdict(best)
        text = self.t("v_" + verdict)
        if best:
            text = self.t("best_fps", fps=best) + "   Â·   " + text
        color = {"smooth": T.GOOD, "normal": T.WARN}.get(verdict, T.MUTED)
        self.verdict_dot.delete("all")
        self.verdict_dot.create_oval(1, 1, 13, 13, fill=color, outline="")
        self.verdict_text.configure(text=text, fg=color)
        self.verdict.pack(fill="x", pady=(18, 0))
        self.tree.pack(fill="x", pady=(14, 0))
        self.tree.delete(*self.tree.get_children())
        for s in info["streams"]:
            vals = {"name": s["name"], "res": f"{s['width']}Ã—{s['height']}" if s["width"] else "?",
                    "fps": s["fps"] or "?", "codec": s["codec"],
                    "rate": f"{s['mbps']:.2f} Mbps" if s["mbps"] else "",
                    "size": f"{s['size'] / 1e6:.1f} MB" if s["size"] else ""}
            self.tree.insert("", "end", values=[vals[c] for c in self.tree["columns"]])

    def poll(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "drop":
                    self.add_files(data)
                elif kind == "analyzed":
                    path, src, frame = data
                    if path in self.files:
                        self.infos[path] = (src, frame)
                        if self.files[self.current] == path:
                            self.refresh()
                elif kind == "log":
                    self.log(data)
                elif kind == "export_path":
                    source, output = data
                    self.exports_by_source[source] = output
                elif kind == "status":
                    self.status.configure(text=data, fg=T.MUTED)
                    self.sidebar_status.configure(text=data)
                elif kind == "progress":
                    self.progress["value"] = data
                elif kind == "cprogress":
                    self.check_progress["value"] = data
                elif kind == "check_result":
                    self.check_progress["value"] = 1.0
                    self.set_busy(False)
                    self.show_check_result(*data)
                elif kind == "preview_done":
                    self.set_busy(False)
                    self.status.configure(text=self.t("status_ready"), fg=T.MUTED)
                    if data:
                        self.progress["value"] = 1.0
                        open_path(data)
                elif kind == "done":
                    ok, total, out, errors = data
                    self.set_busy(False)
                    self.log("\n" + self.t("finished", ok=ok, total=total))
                    if ok == total and out:
                        self.progress["value"] = 1.0
                        self.show_completion()
                        self.sidebar_status.configure(text="Export complete")
                        self.last_output_dir = os.path.dirname(out)
                        saved_next_to_source = all(
                            os.path.dirname(os.path.abspath(f)) == self.last_output_dir for f in self.files)
                        text = (self.t("status_done") if saved_next_to_source and not self.opts.out_dir
                                else self.t("status_done_dir", path=self.last_output_dir))
                        self.status.configure(text=text, fg=T.GOOD)
                        self.open_link.pack(side=self.far, padx=14)
                        self.last_output_file = out
                        self.upload_btn.pack(side=self.far)
                    else:
                        self.status.configure(text=self.t("status_failed"), fg=T.WARN)
                        self.sidebar_status.configure(text="Export failed")
                        self.drop_title.configure(text="Export could not finish")
                        self.drop_subtitle.configure(text="Open details to see the processing log")
                    if errors and not self.cancel_flag.is_set():
                        messagebox.showerror(self.t("export_failed"), "\n\n".join(errors[:3]))
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def upload_to_tiktok(self):
        """Open TikTok Studio's upload page and show the exported file, selected, ready to drag in.

        A browser never lets another program fill a web page's file box, so the drag is the user's."""
        out = self.last_output_file
        if not out or not os.path.isfile(out):
            messagebox.showinfo("UPLOAD TO TIKTOK", self.t("upload_no_file"))
            return
        webbrowser.open(TIKTOK_UPLOAD_URL)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(out)])  # noqa: S603,S607
        self.status.configure(text=self.t("upload_hint"), fg=T.FG)

    def on_close(self):
        if self.busy:
            if not messagebox.askyesno(self.t("quit"), self.t("running_quit")):
                return
            self.cancel_flag.set()
        save_settings(self.opts)
        self.root.destroy()

    def mainloop(self):
        self.root.mainloop()


def run_gui(files=()):
    App(files).mainloop()

