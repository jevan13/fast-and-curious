from collections import Counter, defaultdict, deque
from pathlib import Path
from statistics import median, quantiles

import cv2
import numpy as np

from shockwave import ShockwaveDetector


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
QUEUE_MPH = 8
QUEUE_MIN_SECONDS = 0.8
QUEUE_GAP_METRES = 15
SPILLBACK_METRES = 8
LANE_CHANGE_SECONDS = 0.7
LANE_CHANGE_MARGIN = 0.15
DESKTOP_REFERENCES = Path(__file__).with_name("camera_references") / "desktop"
REFERENCE_PATH = DESKTOP_REFERENCES / "arthur-avenue.jpg"
FAIRFAX_REFERENCES = tuple(DESKTOP_REFERENCES / f"fairfax-{light}.jpg" for light in ("day", "night"))
# Fairfax reference points are normalized from the source's 320 x 240 frame.
FAIRFAX_REGIONS = {
    direction: tuple((x * 720 / 320, y * 480 / 240) for x, y in points)
    for direction, points in {
        "Toward camera": ((91, 112), (115, 85), (319, 128), (285, 180)),
        "Away from camera": ((96, 67), (108, 80), (319, 123), (319, 91)),
    }.items()
}
PEKANBARU_REFERENCES = (DESKTOP_REFERENCES / "pekanbaru.jpg",)
# Provisional visual calibration of the straight approaches, before the junction.
PEKANBARU_SECTION_METRES = 32.0
PEKANBARU_REGIONS = {
    direction: tuple((x * 720 / 1280, y * 480 / 720) for x, y in points)
    for direction, points in {
        "Toward camera": ((412, 160), (743, 175), (682, 650), (64, 527)),
        "Away from camera": ((315, 100), (433, 100), (146, 371), (-138, 379)),
    }.items()
}


