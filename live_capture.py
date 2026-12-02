import math
from dataclasses import dataclass
from threading import Event, Lock, Thread
from time import monotonic

import cv2
import numpy as np


@dataclass(frozen=True)
class LiveFrame:
    frame: np.ndarray
    timestamp: float
    fps: float
    sequence: int
    generation: int


class LatestCapture:
    """Read continuously while inference consumes only the newest frame."""

    def __init__(self, source, *, arrival_timestamps=False):
        self.source = source
        self.network = isinstance(source, str)
        self.arrival_timestamps = arrival_timestamps
        self.stop = Event()
        self.lock = Lock()
        self.frame = None
        self.status = "Connecting to live source..."
        self.failed = False
        self.thread = Thread(target=self._run, daemon=True)
        self.thread.start()

    def snapshot(self):
        with self.lock:
            return self.frame, self.status, self.failed

    def close(self):
        self.stop.set()
        self.thread.join(timeout=0.25)

    def _run(self):
        failures = 0
        generation = sequence = 0
        timestamp = 0.0
        while not self.stop.is_set():
            capture = cv2.VideoCapture()
            try:
                if self.network:
                    capture.open(self.source, cv2.CAP_FFMPEG, [
                        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 12000,
                        cv2.CAP_PROP_READ_TIMEOUT_MSEC, 12000,
                    ])
                else:
                    capture.open(self.source)
                if capture.isOpened():
                    fps = capture.get(cv2.CAP_PROP_FPS)
                    if not math.isfinite(fps) or fps <= 0:
                        fps = 30.0
                    previous_pts = None
                    generation += 1
                    while not self.stop.is_set():
                        ok, frame = capture.read()
                        if not ok or self.stop.is_set():
                            break
                        now = monotonic()
                        if self.network and not self.arrival_timestamps:
                            pts = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
                            if previous_pts is None:
                                timestamp = max(now, timestamp + 1 / fps)
                            else:
                                delta = pts - previous_pts
                                timestamp += delta if 0 < delta <= 2 else 1 / fps
                            previous_pts = pts
                            # HLS can decode a whole buffered segment in a burst.
                            # Publish at media pace so useful frames reach inference.
                            if self.stop.wait(max(0, timestamp - now)):
                                break
                        else:
                            timestamp = now
                        failures = 0
                        sequence += 1
                        with self.lock:
                            self.frame = LiveFrame(frame, timestamp, fps, sequence, generation)
                            self.status = ""
            except cv2.error:
                pass
            finally:
                capture.release()

            if self.stop.is_set():
                break
            failures += 1
            with self.lock:
                self.frame = None
                self.failed = failures >= 3
                self.status = f"Live source unavailable. Reconnecting ({failures}/2)..."
            if failures >= 3 or self.stop.wait(failures):
                break
