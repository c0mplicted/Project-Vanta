"""Estimate bandwidth demand from MP4 video sample sizes and decode times."""

import os
import struct
from dataclasses import dataclass
from itertools import repeat

from .mp4 import Mp4Error, Mp4File, file_boxes, find


LINK_SPEEDS = (5, 10, 20, 40)


@dataclass(frozen=True)
class BufferMap:
    duration: float
    rates: tuple
    peak_second: int
    average: float
    lead: dict


def measure(path, cancel=None):
    # Bound allocations before the shared reader loads the movie index.
    with open(path, "rb") as stream:
        index = next((b for b in file_boxes(stream, 0, os.fstat(stream.fileno()).st_size)
                      if b.type == "moov"), None)
    if index is None or index.size > 32 * 1024 ** 2:
        raise Mp4Error("Choose a regular MP4 or MOV with a movie index under 32 MB.")
    mp4 = Mp4File(path)
    video = mp4.video
    if mp4.fragmented or not video or not video.timescale or not video.stbl:
        raise Mp4Error("Buffer Map needs a regular MP4 or MOV video track.")
    sizes = find(mp4.buf, video.stbl, "stsz")
    if not sizes or sizes.end - sizes.body < 12:
        raise Mp4Error("The video has no readable frame-size table.")
    uniform, count = struct.unpack_from(">II", mp4.buf, sizes.body + 4)
    if not 0 < count <= 2_000_000 or count != video.sample_count:
        raise Mp4Error("The frame counts disagree or exceed the map's two-million-frame limit.")
    if uniform:
        frame_sizes = repeat(uniform, count)
    else:
        table = memoryview(mp4.buf)[sizes.body + 12:sizes.end]
        if len(table) != count * 4:
            raise Mp4Error("The video frame-size table is incomplete.")
        frame_sizes = (entry[0] for entry in struct.iter_unpack(">I", table))

    ticks = total = 0
    buckets = []
    lead = dict.fromkeys(LINK_SPEEDS, 0.0)
    scale = video.timescale
    for frames, delta in video.stts:
        if not delta or ticks + frames * delta > 86400 * scale:
            raise Mp4Error("This map supports up to 24 hours of timed video frames.")
        for frame in range(frames):
            if cancel and frame % 4096 == 0 and cancel():
                raise InterruptedError("Map closed.")
            size = next(frame_sizes)
            second = ticks // scale
            if second >= len(buckets):
                buckets.extend([0] * (second + 1 - len(buckets)))
            buckets[second] += size
            total += size
            time_s = ticks / scale
            # All bytes of a sample must have arrived when the decoder needs it.
            for mbps in LINK_SPEEDS:
                delay = total / (125000 * mbps) - time_s
                if delay > lead[mbps]:
                    lead[mbps] = delay
            ticks += delta
    duration = ticks / scale
    buckets.extend([0] * ((ticks + scale - 1) // scale - len(buckets)))
    rates = tuple(n / (125000 * min(1, duration - i)) for i, n in enumerate(buckets))
    return BufferMap(duration, rates, max(range(len(rates)), key=rates.__getitem__),
                     total / (125000 * duration), lead)
