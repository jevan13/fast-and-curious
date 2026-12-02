import csv
from collections import defaultdict
from statistics import median, quantiles

from road_analytics import speed_summary


MINUTE = 60
FIELDS = (
    "minute", "start_s", "end_s", "observed_frames", "direction",
    "cars_crossed", "motorbikes_crossed", "median_mph", "p85_mph",
    "speed_samples", "congestion", "median_travel_s", "p90_travel_s", "completed_trips",
)


class SessionHistory:
    def __init__(self, path):
        self.file = path.open("x", encoding="utf-8", newline="")
        self.writer = csv.writer(self.file)
        self.writer.writerow(FIELDS)
        self.start = None
        self.minute = 0
        self.end = 0.0
        self.clear_minute()

    def clear_minute(self):
        self.frames = 0
        self.flow = defaultdict(lambda: [0, 0])
        self.speeds = defaultdict(dict)
        self.trips = defaultdict(list)

    def advance(self, timestamp, fps):
        if self.start is None:
            self.start = timestamp
        elapsed = timestamp - self.start
        minute = int(elapsed // MINUTE)
        if minute != self.minute:
            self.write_minute(min((self.minute + 1) * MINUTE, self.end))
            self.clear_minute()
            self.minute = minute
        self.end = elapsed + 1 / fps

    def observe(self, analytics, timestamp):
        self.frames += 1
        for direction, events in analytics.crossings.items():
            for when, _, group in reversed(events):
                if when != timestamp:
                    break
                self.flow[direction][0 if group == "Car" else 1] += 1
        for direction, trips in analytics.travel_times.items():
            for when, duration in reversed(trips):
                if when != timestamp:
                    break
                self.trips[direction].append(duration)
        for track_id, (when, (direction, _), speed) in analytics.lane_readings.items():
            if when == timestamp:
                self.speeds[direction][analytics.track_epoch, track_id] = speed
        self.directions = tuple(analytics.regions)

    def write_minute(self, end):
        if not self.frames:
            return
        for direction in self.directions:
            speeds = list(self.speeds[direction].values())
            summary = speed_summary(speeds)
            speed_fields = ("", "", 0, "No speed data") if summary is None else (
                round(summary[0], 2), round(summary[3], 2), summary[1], summary[2]
            )
            trips = self.trips[direction]
            p90 = quantiles(trips, n=10, method="inclusive")[8] if len(trips) > 1 else (trips[0] if trips else None)
            travel_fields = (round(median(trips), 2), round(p90, 2), len(trips)) if trips else ("", "", 0)
            self.writer.writerow((
                self.minute + 1, self.minute * MINUTE, round(end, 2), self.frames, direction,
                *self.flow[direction], *speed_fields, *travel_fields,
            ))
        self.file.flush()

    def close(self):
        try:
            self.write_minute(min((self.minute + 1) * MINUTE, self.end))
        finally:
            self.file.close()
