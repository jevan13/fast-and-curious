from collections import deque

import cv2
import numpy as np

from road_analytics import COUNT_LINE_METRES, LANES_PER_DIRECTION, SECTION_METRES, TRAVEL_END, TRAVEL_START


WIDTH = 288
HEIGHT = 480
ROAD_TOP = 88
ROAD_BOTTOM = 437
LANE_WIDTH = 34
ROAD_WIDTH = LANE_WIDTH * LANES_PER_DIRECTION
ROAD_LEFT = (29, 158)
TOWARD = "Toward camera"
AWAY = "Away from camera"
FONT = cv2.FONT_HERSHEY_SIMPLEX
TEXT = (219, 229, 232)
LANE_CHANGE = (70, 185, 255)
CAR = (104, 222, 145)
MOTORBIKE = (255, 210, 87)
ROAD_BACKGROUND = (53, 55, 55)
OCCUPANCY_SECONDS = 30
OCCUPANCY_SEGMENTS = 12
MAX_SAMPLE_GAP = 0.75


class LaneOccupancy:
    def __init__(self, lanes=LANES_PER_DIRECTION):
        self.lanes = lanes
        self.seconds = np.zeros((2, lanes, OCCUPANCY_SEGMENTS))
        self.intervals = deque()
        self.observed_seconds = 0.0
        self.previous = None

    def update(self, points, timestamp):
        if self.previous is not None:
            start, occupied = self.previous
            duration = timestamp - start
            if 0 < duration <= MAX_SAMPLE_GAP:
                self.intervals.append((start, timestamp, occupied))
                self.seconds.flat[occupied] += duration
                self.observed_seconds += duration

        cells = set()
        for direction, lateral, depth, _ in points.values():
            side = 0 if direction == TOWARD else 1
            lane = min(self.lanes - 1, max(0, int(lateral)))
            segment = min(OCCUPANCY_SEGMENTS - 1, max(0, int(depth * OCCUPANCY_SEGMENTS / SECTION_METRES)))
            cells.add((side * self.lanes + lane) * OCCUPANCY_SEGMENTS + segment)
        self.previous = timestamp, list(cells)

        cutoff = timestamp - OCCUPANCY_SECONDS
        while self.intervals and self.intervals[0][0] < cutoff:
            start, end, occupied = self.intervals.popleft()
            trimmed = min(cutoff, end)
            self.seconds.flat[occupied] -= trimmed - start
            self.observed_seconds -= trimmed - start
            if trimmed < end:
                self.intervals.appendleft((trimmed, end, occupied))
        if not self.intervals:
            self.seconds.fill(0)
            self.observed_seconds = 0.0

    def fractions(self):
        if self.observed_seconds <= 0:
            return self.seconds
        return np.clip(self.seconds / self.observed_seconds, 0, 1)


