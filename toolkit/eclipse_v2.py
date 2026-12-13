"""Experimental single-track AAC tail export. Copies all video packets."""
from pathlib import Path
import shutil
import tempfile

from .encode import find_tool
from .mp4 import Mp4Error, Mp4File, find, parse_elst
from .oqm_method import _packet_hash, _run_remux

TAIL = bytes.fromhex("a0a000400128006400000350000038")


def _patch_adts(source, target):
    """Replace four AAC-LC frames while retaining all preceding packets."""
    with open(source, "rb") as reader, open(target, "wb") as writer:
        pending = []
        while header := reader.read(7):
            if (len(header) != 7 or header[0] != 255 or header[1] & 0xf1 != 0xf1
                    or header[2] >> 6 != 1 or ((header[2] & 1) << 2 | header[3] >> 6) != 2
                    or header[6] & 3):
                raise Mp4Error("ECLIPSE V2 requires AAC-LC stereo audio.")
            size = ((header[3] & 3) << 11) | (header[4] << 3) | (header[5] >> 5)
            if size < 7:
                raise Mp4Error("Invalid AAC packet length.")
            payload = reader.read(size - 7)
            if len(payload) != size - 7:
                raise Mp4Error("Incomplete AAC packet.")
            pending.append((header, payload))
            if len(pending) > 4:
                old_header, old_payload = pending.pop(0)
                writer.write(old_header + old_payload)
        if len(pending) < 4 or writer.tell() == 0:
            raise Mp4Error("Audio is too short to apply ECLIPSE V2.")
        for header, payload in pending:
            replacement = TAIL.ljust(max(len(TAIL), len(payload)), b"\0")
            size = len(replacement) + 7
            header = bytearray(header)
            header[3] = (header[3] & 252) | (size >> 11)
            header[4] = (size >> 3) & 255
            header[5] = (header[5] & 31) | ((size & 7) << 5)
            writer.write(header + replacement)


def apply(in_file, out_file, log, progress, cancel):
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        raise Mp4Error("ECLIPSE V2 requires FFmpeg.")
    source = Mp4File(in_file)
    if not source.video or not source.audio or source.fragmented:
        raise Mp4Error("ECLIPSE V2 needs a regular MP4 with video and audio. Try Standard or V1.")
    edit = find(source.buf, source.audio.trak, "edts", "elst")
    if edit:
        entries = parse_elst(source.buf, edit)
        if len(entries) != 1 or not 0 <= entries[0][1] <= source.audio.timescale * .03:
            raise Mp4Error("ECLIPSE V2 cannot safely preserve this audio edit. Try V1.")
    video = source.video
    if not video.sample_count or video.seconds <= 0:
        raise Mp4Error("ECLIPSE V2 could not read the source video timing.")
    with tempfile.TemporaryDirectory(prefix="vanta_v2_") as temp:
        audio, tail, candidate = (str(Path(temp) / name) for name in ("source.aac", "tail.aac", "final.mp4"))
        prefix = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-v", "error"]
        audio_args = ["-i", in_file, "-map", "0:a:0"]
        try:
            _run_remux(prefix + audio_args + ["-c:a", "copy", "-f", "adts", audio], cancel)
            _patch_adts(audio, tail)
        except Mp4Error:
            if cancel and cancel():
                raise
            log("ECLIPSE V2: Preparing AAC-LC stereo for this source.")
            _run_remux(prefix + ["-drop_changed:a", "1"] + audio_args
                       + ["-c:a", "aac", "-profile:a", "aac_low", "-ar", "44100", "-ac", "2",
                          "-b:a", "192k", "-f", "adts", audio], cancel)
            _patch_adts(audio, tail)
        if progress:
            progress(.4)
        _run_remux(prefix + ["-i", in_file, "-i", tail, "-map", "0:v:0", "-map", "1:a:0",
                            "-c", "copy", "-movflags", "+faststart", candidate], cancel)
        result = Mp4File(candidate)
        if (not result.faststart or len(result.tracks) != 2 or not result.audio or not result.video
                or result.video.sample_count != video.sample_count
                or abs(result.video.seconds - video.seconds) > .002
                or abs(result.video.fps - video.fps) > .002
                or abs(result.audio.seconds - source.audio.seconds) > .15):
            raise Mp4Error("ECLIPSE V2 changed track timing unexpectedly. Try V1.")
        if _packet_hash(in_file, ffmpeg, "0:v:0") != _packet_hash(candidate, ffmpeg, "0:v:0"):
            raise Mp4Error("ECLIPSE V2 changed encoded video packets.")
        if cancel and cancel():
            raise Mp4Error("Cancelled.")
        shutil.copyfile(candidate, out_file)
        if progress:
            progress(1)
    return ["ECLIPSE V2: Fast Start verified. One AAC track. Video packets preserved.",
            "Experimental audio ending may be incompatible with some local players."]
