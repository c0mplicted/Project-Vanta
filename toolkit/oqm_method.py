"""Open Quality Method silent-tail patch with a video stream-copy stage.

The input video stream is copied into a clean MP4 without decoding or encoding.
The OQM patch then changes the MP4/audio structure. TikTok may still transcode
the uploaded file.
"""

import os
import re
import struct
import subprocess
import tempfile
import time
import shutil

from .encode import NO_WINDOW, find_tool
from .mp4 import Mp4Error, Mp4File
from .oqm._silent_tail_reference import patch_bytes_slsr


def _run_remux(args, cancel):
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            creationflags=NO_WINDOW)
    try:
        while proc.poll() is None:
            if cancel and cancel():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                raise Mp4Error("Cancelled.")
            time.sleep(0.2)
        stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        if proc.returncode:
            raise Mp4Error("FFmpeg could not copy the video stream into MP4: " + stderr[-1200:])
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def _video_packet_hash(path, ffmpeg):
    p = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-i", path,
         "-map", "0:v:0", "-c:v", "copy", "-f", "hash", "-hash", "sha256", "-"],
        capture_output=True, text=True, timeout=600, creationflags=NO_WINDOW,
    )
    if p.returncode:
        raise Mp4Error("Could not verify the copied video stream: " + p.stderr[-1000:])
    match = re.search(r"SHA256=([0-9a-f]+)", p.stdout)
    if not match:
        raise Mp4Error("Could not calculate a video stream checksum.")
    return match.group(1)


def _packet_hash(path, ffmpeg, selector):
    p = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-i", path,
         "-map", selector, "-c", "copy", "-f", "hash", "-hash", "sha256", "-"],
        capture_output=True, text=True, timeout=600, creationflags=NO_WINDOW,
    )
    if p.returncode:
        raise Mp4Error(f"Could not verify the copied {selector} stream: " + p.stderr[-1000:])
    match = re.search(r"SHA256=([0-9a-f]+)", p.stdout)
    if not match:
        raise Mp4Error(f"Could not calculate a packet checksum for {selector}.")
    return match.group(1)


def _remux_faststart(path, ffmpeg, cancel, log):
    """Move the final MP4 index forward without encoding or changing stream packets."""
    source = Mp4File(path)
    if source.faststart:
        log("Fast-start is already enabled; no container remux was needed.")
        return
    folder = tempfile.mkdtemp(prefix="vanta_faststart_")
    candidate = os.path.join(folder, "faststart.mp4")
    try:
        args = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-v", "error", "-i", path,
                "-map", "0", "-map_metadata", "0", "-map_chapters", "0",
                "-c", "copy", "-movflags", "+faststart", candidate]
        log("Building an experimental fast-start MP4 copy; no video or audio is re-encoded.")
        _run_remux(args, cancel)
        result = Mp4File(candidate)
        if not result.faststart:
            raise Mp4Error("FFmpeg did not place the MP4 index before the media data.")
        if len(result.tracks) != len(source.tracks):
            raise Mp4Error("Fast-start remux changed the number of media tracks; output was not replaced.")
        for index, (before, after) in enumerate(zip(source.tracks, result.tracks)):
            if (before.handler, before.codec, before.sample_count) != (
                    after.handler, after.codec, after.sample_count):
                raise Mp4Error("Fast-start remux changed a stream layout; output was not replaced.")
            if before.handler in ("vide", "soun"):
                stream_type = "v" if before.handler == "vide" else "a"
                stream_index = sum(item.handler == before.handler for item in source.tracks[:index])
                selector = f"0:{stream_type}:{stream_index}"
                if _packet_hash(path, ffmpeg, selector) != _packet_hash(candidate, ffmpeg, selector):
                    raise Mp4Error(f"Fast-start remux changed {selector} packets; output was not replaced.")
        os.replace(candidate, path)
        log("Fast-start MP4 verified: video and audio packet checksums match.")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def apply(in_file, out_file, log=print, progress=None, cancel=None):
    """Write an OQM silent-tail file while keeping compressed video packets."""
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        raise Mp4Error("The preserve-video method needs FFmpeg.")
    source = Mp4File(in_file)
    if not source.video:
        raise Mp4Error("No video track was found.")
    if not source.audio:
        raise Mp4Error("The OQM silent-tail method needs audio. Add an audio track or use Standard export.")
    if os.path.getsize(in_file) > 500_000_000:
        raise Mp4Error("This experimental patch currently supports inputs up to 500 MB. Use Standard export for larger files.")

    work = tempfile.mkdtemp(prefix="vanta_oqm_")
    remux = os.path.join(work, "stream_copy.mp4")
    candidate = os.path.join(work, "patched.mp4")
    try:
        patched = None
        copy_error = None
        for audio_mode in ("copy", "aac"):
            args = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-v", "error", "-i", in_file,
                    "-map", "0:v:0", "-map", "0:a:0", "-map_metadata", "0", "-map_chapters", "-1",
                    "-c:v", "copy"]
            if audio_mode == "copy":
                args += ["-c:a", "copy"]
                log("Trying stream copy for video and audio.")
            else:
                args += ["-c:a", "aac", "-profile:a", "aac_low", "-ac", "2", "-b:a", "192k"]
                log("Source audio is incompatible; converting audio to AAC-LC stereo. Video remains stream-copied.")
            args += ["-movflags", "+faststart", remux]
            try:
                _run_remux(args, cancel)
            except Mp4Error:
                if audio_mode == "copy":
                    log("Audio could not be copied into the MP4; retrying with AAC-LC stereo audio.")
                    continue
                raise
            if cancel and cancel():
                raise Mp4Error("Cancelled.")
            try:
                with open(remux, "rb") as f:
                    patched = patch_bytes_slsr(f.read())
                if audio_mode == "aac":
                    log("Audio was converted to the format needed for silent-tail.")
                break
            except (AssertionError, struct.error, IndexError, KeyError, OverflowError) as e:
                copy_error = e
                if audio_mode == "aac":
                    raise Mp4Error("This file is not compatible with OQM silent-tail. Try Standard export.") from e
        if patched is None:
            raise Mp4Error("This file is not compatible with OQM silent-tail.") from copy_error
        with open(candidate, "wb") as f:
            f.write(patched)
        _remux_faststart(candidate, ffmpeg, cancel, log)
        if progress:
            progress(0.9)

        before, after = _video_packet_hash(in_file, ffmpeg), _video_packet_hash(candidate, ffmpeg)
        if before != after:
            raise Mp4Error("The OQM patch changed the video packet stream; output was rejected.")
        os.replace(candidate, out_file)
        if progress:
            progress(1.0)
        return [
            "OQM silent-tail patch applied (experimental; TikTok-side retention is not guaranteed).",
            "Video packet SHA-256 matches the input; no video frames were generated or re-encoded.",
            "Fast-start MP4 verified; its index is placed before the media data for quicker playback startup.",
            "The audio/container structure was changed; audio may be converted to AAC-LC stereo if required.",
        ]
    finally:
        shutil.rmtree(work, ignore_errors=True)
