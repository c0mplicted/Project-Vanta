"""Preserve compatibility and Smooth cadence analysis. Never normalize intentional variable timing."""
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path

from .mp4 import Mp4Error, Mp4File, find
from .encode import NO_WINDOW, find_tool

RATES = (24,25,30,48,50,60,120,24000/1001,30000/1001,60000/1001,120000/1001)

def locate(manual=""):
    paths = [manual] if manual else [
        Path(__file__).resolve().parents[1]/"HandBrake"/"HandBrakeCLI.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))/"HandBrake"/"HandBrakeCLI.exe",
        Path.home()/"AppData/Local/Programs/HandBrake/HandBrakeCLI.exe",
        shutil.which("HandBrakeCLI.exe")]
    for p in paths:
        if p and Path(p).name.lower()=="handbrakecli.exe" and Path(p).is_file():
            return str(Path(p).resolve())
    return ""

def cadence(movie):
    # Compare sorted presentation times, including B-frame composition offsets.
    v=movie.video
    n=v.sample_count
    if not v.fps or n<8 or n>500000 or movie.fragmented or v.already_patched:
        return "unknown",None
    ctts=find(movie.buf,v.stbl,"ctts")
    if not ctts and len(v.stts)==1:
        return "steady",v.fps
    import numpy as np
    times=np.empty(n,dtype=np.int64)
    at=0
    for count,delta in v.stts:
        times[at:at+count]=delta
        at+=count
    np.cumsum(times,out=times)
    times[1:]=times[:-1]
    times[0]=0
    if ctts:
        at=0
        fmt=">Ii" if movie.buf[ctts.body] else ">II"
        for count,offset in struct.iter_unpack(fmt,movie.buf[ctts.body+8:ctts.end]):
            times[at:at+count]+=offset
            at+=count
        if at!=n:
            return "unknown",None
        times.sort()
    times-=times[0]
    if np.min(np.diff(times))<=0:
        return "unknown",None
    if np.ptp(np.diff(times))<=1:
        return "steady",v.fps
    frames=np.arange(n)
    fitted=(times[-1]-times[0])/v.timescale
    for rate in sorted(RATES,key=lambda r:abs((n-1)-fitted*r)):
        if abs(n-v.seconds*rate)>.45:
            continue
        deviation=abs(times*(rate/v.timescale)-frames).max()
        if deviation<=.42:
            # Select the least accumulated drift, not the rounded container FPS.
            candidates=[r for r in RATES if abs(n-v.seconds*r)<=.45]
            return "jitter",min(candidates,key=lambda r:abs(times*(r/v.timescale)-frames).mean())
    return "variable",v.fps

def analyze(path,opts,log):
    try:
        movie=Mp4File(path)
        kind,rate=cadence(movie)
    except (Mp4Error,ValueError,AttributeError,IndexError,struct.error):
        return None,None
    log(f"Smooth cadence: {kind}.")
    if opts.out_fps!="original" or not rate or rate>120.001:
        return None,None
    if kind=="variable":
        return "variable",None
    if kind!="jitter":
        return None,None
    opts.prep_fps=rate
    return "jitter",movie

