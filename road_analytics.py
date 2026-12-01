from collections import Counter, defaultdict, deque
from pathlib import Path
from statistics import median, quantiles

import cv2
import numpy as np


# Road edges in the 720 x 480 Arthur Avenue view, ordered far-left,
# far-right, near-right, near-left. Exclude the service road and exit.
ROAD_REGIONS = {
    "Toward camera": ((306, 140), (377, 140), (138, 365), (-130, 365)),
    "Away from camera": ((383, 140), (442, 140), (391, 365), (150, 365)),
}
LANES_PER_DIRECTION = 3
# Approximate distance across the measured section, using five nominal
# 40 ft lane-marking cycles. This camera has no surveyed distance reference.
SECTION_METRES = 5 * 40 * 0.3048
MPH_PER_METRE_PER_SECOND = 3600 / 1609.344
HISTORY_SECONDS = 2.0
MIN_SPEED_TIME = 0.6
MAX_TRACK_GAP = 0.75
FLOW_SECONDS = 60
LANE_SECONDS = 10
TRAVEL_SECONDS = 300
COUNT_LINE_METRES = SECTION_METRES * 0.72
TRAVEL_START = SECTION_METRES * 0.18
TRAVEL_END = SECTION_METRES * 0.82
CROSSING_MARGIN_METRES = 0.75
SLOW_MPH = 15
REFERENCE_PATH = Path(__file__).with_name("arthur-avenue-reference.jpg")


class CameraView:
    def __init__(self):
        reference = cv2.imread(str(REFERENCE_PATH), cv2.IMREAD_GRAYSCALE)
        if reference is None:
            raise RuntimeError(f"Missing camera calibration reference {REFERENCE_PATH.name}.")
        self.detector = cv2.ORB_create(nfeatures=550, edgeThreshold=12, fastThreshold=12)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        self.points, self.descriptors = self.detector.detectAndCompute(reference, None)

    def check(self, frame):
        image = frame if frame.shape[:2] == (480, 720) else cv2.resize(frame, (720, 480), interpolation=cv2.INTER_AREA)
        points, descriptors = self.detector.detectAndCompute(
            cv2.cvtColor(image[10:125], cv2.COLOR_BGR2GRAY), None
        )
        if descriptors is None or len(descriptors) < 2:
            return False
        pairs = self.matcher.knnMatch(self.descriptors, descriptors, k=2)
        matches = [pair[0] for pair in pairs if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance]
        if len(matches) < 12:
            return False
        original = np.float32([self.points[m.queryIdx].pt for m in matches])
        observed = np.float32([points[m.trainIdx].pt for m in matches])
        matrix, inliers = cv2.estimateAffinePartial2D(original, observed, ransacReprojThreshold=2.5)
        if matrix is None or np.count_nonzero(inliers) < max(10, len(matches) * 0.55):
            return False
        anchors = np.float32([[[40, 25], [680, 25], [360, 340]]])
        moved = cv2.transform(anchors, matrix) - anchors
        return bool(np.max(np.linalg.norm(moved, axis=2)) <= 9)


def speed_summary(speeds):
    count = len(speeds)
    if not count:
        return None
    middle = median(speeds)
    low = sum(speed < SLOW_MPH for speed in speeds)
    moderate = sum(SLOW_MPH <= speed < 35 for speed in speeds)
    if count < 3:
        status = "Low sample"
    elif middle < SLOW_MPH and low / count >= 0.6:
        status = "Congested"
    elif middle < 35:
        status = "Slow"
    else:
        status = "Free"
    p85 = quantiles(speeds, n=20, method="inclusive")[16] if count > 1 else speeds[0]
    return middle, count, status, p85, (low, moderate, count - low - moderate)


