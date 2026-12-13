"""One frame clock for active Tk animations, with no idle timer."""

import ctypes
import math
import sys
import time


class FrameClock:
    def __init__(self, root):
        self.root = root
        self.jobs = {}
        self.serial = 0
        self.timer = None
        self.precise = False
        root.bind("<Destroy>", self.close, add="+")

    def request(self, owner, callback):
        self.serial += 1
        key = f"motion-{self.serial}"
        self.jobs[key] = (owner, callback)
        if self.timer is None:
            if sys.platform == "win32":
                self.precise = ctypes.windll.winmm.timeBeginPeriod(1) == 0
            self.timer = self.root.after(8, self.tick)
        return key

    def tick(self):
        started = time.perf_counter()
        jobs, self.jobs = self.jobs, {}
        # Keep timer marked active while callbacks enqueue their next frames.
        for owner, callback in jobs.values():
            if owner.winfo_exists():
                try:
                    callback()
                except Exception:
                    self.root.report_callback_exception(*sys.exc_info())
        if self.jobs:
            delay = max(1, round(8 - (time.perf_counter() - started) * 1000))
            self.timer = self.root.after(delay, self.tick)
        else:
            self.stop()

    def stop(self):
        self.timer = None
        if self.precise:
            ctypes.windll.winmm.timeEndPeriod(1)
            self.precise = False

    def close(self, event):
        if event.widget == self.root:
            self.jobs.clear()
            if self.timer:
                self.root.after_cancel(self.timer)
            self.stop()


def frame(owner, callback):
    root = owner._root()
    if not hasattr(root, "_motion_clock"):
        root._motion_clock = FrameClock(root)
    return root._motion_clock.request(owner, callback)


def cancel(owner, key):
    clock = getattr(owner._root(), "_motion_clock", None)
    if clock and key.startswith("motion-"):
        clock.jobs.pop(key, None)
    else:
        owner.after_cancel(key)


class Spring:
    """An exact critically damped spring that retains velocity when retargeted."""

    def __init__(self, owner, value, update, frequency=26):
        self.owner, self.update = owner, update
        self.value = tuple(value)
        self.target = self.value
        self.velocity = (0.0,) * len(self.value)
        self.frequency = frequency
        self.last = time.perf_counter()
        self.pending = None

    def to(self, target, immediate=False):
        self.advance(time.perf_counter())
        self.target = tuple(target)
        if immediate:
            self.value = self.target
            self.velocity = (0.0,) * len(self.value)
        if not self.pending:
            self.tick()

    def advance(self, now):
        dt = max(0, now - self.last)
        self.last = now
        w = self.frequency
        decay = math.exp(-w * dt)
        values, velocities = [], []
        for position, target, speed in zip(self.value, self.target, self.velocity):
            offset = position - target
            combined = speed + w * offset
            values.append(target + (offset + combined * dt) * decay)
            velocities.append((speed - w * combined * dt) * decay)
        self.value, self.velocity = tuple(values), tuple(velocities)

    def tick(self):
        self.pending = None
        self.advance(time.perf_counter())
        settled = all(abs(x - y) < .0001 and abs(v) < .001
                      for x, y, v in zip(self.value, self.target, self.velocity))
        if settled:
            self.value = self.target
            self.velocity = (0.0,) * len(self.value)
        self.update(self.value)
        if not settled:
            self.pending = frame(self.owner, self.tick)
