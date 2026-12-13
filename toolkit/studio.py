"""Qt Quick desktop interface for the existing Vanta processing pipeline."""

import os
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict, replace
from pathlib import Path

from PySide6.QtCore import QObject, Property, Signal, Slot, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication, QFileDialog

from . import linkcheck
from .preferences import Preferences

from .encode import parse_time
from .gui import load_settings, save_settings, thumbnail, downloads_dir
from .inspector import inspect
from .pipeline import run
from .plan import analyze, make_plan
from .preview import make_preview


class Studio(QObject):
    changed = Signal()
    patchRequested = Signal(int)
    result = Signal(str, object)

    def __init__(self, files=()):
        super().__init__()
        self.options = load_settings()
        self.files = []
        self.selected = -1
        self.busy = False
        self.cancelled = threading.Event()
        self.progress = 0.0
        self.status = "Ready"
        self.phase = "Ready"
        self.log = []
        self.history = []
        self.masters = []
        self.outputs = {}
        self.last_output = ""
        self.check_info = None
        self.check_text = ""
        self.job = 0
        self.metrics = {}
        self.started = None
        self.cache = tempfile.TemporaryDirectory(prefix="vanta_studio_")
        self.result.connect(self.receive, Qt.ConnectionType.QueuedConnection)
        self.initial = files
        self.refresh_cli()

    @Slot()
    def refresh_cli(self):
        from .adaptive import locate
        self.cli=locate(self.options.handbrake)
        self.changed.emit()

    @Slot()
    def choose_cli(self):
        path,_=QFileDialog.getOpenFileName(None,"Locate HandBrakeCLI","","HandBrakeCLI (HandBrakeCLI.exe)")
        if path:
            self.option("handbrake",path)

    @Slot()
    def cli_download(self):
        QDesktopServices.openUrl(QUrl("https://handbrake.fr/downloads2.php"))


    @Slot()
    def classic(self):
        save_settings(self.options)
        script = str(Path(__file__).resolve().parent.parent / "Vanta.pyw")
        subprocess.Popen([sys.executable, script, "--classic"], creationflags=0x08000000 if sys.platform == "win32" else 0)

    @Property("QVariantMap", notify=changed)
    def state(self):
        mode = "preserve" if self.options.preserve_video else "smooth" if self.options.smooth_mobile else "standard"
        selected = self.files[self.selected] if 0 <= self.selected < len(self.files) else {}
        return dict(metrics=self.metrics.copy(), cli=self.cli, files=self.files, selected=self.selected, clip=selected, mode=mode,
                    options=asdict(self.options), busy=self.busy, progress=self.progress,
                    status=self.status, phase=self.phase, log="\n".join(self.log[-500:]), output=self.last_output,
                    checkText=self.check_text, history=list(self.history))

    def message(self, text):
        self.log.append(str(text))
        self.changed.emit()

    @Slot(str, object)
    def receive(self, kind, data):
        if kind == "analyzed":
            path, source, image, error = data
            for item in self.files:
                if item["path"] == path:
                    item.update(source=source or {}, image=image, error=error,
                                details=(f"{source['width']} × {source['height']}  ·  {source['fps']:g} fps"
                                         if source else error))
        elif kind == "metrics":
            if "stage" in data:
                self.status=data["stage"]+"  ·  "+str(data.get("item",""))
                if data["stage"]=="Analyzing source":
                    self.metrics={}
            self.metrics.update(data)
            if self.cancelled.is_set():
                self.status="Cancelling…"
        elif kind == "progress":
            token, value = data
            if token == self.job:
                self.progress = max(self.progress, min(.999, value))
        elif kind == "log":
            self.log.append(str(data))
            if len(self.log)>1000:
                del self.log[:-500]
        elif kind == "status":
            self.status = data
        elif kind == "export":
            source, output, mode, details = data
            self.history.insert(0, dict(path=output, name=os.path.basename(output),
                                        mode=mode, details=details, stamp=time.strftime("%H:%M")))
            self.outputs[source] = output
            self.last_output = output
        elif kind == "done":
            self.busy = False
            self.status, success = data
            if self.started:
                self.metrics.update(seconds=int(time.monotonic()-self.started),speed="",remaining=0)
                self.started=None
            self.phase = ("Completed" if success else "Cancelled" if self.cancelled.is_set()
                          else "Ready" if self.status in ("Preview ready","Link checked") else "Error")
            if success:
                self.progress = 1.0
        elif kind == "preview":
            QDesktopServices.openUrl(QUrl.fromLocalFile(data))
        elif kind == "check":
            self.check_info, self.check_text = data
        elif kind == "choose":
            self.masters = data
            self.patchRequested.emit(len(data))
        self.changed.emit()

    @Slot()
    def initialize(self):
        self.add_paths(self.initial)

    @Slot()
    def browse(self):
        if not self.busy:
            paths, _ = QFileDialog.getOpenFileNames(None, "Import videos", "",
                                                    "Video (*.mp4 *.mov *.m4v *.mkv *.webm *.avi)")
            self.add_paths(paths)

    @Slot("QVariantList")
    def drop(self, urls):
        self.add_paths([(url if isinstance(url, QUrl) else QUrl(str(url))).toLocalFile() for url in urls])

    def add_paths(self, paths):
        if self.busy:
            return
        for raw in paths:
            path = os.path.abspath(raw)
            if not os.path.isfile(path) or any(item["path"] == path for item in self.files):
                continue
            self.files.append(dict(path=path, name=os.path.basename(path), details="Reading video…",
                                   source={}, image="", error=""))
            self.select(len(self.files) - 1)
            threading.Thread(target=self.read_clip, args=(path,), daemon=True).start()
        self.changed.emit()

    def read_clip(self, path):
        try:
            source = analyze(path)
            picture = thumbnail(path, source)
            image = ""
            if picture is not None:
                dest = os.path.join(self.cache.name, f"{time.time_ns()}.png")
                picture.save(dest)
                image = QUrl.fromLocalFile(dest).toString()
            self.result.emit("analyzed", (path, source, image, ""))
        except Exception as exc:
            self.result.emit("analyzed", (path, None, "", str(exc)))

    @Slot(int)
    def select(self, index):
        if self.busy or not 0 <= index < len(self.files):
            return
        self.selected = index
        self.options.out_quality = "original"
        self.options.out_fps = "original"
        if self.phase != "Processing":
            self.phase = self.status = "Ready"
            self.progress = 0.0
        self.changed.emit()

    @Slot(int)
    def remove(self, index):
        if self.busy or not 0 <= index < len(self.files):
            return
        self.files.pop(index)
        self.selected = min(self.selected, len(self.files) - 1)
        if self.phase != "Processing":
            self.phase = self.status = "Ready"
            self.progress = 0.0
        self.changed.emit()

    @Slot()
    def clear(self):
        if not self.busy:
            self.phase = self.status = "Ready"
            self.progress = 0.0
            self.files.clear()
            self.selected = -1
            self.changed.emit()

    @Slot(str, "QVariant")
    def option(self, key, value):
        if self.busy:
            return
        self.phase = self.status = "Ready"
        self.progress = 0.0
        if key == "mode":
            self.options.preserve_video = value == "preserve"
            self.options.smooth_mobile = value == "smooth"
        elif key in ("out_quality", "out_fps", "out_orientation", "prep_color", "prep_encoder"):
            setattr(self.options, key, str(value))
        elif key=="handbrake":
            self.options.handbrake=str(value)
            self.refresh_cli()
        elif key in ("fast_4k", "sharpen","adaptive","preserve_hb","smooth_hb"):
            setattr(self.options, key, bool(value))
        save_settings(self.options)
        self.changed.emit()

    @Slot(str, str, result=bool)
    def trim(self, start, end):
        try:
            a, b = parse_time(start), parse_time(end)
            if a is not None and b is not None and b <= a:
                raise ValueError("Trim end must be after trim start.")
            if (a,b) != (self.options.trim_start,self.options.trim_end) or self.phase == "Error":
                self.phase = self.status = "Ready"
                self.progress = 0.0
            self.options.trim_start, self.options.trim_end = a, b
            save_settings(self.options)
            self.changed.emit()
            return True
        except Exception as exc:
            self.phase = "Error"
            self.status = str(exc)
            self.changed.emit()
            return False

    @Slot()
    def folder(self):
        if not self.busy:
            folder = QFileDialog.getExistingDirectory(None, "Export folder")
            if folder:
                self.options.out_dir = folder
                save_settings(self.options)
                self.changed.emit()

    @Slot()
    def source_folder(self):
        if not self.busy:
            self.options.out_dir = None
            save_settings(self.options)
            self.changed.emit()

    def start_job(self, target, *args):
        if self.busy:
            return
        self.metrics={}
        self.started=time.monotonic() if target==self.export_work else None
        self.job += 1
        self.busy = True
        self.progress = 0.0
        self.phase = "Processing"
        self.status = "Processing…"
        self.cancelled.clear()
        self.changed.emit()
        threading.Thread(target=target, args=(self.job, *args), daemon=True).start()

    @Slot(str, int)
    def upscale(self, model, target):
        if self.busy or not self.files or model not in ("anime","real") or target not in (1080,1440,2160):
            return
        self.masters = []
        choices = replace(self.options, preserve_video=False, smooth_mobile=True,
                          smooth_hb=False, adaptive=False, trim_start=None, trim_end=None,
                          out_fps="original", suffix=".upscaled",
                          extra={"ai":model,"target":target})
        self.start_job(self.export_work, [(f["path"],f["source"]) for f in self.files], choices)

    @Slot()
    def export(self):
        if not self.files:
            self.browse()
        elif not self.busy and all(item["source"] for item in self.files):
            save_settings(self.options)
            self.start_job(self.export_work, [(item["path"], item["source"]) for item in self.files],
                           replace(self.options))

    def export_work(self, token, files, options):
        masters = []
        successes, errors = 0, []
        for index, (path, source) in enumerate(files):
            if self.cancelled.is_set():
                break
            def report(**data):
                self.result.emit("metrics",dict(data,item=f"{index+1}/{len(files)}",
                    seconds=int(time.monotonic()-self.started)))
            report(stage="Analyzing source")
            try:
                planned, _ = make_plan(source or analyze(path), options)
                if options.extra.get("ai"):
                    target = options.extra["target"]
                    if not source["short"] or target <= source["short"]:
                        raise ValueError("Choose a resolution above the source.")
                    if not source["fps"] or source["fps"] > 120 or source.get("vfr"):
                        raise ValueError("AI Upscale requires steady frame timing up to 120 fps.")
                    planned=replace(planned,prep_resolution=str(target),prep_upscale=options.extra["ai"],
                                    prep_fps=source["fps"], oqm_silent_tail=False,
                                    smooth_mobile=False, prep_crf=16)
                output = run(path, planned, report=report, log=lambda m: self.result.emit("log", m),
                             progress=lambda value, i=index: self.result.emit(
                                 "progress", (token, (i + value) / len(files))),
                             cancel=self.cancelled.is_set)
                mode = "AI master" if options.extra.get("ai") else (
                    "Preserve Quality" if options.preserve_video else "Smooth Mobile" if options.smooth_mobile else "Standard")
                if mode == "AI master":
                    masters.append(output)
                try:
                    meta = inspect(output)[0]
                    v = meta["video"]
                    details = f"{v['width']} x {v['height']}    ·    {v['fps']:.2f} fps    ·    {meta['size']/1e6:.1f} MB"
                except Exception:
                    details = "Details unavailable"
                self.result.emit("export", (path, output, mode, details))
                successes += 1
            except Exception as exc:
                errors.append(str(exc))
                self.result.emit("log", f"{os.path.basename(path)}: {exc}")
        if self.cancelled.is_set():
            text = "Export cancelled"
        elif errors:
            text = f"Saved {successes} of {len(files)} · " + errors[0]
        else:
            text = "Upscale complete" if masters else "Export complete"
        self.result.emit("done", (text, successes == len(files)))
        if masters and not self.cancelled.is_set():
            self.result.emit("choose", masters)

    @Slot(int, str)
    def history_action(self, index, action):
        if not 0 <= index < len(self.history):
            return
        row = self.history[index]
        path = Path(row["path"])
        if not path.is_file():
            self.message("File moved or deleted.")
            return
        if action == "patch" and not self.busy and row["mode"] == "AI master":
            self.masters = [str(path)]
            self.patchRequested.emit(1)
        elif action in ("play", "folder"):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path if action == "play" else path.parent)))

    @Slot(str)
    def patch(self, mode):
        if self.busy or not self.masters or mode not in ("preserve","smooth","standard"):
            return
        choices = replace(self.options, preserve_video=mode=="preserve", smooth_mobile=mode=="smooth",
                          trim_start=None, trim_end=None, extra={"from_master":True}, prep_upscale="off",
                          suffix="."+mode+".vanta")
        if mode != "standard":
            choices = replace(choices, out_quality="original", out_fps="original")
        self.start_job(self.export_work, [(path,None) for path in self.masters], choices)

    @Slot()
    def cancel(self):
        self.cancelled.set()
        self.status = "Cancelling…"
        self.changed.emit()

    @Slot()
    def preview(self):
        if 0 <= self.selected < len(self.files):
            item = self.files[self.selected]
            if item["source"]:
                self.start_job(self.preview_work, item["path"], item["source"], replace(self.options))

    def preview_work(self, token, path, source, options):
        try:
            planned, _ = make_plan(source, options)
            if planned.prepare:
                output = make_preview(path, planned, log=lambda m: self.result.emit("log", m),
                                      progress=lambda f: self.result.emit("progress", (token, f)),
                                      cancel=self.cancelled.is_set)
            else:
                output = path
            self.result.emit("preview", output)
            self.result.emit("done", ("Preview ready", False))
        except Exception as exc:
            self.result.emit("done", (str(exc), False))

    @Slot()
    def inspect_clip(self):
        if 0 <= self.selected < len(self.files):
            try:
                self.message("\n".join(inspect(self.files[self.selected]["path"])[1]))
            except Exception as exc:
                self.message(exc)

    @Slot()
    def plan(self):
        if 0 <= self.selected < len(self.files):
            source = self.files[self.selected]["source"]
            if source:
                from .i18n import Translator
                if self.options.preserve_video and self.options.preserve_hb:
                    self.message("HandBrake checks compatibility first. Eligible non-H.264 SDR video is converted before the patch.")
                if self.options.preserve_video or self.options.smooth_mobile:
                    self.message("Story-compatible export repairs AAC audio, keeps one audio track, and copies the encoded video without changing its frames.")
                t = Translator(self.options.language)
                self.message("\n".join(t(k, **kw) for k, kw in make_plan(source, self.options)[1]))

    @Slot()
    def open_output(self):
        if self.last_output:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self.last_output)))

    @Slot()
    def upload(self):
        if self.last_output:
            QDesktopServices.openUrl(QUrl("https://www.tiktok.com/tiktokstudio/upload"))
            self.open_output()

    @Slot(str, bool)
    def check(self, url, download):
        if url.strip():
            if self.busy: return
            self.check_text = "Reading TikTok link…"
            self.start_job(self.check_work, url, download)

    def check_work(self, token, url, download):
        try:
            info, session = linkcheck.check(url)
            streams = info["streams"]
            if not streams:
                raise ValueError("No playable streams returned.")
            lines = [f"@{info['author']}   ·   {info['title']}", f"Source  ·  {info['source']}"]
            for stream in streams:
                fields = [stream["name"]]
                if stream["width"] and stream["height"]:
                    fields.append(f"{stream['width']} x {stream['height']}")
                if stream["fps"]:
                    fields.append(f"{stream['fps']} fps")
                if stream["mbps"]:
                    fields.append(f"{stream['mbps']:.2f} Mbps")
                if stream["codec"] != "?":
                    fields.append(stream["codec"])
                lines.append("    ·    ".join(fields))
            best = streams[0]
            if download or best["codec"]=="?" or not all(best[k] for k in ("width","height","fps","mbps")):
                self.result.emit("check", (info, "\n".join(lines)+"\n\nReading video data…"))
                with tempfile.TemporaryDirectory() as tmp:
                    dest = os.path.join(tmp, "stream.mp4")
                    try:
                        linkcheck.download(info, session, dest,
                                           progress=lambda f: self.result.emit("progress", (token, f)),
                                           cancel=self.cancelled.is_set)
                        meta, report = inspect(dest)
                        if not meta["video"]:
                            raise ValueError("No video track found.")
                        lines += ["", "Measured stream  ·  "+best["name"]] + report[1:]
                        if download:
                            import shutil
                            saved = os.path.join(downloads_dir(), f"tiktok_{time.time_ns()}.mp4")
                            shutil.move(dest, saved)
                            lines.append("Saved to " + saved)
                    except Exception as exc:
                        lines.append("Stream inspection unavailable  ·  "+str(exc))
                        self.result.emit("check", (info, "\n".join(lines)))
                        self.result.emit("done", ("Check cancelled" if self.cancelled.is_set() else "Partial results", False))
                        return
            self.result.emit("check", (info, "\n".join(lines)))
            self.result.emit("done", ("Link checked", False))
        except Exception as exc:
            self.result.emit("check", (None, str(exc)))
            self.result.emit("done", ("Link check failed", False))

def run_gui(files=()):
    application = QApplication.instance() or QApplication([])
    preferences = Preferences()
    if not preferences.data["gpu"]:
        from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
        QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
    application.setApplicationName("Vanta")
    from PySide6.QtQuickControls2 import QQuickStyle
    QQuickStyle.setStyle("Basic")
    root = Path(__file__).resolve().parent
    application.setWindowIcon(QIcon(str(root.parent / "Vanta.ico")))
    backend = Studio(files)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("vanta", backend)
    engine.rootContext().setContextProperty("prefs", preferences)
    engine.load(QUrl.fromLocalFile(str(root / "Studio.qml")))
    if not engine.rootObjects():
        raise RuntimeError("Vanta's Qt Quick interface could not load.")
    preferences.attach(engine.rootObjects()[0])
    application.aboutToQuit.connect(preferences.finish)
    application.aboutToQuit.connect(lambda: (backend.cancelled.set(), save_settings(backend.options)))
    application.exec()