class CameraView:
    def __init__(self, references=(REFERENCE_PATH,), reference_top=10, landmark_regions=(), optical_flow=False):
        self.detector = cv2.ORB_create(nfeatures=550, edgeThreshold=12, fastThreshold=12)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        self.references = []
        self.reference_top = reference_top
        self.feature_mask = None
        self.flow_references = []
        for path in references:
            reference = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
            if reference is None:
                raise RuntimeError(f"Missing camera calibration reference {path.name}.")
            self.reference_bottom = reference_top + reference.shape[0]
            if landmark_regions:
                self.feature_mask = np.zeros(reference.shape, np.uint8)
                for polygon in landmark_regions:
                    points = np.int32(polygon) - (0, reference_top)
                    cv2.fillPoly(self.feature_mask, [points], 255)
            points, descriptors = self.detector.detectAndCompute(reference, self.feature_mask)
            self.references.append((points, descriptors))
            if optical_flow:
                corners = cv2.goodFeaturesToTrack(reference, 200, 0.01, 6, mask=self.feature_mask)
                if corners is not None and len(corners) >= 12:
                    self.flow_references.append((reference, corners))

    def align(self, frame):
        """Return the frame in calibration coordinates, or None for a changed view."""
        image = frame if frame.shape[:2] == (480, 720) else cv2.resize(frame, (720, 480), interpolation=cv2.INTER_AREA)
        points, descriptors = self.detector.detectAndCompute(
            cv2.cvtColor(image[self.reference_top:self.reference_bottom], cv2.COLOR_BGR2GRAY), self.feature_mask
        )
        fit = None
        if descriptors is not None and len(descriptors) >= 2:
            for ref_points, ref_descriptors in self.references:
                if ref_descriptors is None:
                    continue
                pairs = self.matcher.knnMatch(ref_descriptors, descriptors, k=2)
                matches = [pair[0] for pair in pairs if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance]
                original = np.float32([ref_points[m.queryIdx].pt for m in matches])
                observed = np.float32([points[m.trainIdx].pt for m in matches])
                fit = self.valid_fit(original, observed)
                if fit is not None:
                    break
        if fit is None and self.flow_references:
            gray = cv2.cvtColor(image[self.reference_top:self.reference_bottom], cv2.COLOR_BGR2GRAY)
            fit = self.flow_fit(gray)
        if fit is None:
            return None
        matrix, displacement = fit
        if displacement <= 1.25:
            return frame

        # The match is reference-to-current in the normalized landmark crop.
        # Move its origin back to the full frame before the inverse warp.
        linear = matrix[:, :2]
        origin = np.array([0, self.reference_top])
        matrix[:, 2] += origin - linear @ origin
        height, width = frame.shape[:2]
        scale = np.array([width / 720, height / 480])
        matrix[:, :2] = linear * scale[:, None] / scale
        matrix[:, 2] *= scale
        return cv2.warpAffine(
            frame, matrix, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
            borderMode=cv2.BORDER_REPLICATE,
        )


    @staticmethod
    def valid_fit(original, observed):
        """Keep the same RANSAC consensus and camera-displacement safeguards."""
        if len(original) < 12:
            return None
        matrix, inliers = cv2.estimateAffinePartial2D(original, observed, ransacReprojThreshold=2.5)
        if matrix is None or np.count_nonzero(inliers) < max(10, len(original) * 0.55):
            return None
        anchors = np.float32([[[40, 25], [680, 25], [40, 450], [680, 450]]])
        moved = cv2.transform(anchors, matrix) - anchors
        displacement = float(np.max(np.linalg.norm(moved, axis=2)))
        return (matrix, displacement) if displacement <= 22 else None

    def flow_fit(self, gray):
        """Match reference corners directly, without accumulating frame-to-frame drift."""
        for reference, corners in self.flow_references:
            current, status, error = cv2.calcOpticalFlowPyrLK(
                reference, gray, corners, None, winSize=(21, 21), maxLevel=3)
            if current is None:
                continue
            backward, backward_status, _ = cv2.calcOpticalFlowPyrLK(
                gray, reference, current, None, winSize=(21, 21), maxLevel=3)
            if backward is None:
                continue
            consistent = ((status.ravel() > 0) & (backward_status.ravel() > 0)
                          & (np.linalg.norm(corners - backward, axis=2).ravel() < 0.75)
                          & (error.ravel() < 20))
            original, observed = corners[consistent], current[consistent]
            if len(original) < 12 or np.any(np.ptp(original.reshape(-1, 2), axis=0) < 30):
                continue
            fit = self.valid_fit(original, observed)
            if fit is not None:
                return fit
        return None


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
    def __init__(self, width, height, regions=ROAD_REGIONS, metric_calibrated=True,
                 section_metres=SECTION_METRES, lanes_per_direction=LANES_PER_DIRECTION,
                 lane_counts=None, direction_labels=None, forward_directions=None):
        self.reference_regions = regions
        self.metric_calibrated = metric_calibrated
        self.metres_per_unit = section_metres / SECTION_METRES
        self.lane_counts = {direction: (lane_counts or {}).get(direction, lanes_per_direction)
                            for direction in regions}
        self.lanes_per_direction = max(self.lane_counts.values())
        self.direction_labels = direction_labels or {}
        self.forward_directions = set(("Toward camera",) if forward_directions is None else forward_directions)
        self.regions = {}
        self.count_lines = {}
        self.section_lines = {}
        self.size = None
        self.resize(width, height)
        self.crossings = {direction: deque() for direction in self.regions}
        self.totals = {direction: Counter() for direction in self.regions}
        self.travel_times = {direction: deque() for direction in self.regions}
        self.lane_changes = {direction: Counter() for direction in self.regions}
        self.track_epoch = 0
        self.reset_tracks()

    def resize(self, width, height):
        if self.size == (width, height):
            return
        self.size = width, height
        scale = np.array([width / 720, height / 480], dtype=np.float32)
        for direction, points in self.reference_regions.items():
            lanes = self.lane_count(direction)
            road_plane = np.float32([(0, 0), (lanes, 0), (lanes, SECTION_METRES), (0, SECTION_METRES)])
            polygon = np.float32(points) * scale
            matrix = cv2.getPerspectiveTransform(polygon, road_plane)
            self.regions[direction] = polygon, matrix
            inverse = np.linalg.inv(matrix)
            lines = np.float32([[[0, distance], [lanes, distance]] for distance in
                                (COUNT_LINE_METRES, TRAVEL_START, TRAVEL_END)])
            count, start, end = cv2.perspectiveTransform(lines.reshape(1, -1, 2), inverse).reshape(3, 2, 2).astype(int)
            self.count_lines[direction] = count
            self.section_lines[direction] = start, end

    def lane_count(self, direction):
        return self.lane_counts.get(direction, 0)

    def reset_tracks(self):
        self.track_epoch += 1
        self.history = defaultdict(deque)
        self.armed = {}
        self.counted = set()
        self.lane_readings = {}
        self.active_trips = {}
        self.completed_trips = set()
        self.lane_states = {}
        self.last_lane_change = {}
        self.map_points = {}
        self.slow_since = {}
        self.queues = {}
        self.shockwaves = ShockwaveDetector()

    def observe_lane(self, track_id, direction, lane, lateral, timestamp):
        # A vehicle touching a lane boundary remains ambiguous.
        if not LANE_CHANGE_MARGIN <= lateral - lane <= 1 - LANE_CHANGE_MARGIN:
            if track_id in self.lane_states:
                settled, _, _ = self.lane_states[track_id]
                self.lane_states[track_id] = settled, None, timestamp
            return
        if track_id not in self.lane_states:
            self.lane_states[track_id] = None, lane, timestamp
            return
        settled, candidate, since = self.lane_states[track_id]
        if lane == settled:
            self.lane_states[track_id] = settled, None, timestamp
        elif lane != candidate:
            self.lane_states[track_id] = settled, lane, timestamp
        elif timestamp - since >= LANE_CHANGE_SECONDS:
            if settled is not None and abs(lane - settled) == 1:
                self.lane_changes[direction][settled, lane] += 1
                self.last_lane_change[track_id] = timestamp
            self.lane_states[track_id] = lane, None, timestamp

    def update_queues(self, measurements, timestamp):
        slow_by_lane = defaultdict(list)
        still_slow = {}
        for track_id, (lane_key, speed, progress) in measurements.items():
            if speed > QUEUE_MPH:
                continue
            previous_lane, since = self.slow_since.get(track_id, (lane_key, timestamp))
            if previous_lane != lane_key:
                since = timestamp
            still_slow[track_id] = lane_key, since
            if timestamp - since >= QUEUE_MIN_SECONDS:
                slow_by_lane[lane_key].append(progress)
        self.slow_since = still_slow
        self.queues = {}
        for lane_key, positions in slow_by_lane.items():
            cluster = []
            longest = 0
            spillback = False
            for position in sorted(positions):
                if cluster and position - cluster[-1] > QUEUE_GAP_METRES:
                    cluster = []
                cluster.append(position)
                if len(cluster) >= 2:
                    longest = max(longest, len(cluster))
                    spillback |= cluster[0] <= SPILLBACK_METRES
            if longest:
                self.queues[lane_key] = longest, spillback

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
        start, end = (TRAVEL_START, TRAVEL_END) if direction in self.forward_directions else (-TRAVEL_END, -TRAVEL_START)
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

    def measure(self, tracks, timestamp, ground_points=None):
        counts = {direction: Counter() for direction in self.regions}
        measurements = {}
        lane_speeds = defaultdict(list)
        self.map_points.clear()
        for track_id in list(self.history):
            if timestamp - self.history[track_id][-1][0] > MAX_TRACK_GAP:
                del self.history[track_id]
                self.armed.pop(track_id, None)
                self.active_trips.pop(track_id, None)
                self.lane_states.pop(track_id, None)
                self.last_lane_change.pop(track_id, None)
                self.slow_since.pop(track_id, None)
        for track_id, (when, _, _) in list(self.lane_readings.items()):
            if timestamp - when >= LANE_SECONDS:
                del self.lane_readings[track_id]

        for track_id, group, (x1, _, x2, y2) in tracks:
            point = ground_points.get(track_id) if ground_points is not None else None
            if point is None:
                point = ((x1 + x2) / 2, float(y2))
            for direction, (polygon, matrix) in self.regions.items():
                if cv2.pointPolygonTest(polygon, point, False) < 0:
                    continue
                lateral, distance = cv2.perspectiveTransform(np.float32([[point]]), matrix)[0, 0]
                lane = max(0, min(int(lateral), self.lane_count(direction) - 1))
                lane_key = direction, lane
                counts[direction][group] += 1
                history = self.history[track_id]
                if history and history[-1][1] != direction:
                    history.clear()
                    self.armed.pop(track_id, None)
                    self.lane_readings.pop(track_id, None)
                    self.active_trips.pop(track_id, None)
                    self.lane_states.pop(track_id, None)
                    self.last_lane_change.pop(track_id, None)
                    self.slow_since.pop(track_id, None)
                self.observe_lane(track_id, direction, lane, lateral, timestamp)
                self.map_points[track_id] = direction, float(lateral), float(distance), group
                while history and timestamp - history[0][0] > HISTORY_SECONDS:
                    history.popleft()
                # Receding traffic runs from the near edge toward the far edge.
                position = float(distance) if direction in self.forward_directions else -float(distance)
                self.record_trip(track_id, direction, history, timestamp, position)
                count_line = COUNT_LINE_METRES if direction in self.forward_directions else -COUNT_LINE_METRES
                if track_id not in self.counted:
                    margin = CROSSING_MARGIN_METRES / self.metres_per_unit
                    if position < count_line - margin:
                        self.armed[track_id] = direction
                    elif position > count_line + margin and self.armed.get(track_id) == direction:
                        self.crossings[direction].append((timestamp, lane, group))
                        self.totals[direction][group] += 1
                        self.counted.add(track_id)
                        del self.armed[track_id]
                slopes = [
                    (position - previous_position) / (timestamp - previous_time)
                    * self.metres_per_unit * MPH_PER_METRE_PER_SECOND
                    for previous_time, _, previous_position in history
                    if timestamp - previous_time >= MIN_SPEED_TIME
                ] if self.metric_calibrated else []
                history.append((timestamp, direction, position))
                speed = median(slopes) if len(slopes) >= 2 else None
                if speed is not None and -5 <= speed <= 90:
                    speed = max(0, speed)
                    lane_speeds[lane_key].append((track_id, speed))
                    progress = position if direction in self.forward_directions else SECTION_METRES + position
                    measurements[track_id] = lane_key, speed, progress * self.metres_per_unit
                break

        speeds = {}
        for track_id, (lane_key, speed, _) in measurements.items():
            peers = [
                peer_speed for peer_id, peer_speed in lane_speeds[lane_key]
                if peer_id != track_id and abs(peer_speed - speed) <= 8
            ]
            # Smooth small differences without pulling in vehicles that are
            # clearly traveling at a different speed.
            speeds[track_id] = 0.8 * speed + 0.2 * median(peers) if len(peers) >= 2 else speed
            self.lane_readings[track_id] = timestamp, lane_key, speeds[track_id]

        self.update_queues(measurements, timestamp)
        self.shockwaves.update(measurements, timestamp)
        return counts, speeds