def preserve_input(source,folder,opts,log,progress,cancel,report, *, compress=False):
    """Only convert incompatible, safely classifiable SDR video. OQM handles audio."""
    from .inspector import _video_dims
    movie=Mp4File(source)
    v=movie.video
    if not v or not movie.audio:
        raise Mp4Error("Preserve requires video and audio tracks.")
    def skip(reason):
        log("HandBrake skipped · "+reason+". Keeping the original video.")
        return source,None
    if not compress and v.codec in ("avc1","avc3"):
        return skip("already H.264")
    if v.codec not in ("avc1","avc3","hvc1","hev1","av01","vp09","mp4v"):
        return skip("unrecognized codec")
    cli=locate(opts.handbrake)
    if not cli:
        return skip("CLI unavailable")
    def description(path):
        result=subprocess.run([find_tool("ffmpeg"),"-hide_banner","-i",path],stderr=subprocess.PIPE,
            text=True,errors="replace",timeout=20,creationflags=NO_WINDOW).stderr
        return next((s for s in result.splitlines() if "Video:" in s),""),result
    line,meta=description(source)
    if ("yuv420p(tv, bt709" not in line or "progressive" not in line or "SAR 1:1" not in line
            or "rotation" in meta or "bt2020" in line or "smpte" in line or "arib" in line
            or not v.is_cfr or not v.fps or v.fps>120.01 or movie.audio.codec!="mp4a"):
        return skip("color, geometry, cadence or audio cannot be safely matched")
    dest=os.path.join(folder,"preserve.mp4")
    rf = "18" if compress else "16"
    cmd=[cli,"-i",source,"-o",dest,"-e","x264","-q",rf,"--encoder-preset","medium",
         "--vfr","--crop-mode","none","--no-comb-detect","--no-decomb","--no-deinterlace",
         "--no-markers","-s","none","-a","1","-E","copy:aac","-O"]
    log(f"HandBrake · Encoding {v.codec} as H.264 RF {rf}, keeping source dimensions and cadence.")
    report(stage="HandBrake preprocessing",encoder=f"x264 RF {rf}")
    try:
        # The reader uses a separate file offset so polling never corrupts CLI logs.
        trace=dest+".log"
        with open(trace,"w+b") as stream, open(trace,"rb") as reader, subprocess.Popen(cmd,stdout=stream,stderr=stream,
                                                               creationflags=NO_WINDOW) as proc:
            try:
                while proc.poll() is None:
                    if cancel and cancel():
                        raise Mp4Error("Cancelled.")
                    try:
                        proc.wait(timeout=.25)
                    except subprocess.TimeoutExpired:
                        reader.seek(max(0,os.path.getsize(trace)-4096))
                        lines=reader.read().decode(errors="replace")
                        matches=re.findall(r"Encoding: task 1 of 1,\s*([0-9.]+) %",lines)
                        if matches:
                            fraction=float(matches[-1])*.01
                            if progress: progress(fraction if compress else .75*fraction)
                            fps=re.findall(r"([0-9.]+) fps, avg",lines)
                            if fps:
                                report(speed=f"{float(fps[-1])/v.fps:.2f}x",
                                       remaining=movie.video.seconds*(1-fraction))
                        if os.path.exists(dest):
                            report(size=os.path.getsize(dest))
                stream.seek(max(0,stream.tell()-48000))
                result=stream.read().decode(errors="replace")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        if proc.returncode:
            raise Mp4Error("HandBrake failed. "+result[-450:])
        output=Mp4File(dest)
        track=output.video
        if (not track or not output.audio or track.codec!="avc1" or not output.faststart
                or track.sample_count!=v.sample_count or not track.is_cfr
                or abs(track.fps-v.fps)>.01 or _video_dims(movie,v)!=_video_dims(output,track)
                or abs(output.audio.seconds-movie.audio.seconds)>.1
                or "yuv420p(tv, bt709" not in description(dest)[0]):
            raise Mp4Error("HandBrake changed source properties. Disable preprocessing to keep the original.")
        log("HandBrake output verified. Applying the original patch.")
        return dest,v.sample_count
    except (OSError,AttributeError) as exc:
        raise Mp4Error(f"HandBrake preprocessing failed: {exc}") from exc


def smooth_input(source, folder, opts, timing, log, progress, cancel, report):
    """Try one quality-based encode and use it only if it saves space."""
    if (timing or opts.trim_start is not None or opts.trim_end is not None
            or opts.prep_resolution != "keep" or opts.out_fps != "original"
            or opts.grade() != (1, 1, 1) or opts.blur_settings() or opts.extra.get("ai")):
        log("Smooth uses FFmpeg for the selected timing, filters or output size.")
        return None
    try:
        candidate, frames = preserve_input(source, folder, opts, log, progress,
                                           cancel, report, compress=True)
    except (Mp4Error, ValueError, subprocess.TimeoutExpired) as exc:
        if cancel and cancel():
            raise
        log(f"HandBrake candidate rejected. Smooth will use FFmpeg. {exc}")
        return None
    if frames and os.path.getsize(candidate) < os.path.getsize(source):
        return candidate
    if frames:
        log("HandBrake did not reduce file size. Smooth will use its adaptive encoder.")
    return None
