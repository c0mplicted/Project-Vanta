"""Run a standard encode, legacy experiment, ghost frames, or OQM passthrough."""

import os
import shutil
import tempfile
from dataclasses import dataclass, field, replace

from .encode import prepare, probe
from .fps_patch import patch_fps
from .ghost import DEFAULT_COMMENT, ghost_frames
from .mp4 import Mp4Error


@dataclass
class Options:
    # step 1: FFmpeg prepare
    prepare: bool = False
    prep_fps: float = 60
    prep_resolution: str = "1080"
    prep_interpolation: str = "none"
    prep_crf: int = 16
    prep_encoder: str = "auto"
    prep_enhance: str = "off"
    prep_fit: str = "none"
    prep_color: str = "auto"
    prep_upscale: str = "off"
    prep_orient: str = "vertical"   # frame shape when prep_fit reframes
    prep_supersample: int = None    # AI renders at this short side, delivered at prep_resolution
    prep_sharpen: float = 0.0       # CAS strength after the final scaling
    trim_start: float = None
    trim_end: float = None
    # step 2: FPS patch
    fps_patch: bool = False
    fps_mode: str = "method"
    source_fps: float = None  # None = auto-detect
    target_fps: float = 30
    include_audio: bool = True
    # step 3: ghost frames
    ghost: bool = False
    ghost_multiplier: int = 10
    ghost_comment: str = DEFAULT_COMMENT
    # output
    out_dir: str = None
    suffix: str = ".vanta"
    language: str = "en"
    # simple UI choices (turned into the prep_* fields by plan.make_plan)
    out_orientation: str = "auto"
    out_quality: str = "original"
    out_fps: str = "original"
    tiktok_trick: bool = False
    preserve_video: bool = True
    smooth_mobile: bool = False
    adaptive: bool = False
    preserve_hb: bool = False
    smooth_hb: bool = False
    handbrake: str = ""
    oqm_silent_tail: bool = False
    fill_style: str = "blur"
    frames_method: str = "none"
    upscale_model: str = "off"
    sharpen: bool = True            # "Sharpen for TikTok"
    # motion blur (f0e/blur style) and colour grade
    motion_blur: bool = False
    blur_amount: float = 1.0
    blur_interp: str = "600"        # interpolated fps, or a multiplier of the input fps like "5x"
    blur_weighting: str = "equal"
    saturation: float = 1.0
    contrast: float = 1.0
    brightness: float = 1.0
    extra: dict = field(default_factory=dict)
    fast_4k: bool = True

    def grade(self):
        return (self.saturation, self.contrast, self.brightness)

    def blur_settings(self):
        if not self.motion_blur or self.blur_amount <= 0:
            return None
        return {"amount": self.blur_amount, "interp": self.blur_interp, "weighting": self.blur_weighting}

    def any_step(self):
        return self.prepare or self.fps_patch or self.ghost or self.oqm_silent_tail

    def validate(self):
        if (self.trim_start or self.trim_end) and not self.prepare:
            raise Mp4Error("Trimming needs Step 1 (Prepare) to be enabled.")
        if self.trim_start and self.trim_end and self.trim_end <= self.trim_start:
            raise Mp4Error("Trim end must be after trim start.")


def fallback_folder():
    """A folder Controlled folder access does not protect (the user profile root)."""
    d = os.path.join(os.path.expanduser("~"), "TikTok Toolkit Exports")
    os.makedirs(d, exist_ok=True)
    return d


def output_path(in_file, opts):
    root, _ = os.path.splitext(os.path.basename(in_file))
    folder = opts.out_dir or os.path.dirname(os.path.abspath(in_file))
    candidate = os.path.join(folder, f"{root}{opts.suffix}.mp4")
    n = 2
    while os.path.exists(candidate):
        candidate = os.path.join(folder, f"{root}{opts.suffix} ({n}).mp4")
        n += 1
    return candidate


