"""Preserve uses the desktop-tested F layout. The previous remux remains available."""

import os
import shutil
import struct
import tempfile

from .encode import find_tool
from .mp4 import Mp4Error, Mp4File, find, u32
from .oqm_method import _packet_hash, _run_remux, apply as apply_oqm


def _single_audio_with_normal_description(source, target):
    movie = Mp4File(source)
    if len(movie.tracks) != 3 or len([t for t in movie.tracks if t.handler == "soun"]) != 2:
        raise Mp4Error("Story export expected one video and two audio tracks after the patch.")
    audio = [t for t in movie.tracks if t.handler == "soun"]
    stsc = find(movie.buf, audio[0].stbl, "stsc")
    stsd = find(movie.buf, audio[0].stbl, "stsd")
    if not stsc or not stsd or u32(movie.buf, stsd.body + 4) != 2:
        raise Mp4Error("Story export found an unexpected audio description layout.")
    with open(source, "rb") as stream:
        data = bytearray(stream.read())
    clone = audio[1].trak
    at = movie.moov_offset + clone.pos + 4
    if data[at:at + 4] != b"trak":
        raise Mp4Error("Story export could not identify the duplicate audio track.")
    data[at:at + 4] = b"free"
    changed = 0
    for i in range(u32(movie.buf, stsc.body + 4)):
        field = stsc.body + 8 + i * 12 + 8
        description = u32(movie.buf, field)
        if description not in (1, 2):
            raise Mp4Error("Story export found an unexpected AAC chunk reference.")
        if description == 2:
            struct.pack_into(">I", data, movie.moov_offset + field, 1)
            changed += 1
    if changed != 1:
        raise Mp4Error("Story export could not normalize the AAC tail.")
    with open(target, "wb") as output:
        output.write(data)


def _check_preserved(source, result):
    from .mp4 import parse_stsc
    from itertools import chain, repeat, zip_longest

    a,b = source.video,result.video
    if a.codec != b.codec or not a.sample_count or abs(a.seconds-b.seconds) > .002:
        raise Mp4Error("Video format or duration changed during export.")
    def durations(track):
        return chain.from_iterable(repeat(delta, count) for count, delta in track.stts)
    for old,new in zip_longest(durations(a),durations(b)):
        if old is None or new is None or old*b.timescale != new*a.timescale:
            raise Mp4Error("Video frame timing changed during export.")
    audio=result.audio
    table=find(result.buf,audio.stbl,"stsc")
    if audio.codec!="mp4a" or not audio.sample_count or not table:
        raise Mp4Error("Missing AAC samples or chunk map.")
    chunks=parse_stsc(result.buf,table)
    if not chunks or any(desc!=1 for _,_,desc in chunks):
        raise Mp4Error("Inconsistent AAC chunk references.")
    if abs(audio.seconds-b.seconds) > .55:
        raise Mp4Error("Unexpected audio duration after patching.")


def apply(in_file, out_file, log=print, progress=None, cancel=None, *, preserve_layout=False):
    """Create the Story-compatible variant without altering the normal OQM path."""
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        raise Mp4Error("Story export needs FFmpeg.")
    source = Mp4File(in_file)
    if not source.video or not source.audio or source.audio.codec != "mp4a":
        raise Mp4Error("Story export needs an MP4 with AAC audio and a video track.")
    if len(source.tracks) != 2:
        raise Mp4Error("Story export needs one video and one audio track.")
    if source.video.seconds <= 0:
        raise Mp4Error("Story export could not read the video duration.")
    folder = tempfile.mkdtemp(prefix="vanta_story_")
    try:
        repaired = os.path.join(folder, "repaired.mp4")
        patched = os.path.join(folder, "patched.mp4")
        normalized = os.path.join(folder, "single_audio.mp4")
        final = os.path.join(folder, "final.mp4")
        log("Preparing AAC audio and copying video packets.")
        _run_remux([
            ffmpeg, "-hide_banner", "-nostdin", "-y", "-v", "error",
            "-drop_changed:a", "1", "-i", in_file,
            "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy",
            "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "192k",
            "-ar", "44100", "-ac", "2",
            "-af", f"apad,atrim=duration={source.video.seconds:.9f}",
            "-movflags", "+faststart", repaired,
        ], cancel)
        if progress:
            progress(.25)
        apply_oqm(repaired, patched, log=log, cancel=cancel)
        if progress:
            progress(.6)
        _single_audio_with_normal_description(patched, normalized)
        if preserve_layout:
            final = normalized
            log("Preserving the verified desktop MP4 layout with one AAC track.")
        else:
            log("Keeping one AAC track and finalizing the Story-compatible MP4.")
            _run_remux([
                ffmpeg, "-hide_banner", "-nostdin", "-y", "-v", "error",
                "-i", normalized, "-map", "0:v:0", "-map", "0:a:0",
                "-c", "copy", "-movflags", "+faststart", final,
            ], cancel)
        result = Mp4File(final)
        if not result.faststart or len(result.tracks) != 2 or not result.audio or not result.video:
            raise Mp4Error("Story export failed track or Fast Start validation.")
        if result.video.sample_count != source.video.sample_count:
            raise Mp4Error("Story export changed the video frame count.")
        if (_packet_hash(in_file, ffmpeg, "0:v:0") !=
                _packet_hash(final, ffmpeg, "0:v:0")):
            raise Mp4Error("Story export changed the encoded video packets.")
        if preserve_layout:
            _check_preserved(source, result)
        if (_packet_hash(patched if preserve_layout else normalized, ffmpeg, "0:a:0") !=
                _packet_hash(final, ffmpeg, "0:a:0")):
            raise Mp4Error("Story export changed the repaired audio packets.")
        _run_remux([
            ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-xerror",
            "-i", final, "-map", "0:a:0", "-f", "null", "NUL" if os.name == "nt" else "/dev/null",
        ], cancel)
        shutil.copyfile(final, out_file)
        if progress:
            progress(1.0)
        return [
            ("Preserved video timing and verified AAC references. Story playback unverified."
             if preserve_layout else "MP4 created with one repaired AAC track."),
            "Encoded video packets and frame count match the source.",
            "Fast Start verified. TikTok processing can vary by clip and account.",
        ]
    finally:
        shutil.rmtree(folder, ignore_errors=True)
