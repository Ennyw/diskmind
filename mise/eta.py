"""How long a scan has left.

A scan is a few steps (hashing for duplicates, waking the AI, looking at images, reading documents).
Before a step starts, its time is guessed from how fast this computer did it last time; once it is under
way, from how fast it is going now. Speeds are remembered between scans, so the first guess on a slow
laptop is a slow-laptop guess.
"""
import time

WAKE = "Waking up the AI"
# seconds per item (WAKE: seconds in all) before this computer has been measured: the installed app
# (ONNX Runtime, CPU) on a mid-range desktop, so a new install's first guess errs long rather than short
DEFAULT_SPEEDS = {"Checking for duplicates": 0.02, WAKE: 5.0, "Looking at images": 0.15,
                  "Sorting images": 0.0015, "Reading documents": 0.05}
MIN_ELAPSED = 2.0          # live speed is trusted after this many seconds of a step
MIN_ITEMS = 3


class Eta:
    def __init__(self, speeds=None, clock=time.monotonic):
        self.speeds = {**DEFAULT_SPEEDS, **{k: v for k, v in (speeds or {}).items()
                                            if isinstance(v, (int, float)) and v > 0}}
        self.clock = clock
        self.work = {}              # step -> items it will handle (1 for WAKE)
        self.finished = {}          # step -> (seconds it took, items done)
        self.stage, self.started, self.done, self.first = None, None, 0, 0
        self.began = clock()

    def update(self, stage, done=0, total=0, work=None):
        now = self.clock()
        if work:
            for k, n in work.items():
                if k not in self.finished and k != self.stage:
                    self.work[k] = n
        if stage != self.stage:
            if self.stage in self.work:
                self.finished[self.stage] = (now - self.started, self.done - self.first)
            self.stage, self.started, self.first = stage, now, done    # items already done when a step starts took no time in it
        self.done = done
        if total and stage in self.speeds:
            self.work[stage] = total

    def _rate(self, stage, now):
        if stage != self.stage or stage == WAKE:
            return self.speeds.get(stage)
        elapsed, items = now - self.started, self.done - self.first
        if elapsed >= MIN_ELAPSED and items >= MIN_ITEMS:
            return elapsed / items
        return self.speeds.get(stage)

    def left(self):
        """seconds still to go, or None while that can't be told honestly"""
        now = self.clock()
        if self.stage and self.stage not in self.speeds and self.stage not in ("Reading files", "Starting", "Done"):
            return None             # a step we have no measure for, such as a first-run model download
        secs = 0.0
        for stage, n in self.work.items():
            if stage in self.finished:
                continue
            rate = self._rate(stage, now)
            if rate is None:
                continue
            if stage == WAKE:
                secs += max(0.0, rate - (now - self.started)) if stage == self.stage else rate
            elif stage == self.stage:
                secs += max(0, n - self.done) * rate
            else:
                secs += n * rate
        return secs

    def learned(self):
        """speeds measured in this scan, blended with what was known, to remember for next time"""
        out = dict(self.speeds)
        for stage, (secs, items) in self.finished.items():
            if stage == WAKE:
                new = secs if secs > 0.3 else None
            else:
                new = secs / items if items >= MIN_ITEMS and secs > 0.2 else None
            if new:
                out[stage] = round(0.5 * out.get(stage, new) + 0.5 * new, 4)
        return out


def words(secs):
    """'About 2 minutes left', in plain words; None when there's nothing useful to say"""
    if secs is None:
        return None
    if secs < 5:
        return "Almost done"
    if secs < 50:
        return f"About {max(5, int(round(secs / 5.0)) * 5)} seconds left"
    if secs < 90:
        return "About a minute left"
    if secs < 55 * 60:
        return f"About {int(round(secs / 60.0))} minutes left"
    hours = secs / 3600.0
    return "About an hour left" if hours < 1.5 else f"About {int(round(hours))} hours left"