class RoadAnalytics:
    def __init__(self, width, height):
        self.regions = {}
        self.count_lines = {}
        self.section_lines = {}
        self.size = None
        self.resize(width, height)
        self.crossings = {direction: deque() for direction in self.regions}
        self.totals = {direction: Counter() for direction in self.regions}
        self.travel_times = {direction: deque() for direction in self.regions}
        self.reset_tracks()

    def resize(self, width, height):
        if self.size == (width, height):
            return
        self.size = width, height
        scale = np.array([width / 720, height / 480], dtype=np.float32)
        lanes = LANES_PER_DIRECTION
        road_plane = np.float32([(0, 0), (lanes, 0), (lanes, SECTION_METRES), (0, SECTION_METRES)])
        for direction, points in ROAD_REGIONS.items():
            polygon = np.float32(points) * scale
            matrix = cv2.getPerspectiveTransform(polygon, road_plane)
            self.regions[direction] = polygon, matrix
            inverse = np.linalg.inv(matrix)
            lines = np.float32([[[0, distance], [lanes, distance]] for distance in
                                (COUNT_LINE_METRES, TRAVEL_START, TRAVEL_END)])
            count, start, end = cv2.perspectiveTransform(lines.reshape(1, -1, 2), inverse).reshape(3, 2, 2).astype(int)
            self.count_lines[direction] = count
            self.section_lines[direction] = start, end

    def reset_tracks(self):
        self.history = defaultdict(deque)
        self.armed = {}
        self.counted = set()
        self.lane_readings = {}
        self.active_trips = {}
        self.completed_trips = set()

    def flow(self, timestamp):
        recent = {}
        for direction, events in self.crossings.items():
            while events and timestamp - events[0][0] >= FLOW_SECONDS:
                events.popleft()
            recent[direction] = Counter((lane, group) for _, lane, group in events)
        return recent

    def travel_summary(self, timestamp):
        summary = {}
        for direction, trips in self.travel_times.items():
            while trips and timestamp - trips[0][0] >= TRAVEL_SECONDS:
                trips.popleft()
            times = [duration for _, duration in trips]
            if times:
                p90 = quantiles(times, n=10, method="inclusive")[8] if len(times) > 1 else times[0]
                summary[direction] = median(times), p90, len(times)
        return summary

    def record_trip(self, track_id, direction, history, timestamp, position):
        if not history or track_id in self.completed_trips:
            return
        previous_time, _, previous_position = history[-1]
        if position <= previous_position:
            return
        start, end = (TRAVEL_START, TRAVEL_END) if direction == "Toward camera" else (-TRAVEL_END, -TRAVEL_START)
        seconds_per_metre = (timestamp - previous_time) / (position - previous_position)
        if previous_position <= start < position and track_id not in self.active_trips:
            self.active_trips[track_id] = previous_time + (start - previous_position) * seconds_per_metre
        if previous_position <= end < position and track_id in self.active_trips:
            duration = previous_time + (end - previous_position) * seconds_per_metre - self.active_trips.pop(track_id)
            if duration >= 0.5:
                self.travel_times[direction].append((timestamp, duration))
                self.completed_trips.add(track_id)

    def speed_summaries(self):
        by_lane = defaultdict(list)
        by_direction = defaultdict(list)
        for _, lane_key, speed in self.lane_readings.values():
            by_lane[lane_key].append(speed)
            by_direction[lane_key[0]].append(speed)
        return ({key: speed_summary(items) for key, items in by_lane.items()},
                {key: speed_summary(items) for key, items in by_direction.items()})

    def measure(self, tracks, timestamp):
        counts = {direction: Counter() for direction in self.regions}
        measurements = {}
        lane_speeds = defaultdict(list)
        for track_id in list(self.history):
            if timestamp - self.history[track_id][-1][0] > MAX_TRACK_GAP:
                del self.history[track_id]
                self.armed.pop(track_id, None)
                self.active_trips.pop(track_id, None)
        for track_id, (when, _, _) in list(self.lane_readings.items()):
            if timestamp - when >= LANE_SECONDS:
                del self.lane_readings[track_id]

        for track_id, group, (x1, _, x2, y2) in tracks:
            point = ((x1 + x2) / 2, float(y2))
            for direction, (polygon, matrix) in self.regions.items():
                if cv2.pointPolygonTest(polygon, point, False) < 0:
                    continue
                lateral, distance = cv2.perspectiveTransform(np.float32([[point]]), matrix)[0, 0]
                lane = max(0, min(int(lateral), LANES_PER_DIRECTION - 1))
                lane_key = direction, lane
                counts[direction][group] += 1
                history = self.history[track_id]
                if history and history[-1][1] != direction:
                    history.clear()
                    self.armed.pop(track_id, None)
                    self.lane_readings.pop(track_id, None)
                    self.active_trips.pop(track_id, None)
                while history and timestamp - history[0][0] > HISTORY_SECONDS:
                    history.popleft()
                # Receding traffic runs from the near edge toward the far edge.
                position = float(distance) if direction == "Toward camera" else -float(distance)
                self.record_trip(track_id, direction, history, timestamp, position)
                count_line = COUNT_LINE_METRES if direction == "Toward camera" else -COUNT_LINE_METRES
                if track_id not in self.counted:
                    if position < count_line - CROSSING_MARGIN_METRES:
                        self.armed[track_id] = direction
                    elif position > count_line + CROSSING_MARGIN_METRES and self.armed.get(track_id) == direction:
                        self.crossings[direction].append((timestamp, lane, group))
                        self.totals[direction][group] += 1
                        self.counted.add(track_id)
                        del self.armed[track_id]
                slopes = [
                    (position - previous_position) / (timestamp - previous_time) * MPH_PER_METRE_PER_SECOND
                    for previous_time, _, previous_position in history
                    if timestamp - previous_time >= MIN_SPEED_TIME
                ]
                history.append((timestamp, direction, position))
                speed = median(slopes) if len(slopes) >= 2 else None
                if speed is not None and -5 <= speed <= 90:
                    speed = max(0, speed)
                    lane_speeds[lane_key].append((track_id, speed))
                    measurements[track_id] = lane_key, speed
                break

        speeds = {}
        for track_id, (lane_key, speed) in measurements.items():
            peers = [
                peer_speed for peer_id, peer_speed in lane_speeds[lane_key]
                if peer_id != track_id and abs(peer_speed - speed) <= 8
            ]
            # Smooth small differences without pulling in vehicles that are
            # clearly traveling at a different speed.
            speeds[track_id] = 0.8 * speed + 0.2 * median(peers) if len(peers) >= 2 else speed
            self.lane_readings[track_id] = timestamp, lane_key, speeds[track_id]

        return counts, speeds
