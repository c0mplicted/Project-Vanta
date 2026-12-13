"""Bounded luma sampling for Smooth. No frames from analysis enter the export."""
import os, subprocess
from .mp4 import Mp4Error, Mp4File, find, u32

def analyze(ffmpeg, path, info, seconds, start, short, fps, flags, cancel, log):
    import numpy as np
    width,height=info.get("width") or 0,info.get("height") or 0
    rate=info.get("fps") or fps
    codec="unknown"
    bitrate=os.path.getsize(path)*8/max(.01,info.get("duration") or seconds or 1)
    try:
        movie=Mp4File(path)
        v=movie.video
        codec=v.codec
        rate=v.fps or rate
        sizes=find(movie.buf,v.stbl,"stsz")
        if sizes and v.seconds:
            fixed=u32(movie.buf,sizes.body+4)
            n=u32(movie.buf,sizes.body+8)
            if n and n==v.sample_count:
                total=fixed*n if fixed else int(np.frombuffer(movie.buf,dtype=">u4",count=n,offset=sizes.body+12).sum())
                bitrate=8*total/v.seconds
    except (OSError,ValueError,Mp4Error,AttributeError):
        pass
    bpp=bitrate/max(1,width*height*rate)
    # High-efficiency codecs need fewer bits per pixel for similar complexity.
    pressure=max(0,min(1,1-bpp*(1.5 if codec in ("hev1","hvc1","av01","vp09") else 1)/.13))
    samples=[]
    count=min(6,max(2,int((seconds or 0)/8)+2))
    for j in range(count):
        if cancel and cancel():
            raise Mp4Error("Cancelled.")
        pos=(start or 0)+max(0,(seconds or 0)-.4)*(j+.25)/count
        cmd=[ffmpeg,"-nostdin","-v","error","-ss",str(pos),"-i",path,"-map","0:v:0",
             "-frames:v","8","-vf","scale=320:180:flags=area,format=gray","-f","rawvideo","-"]
        try:
            buf=subprocess.run(cmd,capture_output=True,timeout=8,creationflags=flags).stdout
        except subprocess.TimeoutExpired:
            continue
        if len(buf)<2*57600 or len(buf)%57600:
            continue
        y=np.frombuffer(buf,np.uint8).reshape(-1,180,320).astype(np.float32)
        delta=np.abs(np.diff(y,axis=0)).mean(axis=(1,2))
        motion=min(1,float(np.percentile(delta,85))*rate/700)
        edges=np.maximum(abs(np.diff(y,axis=1)[:,:,:-1]),abs(np.diff(y,axis=2)[:,:-1,:]))
        detail=min(1,float((edges>14).mean())*5)
        gradient=min(1,float(((edges>0)&(edges<=4)).mean())*1.8)
        dark=float((y<48).mean())
        samples.append((motion,detail,gradient,dark))
    if samples:
        motion,detail,gradient,dark=np.percentile(samples,80,axis=0)
    else:
        motion,detail,gradient,dark=.6,.6,.5,.5
        log("No usable luma samples. Using conservative quality defaults.")
    q=round(20.5-2*motion-1.8*detail-gradient-dark*.8+pressure*.5)
    q=max(15,min(21,q))
    pixels=(short or 1080)**2*max(width,height,1)/max(1,min(width,height)) if width and height else (short or 1080)**2*1.78
    peak=(pixels/2073600)**.65*(fps/60)**.42*(15+8*motion+7*detail+3*gradient+2*dark)
    # Reserve headroom for audio under the existing OQM input limit.
    if seconds:
        peak=min(peak,3800/seconds-.2)
    cap=max(3,min(120,round(peak)))
    log(f"Smooth · {codec} · estimated input {bitrate/1e6:.2f} Mbps · {rate:g} fps · {len(samples)} samples · "
        f"motion {motion:.2f}, edges {detail:.2f}, gradients {gradient:.2f}, dark {dark:.2f}, compression proxy {pressure:.2f}")
    return q,cap


def prefer_source(path, encoded, opts, timing):
    """Reject size regressions only when video processing is optional."""
    if (timing or opts.trim_start or opts.trim_end or opts.prep_resolution!="keep"
            or opts.grade()!=(1,1,1) or opts.motion_blur or opts.prep_fit!="none"
            or os.path.getsize(encoded)<=os.path.getsize(path)
            or os.path.getsize(path)>500_000_000):
        return False
    from .encode import find_tool, NO_WINDOW
    try:
        movie=Mp4File(path)
        v=movie.video
        if (not v or not movie.audio or len(movie.tracks)!=2 or not v.is_cfr
                or v.codec not in ("avc1","avc3") or movie.audio.codec!="mp4a"
                or abs(v.fps-opts.prep_fps)>.001 or v.already_patched):
            return False
        meta=subprocess.run([find_tool("ffmpeg"),"-hide_banner","-i",path],
            capture_output=True,timeout=15,creationflags=NO_WINDOW).stderr
        line=next((s for s in meta.splitlines() if b"Video:" in s),b"")
        return (b"yuv420p(tv, bt709" in line and b"progressive" in line
                and b"rotation" not in meta and b"smpte" not in line and b"arib" not in line)
    except (OSError,ValueError,Mp4Error,subprocess.TimeoutExpired):
        return False

