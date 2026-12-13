"""Turn the simple choices (orientation / quality / frame rate) into a run plan.

The UI only asks three things. Everything else - whether to re-encode,
which AI step to use, whether to reframe - is decided here from the
source video, so the same logic is testable without the GUI.
"""

import os
import subprocess
from dataclasses import replace

from . import motionblur
from .color import needs_fix, probe_color
from .encode import NO_WINDOW, find_tool, probe

QUALITIES = ("original", "1080", "1440", "2160")
FRAME_RATES = ("original", "30", "60", "120")
ORIENTATIONS = ("vertical", "horizontal")
QUALITY_NAMES = {720: "720p", 1080: "1080p", 1440: "1440p", 2160: "4K"}
# Throughput measured on an RTX 5060 Ti (megapixels per second); used for a rough time estimate.
SPEED = {"real": 0.36, "anime": 6.7, "rife": 55.0, "encode": 400.0}


DELIVERY_MAX_SHORT = 2160
SHARPEN = 0.35         # CAS strength for "Sharpen for TikTok"
SHARPEN_SUPER = 0.5    # after a supersampled (AI 2K/4K -> 1080p) render


def ai_frame_rate(src, run):
    """Frame rate RIFE has to produce (None when RIFE is not used)."""
    src_fps = src["fps"] or 30.0
    blur = run.blur_settings()
    if blur:
        ifps, _, _ = motionblur.plan(src_fps, float(run.prep_fps), blur["interp"], blur["amount"])
        return ifps if src_fps < ifps * 0.9 else None
    return float(run.prep_fps) if run.prep_interpolation == "ai" else None


def estimate_seconds(src, run):
    """Rough processing time for the AI steps (None when there are none)."""
    rife_fps = ai_frame_rate(src, run)
    if not run.prepare or (run.prep_upscale == "off" and rife_fps is None):
        return None
    duration = src["duration"] or 0
    if run.trim_start or run.trim_end:
        duration = min(duration, run.trim_end or duration) - (run.trim_start or 0)
    frames_in = max(1.0, duration * (src["fps"] or 30))
    mp_in = src["width"] * src["height"] / 1e6
    short = max(1, src["short"])
    ai_short = run.prep_supersample or int(run.prep_resolution)
    mp_ai = mp_in * (ai_short / short) ** 2 if run.prep_upscale != "off" else mp_in
    mp_out = mp_in * (int(run.prep_resolution) / short) ** 2
    secs = duration * float(run.prep_fps) * mp_out / SPEED["encode"]
    if run.prep_upscale != "off":
        secs += frames_in * mp_in / SPEED[run.prep_upscale]
    if rife_fps:
        secs += duration * rife_fps * mp_ai / SPEED["rife"]
    return secs * 1.7 + 5  # frame I/O between the AI steps (measured: 4 s clip, 1080p -> 2K/60 took 94 s)


def quality_name(short):
    return QUALITY_NAMES.get(int(short), f"{int(short)}p")


def analyze(path):
    """Everything the planner needs to know about a source video."""
    info = probe(path)
    w, h = info.get("width") or 0, info.get("height") or 0
    out = {
        "path": path, "width": w, "height": h, "fps": info.get("fps") or 0.0,
        "duration": info.get("duration") or 0.0, "codec": None, "vfr": False,
        "orientation": "vertical" if h >= w else "horizontal",
        "short": min(w, h) if w and h else 0, "colour": probe_color(path),
    }
    # The app does not always ship ffprobe. MP4's sample tables still provide
    # reliable dimensions, duration and average FPS for the source-mode picker.
    if not (out["width"] and out["height"] and out["fps"] and out["duration"]):
        try:
            from .inspector import inspect
            parsed, _ = inspect(path)
            video = parsed.get("video") or {}
            if video:
                out["width"] = out["width"] or video.get("width") or 0
                out["height"] = out["height"] or video.get("height") or 0
                out["fps"] = out["fps"] or video.get("fps") or 0.0
                out["duration"] = out["duration"] or video.get("seconds") or 0.0
                out["codec"] = out["codec"] or video.get("codec")
                out["vfr"] = not video.get("cfr", True)
                if out["width"] and out["height"]:
                    out["orientation"] = "vertical" if out["height"] >= out["width"] else "horizontal"
                    out["short"] = min(out["width"], out["height"])
        except Exception:
            pass
    ffprobe = find_tool("ffprobe")
    if ffprobe:
        try:
            r = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=codec_name,r_frame_rate,avg_frame_rate", "-of", "csv=p=0", path],
                               capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
            codec, rfr, afr = (r.stdout.strip().splitlines() or [""])[0].split(",")[:3]
            out["codec"] = codec

            def rate(v):
                n, _, d = v.partition("/")
                return float(n) / float(d) if d and float(d) else 0.0
            a, b = rate(rfr), rate(afr)
            out["vfr"] = bool(a and b and abs(a - b) / a > 0.02)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
    return out


