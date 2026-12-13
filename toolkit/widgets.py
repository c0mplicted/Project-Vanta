"""Hand-drawn controls for the main window: segmented picker, switch,
buttons, nav tabs and the phone preview. Plain Tk canvases so they look
the same on every Windows version."""

import tkinter as tk
import tkinter.font as tkfont
import math
import time
from functools import wraps

from . import theme as T
from .motion import frame as schedule_frame, cancel, Spring

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageTk
except ImportError:  # pragma: no cover - Pillow is bundled
    Image = None


def _rounded(c, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


def _ease(t):
    """A quick, monotonic ease-out with a soft, spring-like settle."""
    t = max(0.0, min(1.0, t))
    k = 7.5
    end = 1 - (1 + k) * math.exp(-k)
    return (1 - (1 + k * t) * math.exp(-k * t)) / end


def _mix(a, b, amount):
    if not a or not b:
        return b or a
    amount = max(0.0, min(1.0, amount))
    av = tuple(int(a[i:i + 2], 16) for i in (1, 3, 5))
    bv = tuple(int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(av, bv))


def retained(draw):
    @wraps(draw)
    def render(self):
        self._reuse_cursor = 0
        draw(self)
        for _, item in self._reuse_items[self._reuse_cursor:]:
            tk.Canvas.delete(self, item)
        del self._reuse_items[self._reuse_cursor:]
    return render


class AnimatedCanvas(tk.Canvas):
    """Move existing canvas items instead of deleting and reallocating each frame."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._reuse_items = []
        self._reuse_cursor = 0

    def delete(self, *args):
        if args != ("all",):
            super().delete(*args)

    def _item(self, kind, coordinates, options):
        index = self._reuse_cursor
        self._reuse_cursor += 1
        if index < len(self._reuse_items) and self._reuse_items[index][0] != kind:
            for _, item in self._reuse_items[index:]:
                tk.Canvas.delete(self, item)
            del self._reuse_items[index:]
        if index == len(self._reuse_items):
            item = getattr(super(), "create_" + kind)(*coordinates, **options)
            self._reuse_items.append((kind, item))
        else:
            item = self._reuse_items[index][1]
            self.coords(item, *coordinates)
            self.itemconfigure(item, **options)
        return item

    def create_polygon(self, *coords, **options):
        return self._item("polygon", coords, options)

    def create_rectangle(self, *coords, **options):
        return self._item("rectangle", coords, options)

    def create_oval(self, *coords, **options):
        return self._item("oval", coords, options)

    def create_text(self, *coords, **options):
        return self._item("text", coords, options)


class Segmented(AnimatedCanvas):
    """Segmented control: one choice out of a few, all visible."""

    def __init__(self, parent, options, value, command=None, bg=T.PANEL, rtl=False, height=38, min_w=64,
                 icons=None):
        super().__init__(parent, height=height, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.font = tkfont.Font(family=T.FONT, size=10)
        self.font_sel = tkfont.Font(family=T.FONT, size=10, weight="bold")
        self.command, self.rtl, self.h, self.min_w = command, rtl, height, min_w
        self.icons = icons or {}
        self.value, self.hover = value, None
        self._selection = None
        self._anim_id = None
        self.set_options(options)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._set_hover(None))

    def set_options(self, options, disabled=()):
        if list(options) == getattr(self, "options", None) and set(disabled) == getattr(self, "disabled_keys", None):
            return
        self.options = list(options)
        self.disabled_keys = set(disabled)
        self.widths = {k: max(self.min_w, self.font_sel.measure(label) + 32 + (22 if k in self.icons else 0))
                       for k, label in self.options}
        self.configure(width=sum(self.widths.values()) + 8)
        self._selection = self._target_span()
        self.draw()

    def _target_span(self):
        return next(((x1, x2) for key, _, x1, x2 in self._spans() if key == self.value), (4, 4))

    def _spans(self):
        x, out = 4, []
        for key, label in self._order():
            out.append((key, label, x, x + self.widths[key]))
            x += self.widths[key]
        return out

    def _order(self):
        return list(reversed(self.options)) if self.rtl else self.options

    @retained
    def draw(self):
        self.delete("all")
        w = sum(self.widths.values()) + 8
        _rounded(self, 1, 1, w - 1, self.h - 1, 12, fill=T.FIELD, outline=T.BORDER)
        if self._selection:
            x1, x2 = self._selection
            _rounded(self, x1, 4, x2, self.h - 4, 9, fill=T.SEL_BG, outline=T.SEL_BG)
        for key, label, x1, x2 in self._spans():
            if key in self.disabled_keys:
                color, font = T.DIM, self.font
            elif key == self.value:
                color, font = T.SEL_FG, self.font_sel
            else:
                color, font = (T.FG if key == self.hover else T.MUTED), self.font
            cx, cy = (x1 + x2) / 2, self.h / 2
            icon = self.icons.get(key)
            if icon:
                tw = font.measure(label)
                ix = cx - (tw + 22) / 2 + 7
                iw, ih = (8, 13) if icon == "portrait" else (14, 8)
                self.create_rectangle(ix - iw / 2, cy - ih / 2, ix + iw / 2, cy + ih / 2, outline=color, width=2)
                cx += 11
            self.create_text(cx, cy, text=label, fill=color, font=font)

    def _key_at(self, x):
        for key, _, x1, x2 in self._spans():
            if x1 <= x < x2:
                return key
        return None

    def _click(self, e):
        key = self._key_at(e.x)
        if key is not None and key not in self.disabled_keys and key != self.value:
            self.set(key)
            if self.command:
                self.command(key)

    def _motion(self, e):
        self._set_hover(self._key_at(e.x))

    def _set_hover(self, key):
        if key != self.hover:
            self.hover = key
            self.draw()

    def get(self):
        return self.value

    def set(self, key):
        if key == self.value:
            return
        self.value = key
        if not hasattr(self, "_spring"):
            self._spring = Spring(self, self._selection or self._target_span(), self._move)
        self._spring.to(self._target_span())

    def _move(self, value):
        self._selection = value
        self.draw()


class Switch(AnimatedCanvas):
    def __init__(self, parent, value, command=None, bg=T.PANEL):
        super().__init__(parent, width=46, height=26, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.value, self.command = bool(value), command
        self._anim_id = None
        self._position = 33 if self.value else 13
        self.bind("<Button-1>", self.toggle)
        self.draw()

    @retained
    def draw(self):
        self.delete("all")
        on = self.value
        _rounded(self, 1, 2, 45, 24, 11, fill=T.ACCENT if on else T.BORDER, outline=T.ACCENT if on else T.BORDER)
        x = self._position
        self.create_oval(x - 9, 4, x + 9, 22, fill="#ffffff" if on else T.MUTED, outline="")

    def toggle(self, _e=None):
        self.set(not self.value)
        if self.command:
            self.command(self.value)

    def get(self):
        return self.value

    def set(self, value):
        value = bool(value)
        if value == self.value:
            self.draw()
            return
        self.value = value
        if not hasattr(self, "_spring"):
            self._spring = Spring(self, (self._position,), self._move, frequency=32)
        self._spring.to((33 if value else 13,))

    def _move(self, value):
        self._position = value[0]
        self.draw()


class Button(AnimatedCanvas):
    """Rounded button. kind: primary | secondary | ghost."""

    STYLES = {
        "primary": (T.ACCENT, T.ACCENT_HI, T.SEL_FG, ("bold", 11)),
        "secondary": (T.PANEL2, T.BORDER, T.FG, ("normal", 10)),
        "ghost": (None, T.PANEL2, T.MUTED, ("normal", 10)),
    }

    def __init__(self, parent, text, command, kind="secondary", bg=T.PANEL, height=None, width=None):
        self.kind = kind
        weight, size = self.STYLES[kind][3]
        self.font = tkfont.Font(family=T.FONT, size=size, weight=weight)
        self.h = height or (46 if kind == "primary" else 36)
        self.w = width or self.font.measure(text) + (56 if kind == "primary" else 32)
        super().__init__(parent, width=self.w, height=self.h, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.text, self.command, self.enabled, self.hover = text, command, True, False
        self._hover_amount = 0.0
        self._press_scale = 1.0
        self._anim_id = None
        self._pressed = False
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.draw()

    def _hover(self, h):
        self.hover = h
        self._animate()

    def _press(self, _event=None):
        self._pressed = self.enabled
        self._animate()

    def _release(self, event=None):
        was_pressed = self._pressed
        self._pressed = False
        self._animate()
        if was_pressed and self.enabled and self.command and event and 0 <= event.x <= self.w and 0 <= event.y <= self.h:
            self.command()

    def _animate(self):
        if not hasattr(self, "_spring"):
            self._spring = Spring(self, (self._hover_amount, self._press_scale), self._move, frequency=38)
        self._spring.to((float(self.hover and self.enabled), .955 if self._pressed else 1.0))

    def _move(self, value):
        self._hover_amount, self._press_scale = value
        self.draw()

    @retained
    def draw(self):
        self.delete("all")
        base, hi, fg, _ = self.STYLES[self.kind]
        if not self.enabled:
            fill, fg = (T.DISABLED if self.kind == "primary" else (T.PANEL2 if base else None)), T.DIM
        else:
            fill = _mix(base, hi, self._hover_amount) if base else (
                _mix(self.cget("bg"), hi, self._hover_amount) if self._hover_amount > 0.04 else None)
        if fill:
            scale = self._press_scale
            cx, cy = self.w / 2, self.h / 2
            half_w, half_h = (self.w - 1) * scale / 2, (self.h - 1) * scale / 2
            _rounded(self, cx - half_w, cy - half_h, cx + half_w, cy + half_h, 10 * scale,
                     fill=fill, outline=fill)
        self.create_text(self.w / 2, self.h / 2, text=self.text, fill=fg, font=self.font,
                         width=max(1, self.w * self._press_scale))
        self.configure(cursor="hand2" if self.enabled else "arrow")

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        self.draw()


class ProgressLine(AnimatedCanvas):
    """Thin progress line; supports widget["value"] = fraction like ttk.Progressbar."""

    def __init__(self, parent, bg=T.PANEL, height=4):
        super().__init__(parent, height=height, bg=bg, highlightthickness=0, bd=0)
        self.value = 0.0
        self._anim_id = None
        self.bind("<Configure>", lambda e: self.draw())

    @retained
    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), int(self["height"])
        self.create_rectangle(0, 0, w, h, fill=T.FIELD, outline="")
        if self.value > 0:
            end = max(2, w * min(1.0, self.value))
            self.create_rectangle(0, 0, end, h, fill=T.ACCENT, outline="")
            if self.value < 0.999 and end > 10:
                self.create_rectangle(max(0, end - 12), 0, end, h, fill=T.ACCENT_HI, outline="")

    def __setitem__(self, key, value):
        if key == "value":
            target = max(0.0, min(1.0, float(value)))
            if not hasattr(self, "_spring"):
                self._spring = Spring(self, (self.value,), self._move, frequency=23)
            self._spring.to((target,), immediate=target < self._spring.target[0])
        else:
            super().__setitem__(key, value)

    def _move(self, value):
        self.value = min(self._spring.target[0], max(0.0, value[0]))
        self.draw()


class NavTabs(tk.Frame):
    """Text tabs with an underline for the active page."""

    def __init__(self, parent, items, value, command, bg=T.BG, rtl=False):
        super().__init__(parent, bg=bg)
        self.labels, self.value, self.command = {}, value, command
        for key, text in (reversed(items) if rtl else items):
            cell = tk.Frame(self, bg=bg)
            cell.pack(side="left", padx=(0, 26))
            lab = tk.Label(cell, text=text, bg=bg, font=(T.FONT, 11, "bold"), cursor="hand2", pady=4)
            lab.pack()
            bar = tk.Frame(cell, height=3, bg=bg)
            bar.pack(fill="x")
            lab.bind("<Button-1>", lambda e, k=key: self.select(k))
            self.labels[key] = (lab, bar)
        self.select(value, notify=False)

    def select(self, key, notify=True):
        self.value = key
        for k, (lab, bar) in self.labels.items():
            lab.configure(fg=T.FG if k == key else T.MUTED)
            bar.configure(bg=T.ACCENT if k == key else self["bg"])
        if notify:
            self.command(key)


class PhoneView(tk.Canvas):
    """Phone mock-up that turns with the output orientation and shows the frame."""

    SCREEN = {"vertical": (198, 352), "horizontal": (352, 198)}

    def __init__(self, parent, size=(420, 420), bg=T.PANEL, on_click=None):
        super().__init__(parent, width=size[0], height=size[1], bg=bg, highlightthickness=0, bd=0)
        self.size, self.bg = size, bg
        self._photo = None
        if on_click:
            self.bind("<Button-1>", lambda e: on_click())
        self.show(None, "vertical", "")

    def show(self, image, orient, empty_text):
        """image: PIL image already composed to the screen aspect, or None."""
        self.delete("all")
        sw, sh = self.SCREEN[orient]
        bezel = 11
        cx, cy = self.size[0] / 2, self.size[1] / 2
        x1, y1 = cx - sw / 2 - bezel, cy - sh / 2 - bezel
        x2, y2 = cx + sw / 2 + bezel, cy + sh / 2 + bezel
        # side buttons
        if orient == "vertical":
            self.create_rectangle(x2, y1 + 70, x2 + 3, y1 + 120, fill=T.BORDER, outline="")
            self.create_rectangle(x1 - 3, y1 + 60, x1, y1 + 90, fill=T.BORDER, outline="")
        else:
            self.create_rectangle(x1 + 70, y1 - 3, x1 + 120, y1, fill=T.BORDER, outline="")
            self.create_rectangle(x1 + 60, y2, x1 + 90, y2 + 3, fill=T.BORDER, outline="")
        _rounded(self, x1, y1, x2, y2, 34, fill=T.PHONE, outline=T.BORDER, width=2)
        sx1, sy1 = cx - sw / 2, cy - sh / 2
        if image is not None and Image is not None:
            img = image.resize((sw, sh), Image.LANCZOS).convert("RGB")
            mask = Image.new("L", (sw, sh), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=24, fill=255)
            canvas = Image.new("RGB", (sw, sh), T.PHONE)
            canvas.paste(img, (0, 0), mask)
            self._photo = ImageTk.PhotoImage(canvas)
            self.create_image(sx1, sy1, image=self._photo, anchor="nw")
        else:
            _rounded(self, sx1, sy1, sx1 + sw, sy1 + sh, 24, fill=T.FIELD, outline=T.FIELD)
            self.create_text(cx, cy, text=empty_text, fill=T.MUTED, font=(T.FONT, 11), justify="center",
                             width=sw - 30)
            self.configure(cursor="hand2")
        # camera punch-hole
        if orient == "vertical":
            self.create_oval(cx - 5, sy1 + 9, cx + 5, sy1 + 19, fill="#000000", outline=T.BORDER)
        else:
            self.create_oval(sx1 + 9, cy - 5, sx1 + 19, cy + 5, fill="#000000", outline=T.BORDER)


def compose(frame, src_orient, out_orient, fill, screen):
    """Return how the frame will look in the output (PIL image of `screen` size)."""
    sw, sh = screen
    fw, fh = frame.size
    if src_orient != out_orient:
        if fill == "crop":
            s = max(sw / fw, sh / fh)
            img = frame.resize((max(1, int(fw * s)), max(1, int(fh * s))), Image.LANCZOS)
            left, top = (img.width - sw) // 2, (img.height - sh) // 2
            return img.crop((left, top, left + sw, top + sh))
        s = max(sw / fw, sh / fh)
        bg = frame.resize((max(1, int(fw * s)), max(1, int(fh * s))), Image.LANCZOS)
        left, top = (bg.width - sw) // 2, (bg.height - sh) // 2
        bg = bg.crop((left, top, left + sw, top + sh)).filter(ImageFilter.GaussianBlur(14))
        bg = Image.blend(bg, Image.new("RGB", bg.size, (0, 0, 0)), 0.25)
    else:
        bg = Image.new("RGB", (sw, sh), (0, 0, 0))
    s = min(sw / fw, sh / fh)
    fg = frame.resize((max(1, int(fw * s)), max(1, int(fh * s))), Image.LANCZOS)
    bg.paste(fg, ((sw - fg.width) // 2, (sh - fg.height) // 2))
    return bg