def run(in_file, opts, log=print, progress=None, cancel=None, out_file=None, report=None):
    """Process one file. Returns the output path."""
    if not opts.any_step():
        raise Mp4Error("Select at least one step.")
    opts.validate()
    if not os.path.isfile(in_file):
        raise Mp4Error(f"File not found: {in_file}")
    out_file = out_file or output_path(in_file, opts)
    if os.path.exists(out_file):
        raise Mp4Error("Choose an unused output filename.")
    report=report or (lambda **kw:None)
    opts=replace(opts)
    timing=movie=None
    if opts.prepare and opts.smooth_mobile and opts.adaptive:
        from .adaptive import analyze
        report(stage="Analyzing source")
        timing,movie=analyze(in_file,opts,log)
        if timing=="variable" and opts.prep_encoder!="cpu":
            log("Variable cadence: using x264 for timestamp passthrough.")
            opts.prep_encoder="cpu"
    if not opts.prepare or opts.prep_color == "off":
        from .color import probe_color
        if probe_color(in_file)["kind"] != "sdr":
            log("WARNING: this is an HDR video - without Step 1 + Colour fix it will look washed out on TikTok.")
    # Prepare once at the final upload settings, then apply the timing patch.
    patch = opts.oqm_silent_tail or (opts.prepare and not opts.extra.get("ai"))
    steps = [s for s, on in (("prepare", opts.prepare), ("fps", opts.fps_patch),
                             ("ghost", opts.ghost), ("oqm", patch)) if on]
    tmp = tempfile.mkdtemp(prefix="tiktok_toolkit_")
    try:
        current = in_file
        preserve_count=None
        if opts.preserve_hb and opts.preserve_video and not opts.prepare and opts.oqm_silent_tail:
            from .adaptive import preserve_input
            report(stage="Checking Preserve compatibility")
            current,preserve_count=preserve_input(in_file,tmp,opts,log,progress,cancel,report)
        for i, step in enumerate(steps):
            if cancel and cancel():
                raise Mp4Error("Cancelled.")
            nxt = os.path.join(tmp, f"step{i}_{step}.mp4")
            def sub_progress(frac, i=i):
                if progress:
                    if opts.extra.get("ai") and opts.prepare and len(steps) > 1:
                        progress(.95 * frac if i == 0 else .95 + .05 * (i - 1 + frac) / (len(steps) - 1))
                        return
                    progress(.75+.25*frac if preserve_count else (i + frac) / len(steps))
            if step == "prepare":
                if movie:
                    log("Using FFmpeg timestamp normalization in the Smooth encode.")
                smaller = None
                if opts.smooth_mobile and opts.smooth_hb:
                    from .adaptive import smooth_input
                    smaller = smooth_input(current, tmp, opts, timing, log, sub_progress, cancel, report)
                if smaller:
                    nxt = smaller
                    lines = ["HandBrake produced a smaller verified H.264 file. Applying the selected patch."]
                else:
                    lines = prepare(
                        current, nxt, progress=sub_progress, cancel=cancel, log=log,
                        fps=opts.prep_fps, resolution=opts.prep_resolution,
                        interpolation=opts.prep_interpolation, crf=opts.prep_crf,
                        encoder=opts.prep_encoder, enhance=opts.prep_enhance, fit=opts.prep_fit,
                        color=opts.prep_color, upscale=opts.prep_upscale if opts.extra.get("ai") else "off", orient=opts.prep_orient,
                        sharpen=opts.prep_sharpen, grade=opts.grade(), supersample=opts.prep_supersample,
                        motion_blur=opts.blur_settings(),
                        work_dir=tmp,
                        smooth=opts.smooth_mobile,
                        keep_frames=bool(opts.extra.get('ai') or opts.extra.get('from_master')),
                        fast_4k=opts.fast_4k, timing=timing, report=report,
                        start=opts.trim_start if opts.smooth_mobile else None,
                        end=opts.trim_end if opts.smooth_mobile else None,
                    )
                if opts.smooth_mobile and opts.oqm_silent_tail and not opts.extra.get("ai"):
                    from .smooth_quality import prefer_source
                    if prefer_source(current,nxt,opts,timing):
                        lines.append("Smooth candidate was larger. Keeping the compatible source for patching.")
                        nxt=current
            elif step == "fps":
                src_fps = opts.source_fps
                if src_fps is None and opts.prepare:
                    src_fps = opts.prep_fps
                lines = patch_fps(current, nxt, src_fps, opts.target_fps, opts.fps_mode, opts.include_audio)
            elif step == "oqm":
                report(stage="Finalizing",speed="")
                from .eclipse_v2 import apply as apply_v2
                lines = apply_v2(current, nxt, log, sub_progress, cancel)
            else:
                lines = ghost_frames(current, nxt, opts.ghost_multiplier, opts.ghost_comment)
            for line in lines:
                log(line)
            current = nxt
            if progress:
                sub_progress(1) if opts.extra.get("ai") else progress((i + 1) / len(steps))
        if cancel and cancel():
            raise Mp4Error("Cancelled.")
        report(stage="Verifying output",size=os.path.getsize(current),speed="")
        if preserve_count:
            from .mp4 import Mp4File
            final=Mp4File(current)
            if not final.faststart or not final.audio or not final.video or final.video.sample_count!=preserve_count:
                raise Mp4Error("Preserve output failed track or frame verification.")
        if opts.prepare and opts.smooth_mobile:
            from .mp4 import Mp4File
            result=Mp4File(current)
            if not result.faststart or not result.video or not result.audio or not result.video.sample_count:
                raise Mp4Error("Smooth output failed track or Fast Start verification.")
            if movie and not opts.trim_start and not opts.trim_end and result.video.sample_count!=movie.video.sample_count:
                raise Mp4Error("Unexpected frame count after cadence normalization.")
        if os.path.exists(out_file):
            raise Mp4Error("Output filename already in use.")
        try:
            shutil.move(current, out_file)
        except (PermissionError, FileNotFoundError):
            # Windows "Controlled folder access" blocks unknown apps from writing to
            # Videos / Documents / Desktop. Save to a folder it does not protect instead.
            blocked = os.path.dirname(out_file)
            fallback_dir = fallback_folder()
            out_file = output_path(in_file, replace(opts, out_dir=fallback_dir))
            try:
                shutil.move(current, out_file)
            except OSError as e:
                raise Mp4Error(f"Windows blocked saving to {blocked} and to {fallback_dir} ({e}).")
            log(f"NOTE: Windows (Controlled folder access) blocked saving to {blocked} - "
                f"saved to {fallback_dir} instead. To save next to your videos, allow 'TikTok Quality Toolkit' in "
                "Windows Security > Virus & threat protection > Ransomware protection.")
        return out_file
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
