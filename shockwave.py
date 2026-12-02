from collections import defaultdict, deque
from dataclasses import dataclass
from statistics import median


@dataclass(frozen=True)
class QueueWave:
    speed_mps: float
    progress_m: float
    samples: int


@dataclass
class VehicleMotion:
    lane: tuple
    last_seen: float
    fast_at: float = float("-inf")
    slowing_at: float = 0.0
    slowing_position: float = 0.0
    slowing: bool = False


def upstream_fit(events, timestamp):
    """Fit slowdown onset positions in metres along traffic flow against time."""
    if len(events) < 3 or timestamp - events[-1][1] > 8:
        return None
    slopes = [
        (end_pos - start_pos) / (end_time - start_time)
        for index, (_, start_time, start_pos) in enumerate(events)
        for _, end_time, end_pos in events[index + 1:]
        if end_time - start_time >= 0.7
    ]
    if not slopes:
        return None
    speed = median(slopes)
    if not -12 <= speed <= -0.5:
        return None
    intercept = median(position - speed * (when - timestamp) for _, when, position in events)
    inliers = [(when, position) for _, when, position in events
               if abs(position - (intercept + speed * (when - timestamp))) <= 3]
    if len(inliers) < max(3, 0.7 * len(events)):
        return None
    times, positions = zip(*inliers)
    if max(times) - min(times) < 3 or max(positions) - min(positions) < 5:
        return None
    return QueueWave(speed, intercept, len(inliers))


class ShockwaveDetector:
    def __init__(self):
        self.motion = {}
        self.events = defaultdict(lambda: deque(maxlen=24))
        self.waves = {}
        self.next_fit = 0.0

    def update(self, measurements, timestamp):
        for track_id in list(self.motion):
            if timestamp - self.motion[track_id].last_seen > 0.8:
                del self.motion[track_id]
        for track_id, (lane, mph, progress) in measurements.items():
            state = self.motion.get(track_id)
            if state is None or state.lane != lane:
                state = self.motion[track_id] = VehicleMotion(lane, timestamp)
            state.last_seen = timestamp
            if mph >= 16:
                state.fast_at = timestamp
            if mph > 8:
                state.slowing = False
            elif timestamp - state.fast_at <= 5:
                if not state.slowing:
                    state.slowing, state.slowing_at, state.slowing_position = True, timestamp, progress
                elif timestamp - state.slowing_at >= 0.5:
                    events = self.events[lane]
                    if not any(ident == track_id for _, ident, _ in events):
                        events.append((state.slowing_at, track_id, state.slowing_position))
                    state.fast_at = float("-inf")

        if timestamp < self.next_fit:
            return
        self.next_fit = timestamp + 0.5
        self.waves.clear()
        for lane, events in self.events.items():
            while events and timestamp - events[0][0] > 25:
                events.popleft()
            # Confirmations can arrive out of order after different sample gaps.
            ordered = [(ident, when, position) for when, ident, position in sorted(events)]
            wave = upstream_fit(ordered, timestamp)
            if wave is not None:
                self.waves[lane] = wave
