from collections import defaultdict
from dataclasses import dataclass


MAX_OCCLUSION_SECONDS = 1.1
MIN_MATCH_MARGIN = 0.16


def overlap(first, second):
    left, top, right, bottom = first
    x1, y1, x2, y2 = second
    intersection = max(0, min(right, x2) - max(left, x1)) * max(0, min(bottom, y2) - max(top, y1))
    union = (right - left) * (bottom - top) + (x2 - x1) * (y2 - y1) - intersection
    return intersection / union if union > 0 else 0


@dataclass
class TrackMemory:
    raw_id: int
    class_id: int
    box: tuple
    timestamp: float
    frame: int
    velocity: tuple | None

    def predicted_box(self, timestamp):
        elapsed = timestamp - self.timestamp
        dx, dy = (speed * elapsed for speed in self.velocity)
        x1, y1, x2, y2 = self.box
        return x1 + dx, y1 + dy, x2 + dx, y2 + dy


class TrackIdentity:
    """Keep native tracker assignments and reconcile clear post-occlusion matches."""

    def __init__(self):
        self.next_id = 1
        self.recovered = 0
        self.reset()

    def reset(self):
        self.frame = 0
        self.by_raw = {}
        self.memory = {}

    def assign(self, detections, timestamp):
        self.frame += 1
        active_raw = {raw_id for raw_id, _, _ in detections}
        for track_id, old in list(self.memory.items()):
            if old.raw_id not in active_raw and timestamp - old.timestamp > MAX_OCCLUSION_SECONDS:
                del self.memory[track_id]
                del self.by_raw[old.raw_id]

        # Only newly issued IDs can claim absent tracks. A still-visible native
        # ID always keeps its assignment, even when neighboring boxes overlap.
        unmatched = [(raw_id, class_id, box) for raw_id, class_id, box in detections if raw_id not in self.by_raw]
        if unmatched:
            eligible = [
                (track_id, old.class_id, old.predicted_box(timestamp))
                for track_id, old in self.memory.items()
                if old.raw_id not in active_raw and self.frame - old.frame >= 2
                and 0 < timestamp - old.timestamp <= MAX_OCCLUSION_SECONDS and old.velocity is not None
            ]
            candidates = defaultdict(list)
            claimants = defaultdict(list)
            for raw_id, class_id, box in unmatched:
                for track_id, previous_class, predicted in eligible:
                    if class_id != previous_class:
                        continue
                    score = overlap(box, predicted)
                    if score >= 0.30:
                        candidates[raw_id].append((score, track_id))
                        claimants[track_id].append((score, raw_id))
            for raw_id, matches in candidates.items():
                matches.sort(reverse=True)
                score, track_id = matches[0]
                competing = sorted(claimants[track_id], reverse=True)
                if competing[0][1] != raw_id:
                    continue
                if len(matches) > 1 and score - matches[1][0] < MIN_MATCH_MARGIN:
                    continue
                if len(competing) > 1 and score - competing[1][0] < MIN_MATCH_MARGIN:
                    continue
                del self.by_raw[self.memory[track_id].raw_id]
                self.by_raw[raw_id] = track_id
                self.recovered += 1

        assigned = []
        for raw_id, class_id, box in detections:
            if raw_id not in self.by_raw:
                self.by_raw[raw_id] = self.next_id
                self.next_id += 1
            track_id = self.by_raw[raw_id]
            old = self.memory.get(track_id)
            velocity = None
            if old is not None and 0 < timestamp - old.timestamp <= MAX_OCCLUSION_SECONDS:
                x1, _, x2, y2 = box
                ox1, _, ox2, oy2 = old.box
                elapsed = timestamp - old.timestamp
                measured = ((x1 + x2 - ox1 - ox2) / (2 * elapsed), (y2 - oy2) / elapsed)
                velocity = measured if old.velocity is None else tuple(
                    0.65 * new + 0.35 * previous for new, previous in zip(measured, old.velocity)
                )
            self.memory[track_id] = TrackMemory(raw_id, class_id, box, timestamp, self.frame, velocity)
            assigned.append((track_id, class_id, box))
        return assigned