class LaneMap:
    def __init__(self, lanes=LANES_PER_DIRECTION, left_direction=TOWARD, *, lane_counts=None,
                 direction_labels=None, forward_directions=None):
        self.lanes = lanes
        self.directions = (TOWARD, AWAY) if left_direction == TOWARD else (AWAY, TOWARD)
        self.lane_counts = lane_counts if lane_counts is not None else {TOWARD: lanes, AWAY: lanes}
        self.labels = direction_labels or {}
        self.forward_directions = set((TOWARD,) if forward_directions is None else forward_directions)
        self.lane_widths = [ROAD_WIDTH / max(1, self.lane_counts.get(d, 0)) for d in self.directions]
        self.base = np.full((HEIGHT, WIDTH, 3), (25, 25, 24), dtype=np.uint8)
        cv2.putText(self.base, "Bird's-eye lane map", (18, 24), FONT, 0.69, TEXT, 2, cv2.LINE_AA)
        colors = np.array([ROAD_BACKGROUND, (131, 100, 62), (89, 166, 214), (55, 147, 255)])
        self.heat_colors = np.stack([
            np.interp(np.arange(101), (0, 20, 55, 100), colors[:, channel])
            for channel in range(3)
        ], axis=1).astype(np.uint8)
        cv2.putText(self.base, "Occupancy (30s)", (18, 44), FONT, 0.43, TEXT, 1, cv2.LINE_AA)
        cv2.putText(self.base, "0%", (139, 44), FONT, 0.37, TEXT, 1, cv2.LINE_AA)
        self.base[34:44, 162:238] = self.heat_colors[np.linspace(0, 100, 76, dtype=int)]
        cv2.putText(self.base, "100%", (243, 44), FONT, 0.37, TEXT, 1, cv2.LINE_AA)
        for index, left in enumerate(ROAD_LEFT):
            right = left + ROAD_WIDTH
            direction = self.directions[index]
            count = self.lane_counts.get(direction, 0)
            if not count:
                cv2.putText(self.base, "Not in view", (left + 7, 245), FONT, 0.44, TEXT, 1, cv2.LINE_AA)
                continue
            cv2.rectangle(self.base, (left, ROAD_TOP), (right, ROAD_BOTTOM), ROAD_BACKGROUND, cv2.FILLED)
            cv2.rectangle(self.base, (left, ROAD_TOP), (right, ROAD_BOTTOM), (133, 140, 140), 1)
            for lane in range(count):
                x = round(left + lane * self.lane_widths[index])
                cv2.putText(self.base, f"L{lane + 1}", (x + 9, ROAD_TOP - 8), FONT, 0.47, TEXT, 1, cv2.LINE_AA)
                if lane:
                    for y in range(ROAD_TOP + 3, ROAD_BOTTOM - 9, 17):
                        cv2.line(self.base, (x, y), (x, y + 9), (140, 145, 145), 1)
            for depth, color in ((COUNT_LINE_METRES, (255, 210, 50)), (TRAVEL_START, (190, 150, 255)),
                                 (TRAVEL_END, (190, 150, 255))):
                y = self.point(index, 0, depth)[1]
                cv2.line(self.base, (left, y), (right, y), color, 1)
            arrow_x = left - 9
            direction = self.directions[index]
            start, end = (ROAD_TOP, ROAD_TOP + 34) if direction in self.forward_directions else (ROAD_TOP + 34, ROAD_TOP)
            cv2.arrowedLine(self.base, (arrow_x, start), (arrow_x, end), TEXT, 1, tipLength=0.3)
            label = self.labels.get(direction, direction)
            scale = min(0.43, 0.43 * ROAD_WIDTH / max(1, cv2.getTextSize(label, FONT, 0.43, 1)[0][0]))
            label_width = cv2.getTextSize(label, FONT, scale, 1)[0][0]
            cv2.putText(self.base, label, (left + (ROAD_WIDTH - label_width) // 2, 63),
                        FONT, scale, TEXT, 1, cv2.LINE_AA)
        for x, color, label in ((24, CAR, "Car"), (81, MOTORBIKE, "Bike"), (140, LANE_CHANGE, "Lane change")):
            cv2.circle(self.base, (x, 460), 4, color, cv2.FILLED, cv2.LINE_AA)
            cv2.putText(self.base, label, (x + 8, 464), FONT, 0.43, TEXT, 1, cv2.LINE_AA)
        self.road_masks = [
            np.all(self.base[ROAD_TOP:ROAD_BOTTOM, left:left + ROAD_WIDTH] == ROAD_BACKGROUND, axis=2)
            for left in ROAD_LEFT
        ]
        self.reset()

    def reset(self):
        self.trails = {}
        self.occupancy = LaneOccupancy(self.lanes)

    def draw_occupancy(self, panel):
        levels = np.rint(self.occupancy.fractions() * 100).astype(np.uint8)
        for side, left in enumerate(ROAD_LEFT):
            occupancy_side = 0 if self.directions[side] == TOWARD else 1
            count = self.lane_counts.get(self.directions[side], 0)
            if not count:
                continue
            cells = cv2.resize(levels[occupancy_side, :count].T, (ROAD_WIDTH, ROAD_BOTTOM - ROAD_TOP),
                               interpolation=cv2.INTER_NEAREST_EXACT)
            road = panel[ROAD_TOP:ROAD_BOTTOM, left:left + ROAD_WIDTH]
            mask = self.road_masks[side]
            road[mask] = self.heat_colors[cells[mask]]

    def point(self, direction, lateral, depth):
        return (
            round(ROAD_LEFT[direction] + lateral * self.lane_widths[direction]),
            round(ROAD_TOP + depth * (ROAD_BOTTOM - ROAD_TOP) / SECTION_METRES),
        )

    def render(self, analytics=None, timestamp=0):
        panel = self.base.copy()
        if analytics is None:
            cv2.rectangle(panel, (15, 212), (273, 250), (25, 25, 24), cv2.FILLED)
            cv2.putText(panel, "Calibration paused", (60, 236), FONT, 0.54, TEXT, 1, cv2.LINE_AA)
        else:
            self.occupancy.update(analytics.map_points, timestamp)
            self.draw_occupancy(panel)
            for (direction, lane), wave in analytics.shockwaves.waves.items():
                side = self.directions.index(direction)
                depth = wave.progress_m / analytics.metres_per_unit
                if direction not in self.forward_directions:
                    depth = SECTION_METRES - depth
                if 0 <= depth <= SECTION_METRES:
                    start, end = self.point(side, lane, depth), self.point(side, lane + 1, depth)
                    cv2.line(panel, start, end, LANE_CHANGE, 2, cv2.LINE_AA)
                    cv2.putText(panel, "W", (start[0] + 3, start[1] - 4),
                                FONT, 0.35, LANE_CHANGE, 1, cv2.LINE_AA)
            for track_id, trail in list(self.trails.items()):
                if timestamp - trail[-1][0] > 0.8:
                    del self.trails[track_id]
            for track_id, (direction, lateral, depth, group) in analytics.map_points.items():
                index = self.directions.index(direction)
                position = self.point(index, lateral, depth)
                trail = self.trails.setdefault(track_id, deque(maxlen=20))
                if trail and trail[-1][1] != direction:
                    trail.clear()
                trail.append((timestamp, direction, position))
                while timestamp - trail[0][0] > 2:
                    trail.popleft()
                color = CAR if group == "Car" else MOTORBIKE
                if timestamp - analytics.last_lane_change.get(track_id, float("-inf")) < 2:
                    color = LANE_CHANGE
                if len(trail) > 1:
                    points = np.array([point for _, _, point in trail], dtype=np.int32)
                    cv2.polylines(panel, [points], False, color, 1, cv2.LINE_AA)
                cv2.circle(panel, position, 5, (25, 25, 24), cv2.FILLED, cv2.LINE_AA)
                cv2.circle(panel, position, 4, color, cv2.FILLED, cv2.LINE_AA)
                label = str(track_id)
                label_x = min(position[0] + 6, WIDTH - cv2.getTextSize(label, FONT, 0.41, 1)[0][0] - 3)
                label_pos = label_x, position[1] - 3
                cv2.putText(panel, label, label_pos, FONT, 0.41, (16, 16, 16), 3, cv2.LINE_AA)
                cv2.putText(panel, label, label_pos, FONT, 0.41, (255, 255, 255), 1, cv2.LINE_AA)
        return panel