def make_plan(src, o):
    """Return (Options to run, list of (message key, params) describing the plan)."""
    if o.preserve_video:
        run = replace(o, prepare=False, fps_patch=False, ghost=False,
                      oqm_silent_tail=True, source_fps=None)
        return run, [("pl_oqm_preserve", {}), ("pl_oqm_limit", {})]
    if o.smooth_mobile:
        src_fps = src["fps"] or 30.0
        target_fps = _source_safe_fps(o.out_fps, src_fps)
        source_short = src["short"] or 1080
        target_resolution = _source_safe_resolution(o.out_quality, source_short)
        run = replace(
            o,
            prepare=True,
            prep_fps=target_fps,
            prep_resolution="keep" if target_resolution >= source_short else str(target_resolution),
            prep_interpolation="none",
            prep_crf=22,
            prep_encoder=o.prep_encoder,
            prep_enhance="off",
            prep_fit="none",
            prep_upscale="off",
            prep_sharpen=0.0,
            prep_supersample=None,
            fps_patch=False,
            ghost=False,
            oqm_silent_tail=True,
            source_fps=None,
        )
        fps_label = f"{target_fps:g}"
        size_label = f"up to {target_resolution}p" if source_short > int(target_resolution) else f"source size ({source_short}p)"
        steps = [("pl_smooth_encode", {"size": size_label}),
                 ("pl_smooth_fps", {"fps": fps_label}),
                 ("pl_oqm_preserve", {}), ("pl_smooth_note", {})]
        if source_short < 2160 or src_fps < 120:
            steps.append(("pl_source_limits", {}))
        if target_fps > 60:
            steps.append(("pl_warn_tiktok120", {}))
        return run, steps
    src_fps = src["fps"] or 30.0
    short = src["short"] or 1080
    orient = src["orientation"] if o.out_orientation not in ORIENTATIONS else o.out_orientation
    tgt_fps = _source_safe_fps(o.out_fps, src_fps)
    deliver = _source_safe_resolution(o.out_quality, short)
    supersample = None
    upscale = "off"

    reframe = orient != src["orientation"]
    blur = False
    more_frames = False
    fewer_frames = tgt_fps < src_fps - 0.5
    colour = o.prep_color == "auto" and needs_fix(src["colour"])
    hdr = o.prep_color == "auto" and src["colour"]["kind"] != "sdr"
    graded = any(abs(v - 1) > 1e-3 for v in o.grade())

    # Re-encode at the selected source-safe resolution and frame rate.
    prepare = True

    # Keep real CFR timing. The legacy mvhd/mdhd rewrite changes declared
    # duration while leaving frame samples intact, which can trigger slow or
    # inconsistent playback in some players and upload paths.
    sharpen = (SHARPEN_SUPER if supersample else SHARPEN) if o.sharpen else 0.0

    run = replace(
        o,
        prepare=prepare,
        prep_fps=tgt_fps,
        prep_resolution=str(deliver),
        prep_supersample=supersample,
        prep_sharpen=0.0,
        prep_interpolation="none",
        prep_upscale=upscale,
        prep_fit=o.fill_style if reframe else "none",
        prep_orient=orient,
        motion_blur=blur,
        prep_color=o.prep_color,
        fps_patch=False,
        source_fps=tgt_fps if prepare else None,
    )

    steps = [("pl_encode", {})]
    if short < 2160 or src_fps < 120:
        steps.append(("pl_source_limits", {}))
    if hdr:
        steps.append(("pl_hdr", {}))
    elif colour:
        steps.append(("pl_colour", {}))
    a = quality_name(short)
    if deliver > short + 2:
        steps.append(("pl_size_up", {"a": a, "b": quality_name(deliver)}))
    elif deliver < short - 2:
        steps.append(("pl_size_down", {"a": a, "b": quality_name(deliver)}))
    else:
        steps.append(("pl_size_same", {"a": a}))
    fa, fb = f"{src_fps:.0f}", f"{tgt_fps:g}"
    if blur:
        ifps, _, nframes = motionblur.plan(src_fps, tgt_fps, o.blur_interp, o.blur_amount)
        steps.append(("pl_blur", {"a": f"{o.blur_amount:g}", "i": f"{ifps:g}", "b": fb}))
    elif more_frames:
        steps.append(("pl_fps_dup", {"a": fa, "b": fb}))
    elif fewer_frames:
        steps.append(("pl_fps_down", {"a": fa, "b": fb}))
    else:
        steps.append(("pl_fps_same", {"a": fa}))
    if reframe:
        steps.append(("pl_reframe_" + o.fill_style, {"o": orient}))
    if sharpen:
        steps.append(("pl_sharpen", {}))
    if graded:
        s, c, b = o.grade()
        steps.append(("pl_grade_vals", {"s": f"{s:g}", "c": f"{c:g}", "b": f"{b:g}"}))
    if o.prep_enhance != "off":
        steps.append(("pl_enhance", {"e": o.prep_enhance}))
    if o.ghost:
        steps.append(("pl_ghost", {}))
    # warnings about choices that usually make TikTok output worse
    if reframe and o.fill_style == "blur" and src["orientation"] == "horizontal":
        steps.append(("pl_warn_small", {}))
    if any(abs(v - 1) > 0.1 for v in o.grade()):
        steps.append(("pl_warn_grade", {}))
    if blur and tgt_fps > 60:
        steps.append(("pl_warn_blur_hfr", {"b": fb}))
    if tgt_fps > 60:
        steps.append(("pl_warn_tiktok120", {}))
    if not blur and tgt_fps >= src_fps * 3.5:
        steps.append(("pl_warn_fps", {"a": fa, "b": fb}))
    steps.append(("pl_spec", {}))
    secs = estimate_seconds(src, run)
    if secs is not None:
        steps.append(("pl_time", {"m": max(1, round(secs / 60))}) if secs >= 60 else ("pl_time_short", {}))
    return run, steps


def _source_safe_fps(choice, source_fps):
    """Cap exports at 120 fps and never synthesize frames to reach the target."""
    source_fps = float(source_fps or 30.0)
    requested = source_fps if choice == "original" else float(choice)
    return min(requested, source_fps, 120.0)


def _source_safe_resolution(choice, source_short):
    """Cap the short-side target at the source size; this planner never upscales."""
    source_short = int(source_short or 1080)
    requested = source_short if choice == "original" else int(choice)
    return min(source_short, requested, DELIVERY_MAX_SHORT)
