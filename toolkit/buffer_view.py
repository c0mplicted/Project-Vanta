"""An on-demand view of the source and its most recent local export."""

import math
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from . import theme as T
from .buffer_map import LINK_SPEEDS, measure


def timestamp(second):
    return f"{second // 60}:{second % 60:02d}"


class BufferView:
    def __init__(self, app, source, output):
        self.t = app.t
        self.window = app.dialog(self.t("buffer_map"))
        self.window.minsize(540, 390)
        self.maps = {}
        self.pending = queue.Queue()
        self.closed = threading.Event()
        self.window.bind("<Destroy>", self._destroyed)
        self.speed = tk.IntVar(self.window, 20)
        body = tk.Frame(self.window, bg=T.PANEL, padx=20, pady=18)
        body.pack(fill="both", expand=True)
        heading = tk.Frame(body, bg=T.PANEL)
        heading.pack(fill="x")
        app.label(heading, self.t("buffer_map"), 17, bold=True).pack(side=app.side)
        self.compare = ttk.Button(heading, text=self.t("map_compare"), command=self.choose_export)
        self.compare.pack(side=app.far)
        app.label(body, os.path.basename(source), 10, T.MUTED, wraplength=490).pack(anchor=app.anchor)
        controls = tk.Frame(body, bg=T.PANEL)
        controls.pack(fill="x", pady=(14, 8))
        app.label(controls, self.t("map_link"), 10).pack(side=app.side)
        for speed in LINK_SPEEDS:
            ttk.Radiobutton(controls, text=str(speed), value=speed, variable=self.speed,
                            command=self.draw).pack(side=app.side, padx=5)
        self.chart = tk.Canvas(body, width=510, height=135, bg=T.FIELD, highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", lambda _: self.draw())
        self.chart.bind("<Motion>", self.hover)
        self.chart.bind("<Leave>", lambda _: self.reset_cursor())
        self.readout = app.label(body, self.t("map_hover"), 9, T.MUTED)
        self.readout.pack(anchor=app.anchor, pady=(4, 8))

        paths = [("map_source", source, T.ACCENT), ("map_export", output, "#81b9ff")]
        self.rows = {}
        for key, path, colour in paths:
            label = app.label(body, self.t(key) + "  ·  …", 10, colour, wraplength=510)
            label.pack(anchor=app.anchor, pady=2)
            self.rows[key] = (label, colour)
            if not path:
                label.configure(text=self.t("map_choose_hint"), fg=T.DIM)
        self.output_name = os.path.basename(output) if output else ""
        app.label(body, self.t("map_scope"), 9, T.MUTED, wraplength=510).pack(
            anchor=app.anchor, pady=(10, 0))

        self.load([(key, path) for key, path, _ in paths if path])

    def choose_export(self):
        path = filedialog.askopenfilename(parent=self.window, title=self.t("map_compare"),
                                          filetypes=[("MP4 / MOV", "*.mp4 *.mov *.m4v")])
        if path:
            self.maps.pop("map_export", None)
            self.output_name = os.path.basename(path)
            self.rows["map_export"][0].configure(text=self.output_name + "  ·  …")
            self.chart.delete("all")
            self.draw()
            self.load([("map_export", path)])

    def load(self, paths):
        self.compare.state(["disabled"])
        def read():
            for key, path in paths:
                if self.closed.is_set():
                    return
                try:
                    result = measure(path, cancel=self.closed.is_set)
                    self.pending.put((key, result, None))
                except Exception as exc:
                    self.pending.put((key, None, str(exc)))

        self.remaining = len(paths)
        threading.Thread(target=read, daemon=True).start()
        self.window.after(25, self.collect)

    def _destroyed(self, event):
        if event.widget == self.window:
            self.closed.set()

    def collect(self):
        while self.remaining:
            try:
                key, result, error = self.pending.get_nowait()
            except queue.Empty:
                self.window.after(75, self.collect)
                return
            self.remaining -= 1
            if result:
                self.maps[key] = result
                self.draw()
            else:
                self.rows[key][0].configure(text=f"{self.t(key)}  ·  {error}", fg=T.WARN)
        self.compare.state(["!disabled"])

    def draw(self):
        if not self.maps:
            return
        chart = self.chart
        chart.delete("all")
        speed = self.speed.get()
        width, height = max(10, chart.winfo_width()), max(30, chart.winfo_height())
        longest = max(len(m.rates) for m in self.maps.values())
        ceiling = 1.1 * max(speed, *(m.rates[m.peak_second] for m in self.maps.values()))
        def y(rate):
            return height - 8 - (height - 18) * rate / ceiling
        chart.create_line(0, y(speed), width, y(speed), fill=T.DIM, dash=(4, 3))
        stride = max(1, math.ceil(longest / max(1, width // 3)))
        for key, m in self.maps.items():
            label, colour = self.rows[key]
            name = self.t(key) if key == "map_source" else self.output_name
            label.configure(fg=colour, text=self.t("map_stats", name=name, avg=m.average,
                                        peak=m.rates[m.peak_second], at=timestamp(m.peak_second),
                                        lead=m.lead[speed]))
            points = []
            for start in range(0, len(m.rates), stride):
                stop = min(start + stride, len(m.rates))
                level = y(max(m.rates[start:stop]))
                points.extend((width * start / longest, level, width * stop / longest, level))
            chart.create_line(*points, fill=colour, width=2,
                              dash=(5, 2) if key == "map_export" else ())

    def hover(self, event):
        if not self.maps:
            return
        width = max(1, self.chart.winfo_width())
        longest = max(len(m.rates) for m in self.maps.values())
        second = min(longest - 1, max(0, int(event.x * longest / width)))
        self.chart.delete("cursor")
        self.chart.create_line(event.x, 0, event.x, self.chart.winfo_height(),
                               fill=T.MUTED, tags="cursor")
        values = [f"{self.t(key)} {m.rates[second]:.1f} Mbps"
                  for key, m in self.maps.items() if second < len(m.rates)]
        self.readout.configure(text="   ·   ".join([timestamp(second)] + values))

    def reset_cursor(self):
        self.chart.delete("cursor")
        self.readout.configure(text=self.t("map_hover"))
