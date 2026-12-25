"""Deterministic traffic-metric checks, independent of detector accuracy."""
import unittest
from unittest.mock import Mock
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

from globe_cameras import CAMERAS
from lane_map import LaneMap, LaneOccupancy
from road_analytics import CameraView, RoadAnalytics, SECTION_METRES, speed_summary
from shockwave import upstream_fit

T = "Toward camera"
A = "Away from camera"


def regions():
    return {T: ((0, 0), (100, 0), (100, 400), (0, 400)),
            A: ((200, 0), (300, 0), (300, 400), (200, 400))}


def box_for(analytics, direction, lane, depth):
    polygon, matrix = analytics.regions[direction]
    x, y = cv2.perspectiveTransform(np.float32([[[lane + 0.5, depth]]]),
                                   np.linalg.inv(matrix))[0, 0]
    return float(x - 3), float(y - 10), float(x + 3), float(y)


class TrafficMetricsTests(unittest.TestCase):
    def test_all_profiles_have_valid_maps(self):
        self.assertEqual(len(CAMERAS), 28)
        for camera_id, camera in CAMERAS.items():
            with self.subTest(camera=camera_id):
                camera.make_view()
                a = camera.make_analytics(720, 480)
                counts = camera.lane_counts or {d: camera.lanes for d in camera.regions}
                lane_map = LaneMap(camera.lanes, camera.left_direction, lane_counts=counts,
                                   direction_labels=camera.direction_labels,
                                   forward_directions=camera.forward_directions)
                for n, d in enumerate(a.regions):
                    a.measure([(n, "Car", box_for(a, d, 0, SECTION_METRES / 2))], n)
                    self.assertIn(n, a.map_points)
                self.assertEqual(lane_map.render(a, 1).shape, (480, 288, 3))

    def test_unequal_lane_projection(self):
        a = RoadAnalytics(720, 480, regions(), lane_counts={T: 2, A: 4})
        for d, count in [(T, 2), (A, 4)]:
            for lane in range(count):
                a.measure([(1, "Car", box_for(a, d, lane, 30))], 0)
                self.assertAlmostEqual(a.map_points[1][1], lane + 0.5, places=4)

    def test_crossings_are_not_duplicated(self):
        for direction in [T, A]:
            a = RoadAnalytics(720, 480, regions())
            depths = [10, 25, 40, 48, 55] if direction == T else [55, 48, 40, 25, 10]
            for n, depth in enumerate(depths):
                a.measure([(1, "Car", box_for(a, direction, 0, depth))], n * 0.2)
            self.assertEqual(a.totals[direction]["Car"], 1)
            self.assertEqual(a.flow(1)[direction][0, "Car"], 1)

    def test_travel_time(self):
        for direction in [T, A]:
            a = RoadAnalytics(720, 480, regions())
            for n in range(31):
                depth = n * 2 if direction == T else SECTION_METRES - n * 2
                a.measure([(1, "Car", box_for(a, direction, 0, depth))], n * 0.2)
            self.assertAlmostEqual(a.travel_summary(7)[direction][0], SECTION_METRES * .64 / 10, places=3)

    def test_lane_change_dwell_and_jitter(self):
        a = RoadAnalytics(720, 480, regions())
        for time in [0, .4, .8]:a.observe_lane(1, T, 0, .5, time)
        a.observe_lane(1, T, 1, 1.5, 1)
        a.observe_lane(1, T, 0, .5, 1.2)
        self.assertFalse(a.lane_changes[T])
        for time in [2, 2.4, 2.8]:a.observe_lane(1, T, 1, 1.5, time)
        self.assertEqual(a.lane_changes[T][0, 1], 1)

    def test_one_way_map(self):
        a = RoadAnalytics(720, 480, {A: regions()[A]}, lane_counts={A: 3})
        lane_map = LaneMap(3, A, lane_counts={A: 3})
        a.measure([(1, "Car", box_for(a, A, 1, 30))], 0)
        self.assertNotIn(T, a.regions)
        lane_map.render(a, 0)
        lane_map.render(a, .5)
        self.assertEqual(lane_map.lane_counts.get(T, 0), 0)

    def test_queue_and_spillback(self):
        a = RoadAnalytics(720, 480, regions())
        readings = {1: ((T, 0), 3, 4), 2: ((T, 0), 3, 12)}
        a.update_queues(readings, 0)
        a.update_queues(readings, 1)
        self.assertEqual(a.queues[T, 0], (2, True))

    def test_occupancy_weights_time(self):
        occupancy = LaneOccupancy(3)
        points = {1: (A, 1.5, 20, "Car")}
        occupancy.update(points, 0)
        occupancy.update(points, .5)
        self.assertEqual(float(occupancy.fractions().max()), 1)
        occupancy.update({}, 1)
        occupancy.update({}, 1.5)
        self.assertAlmostEqual(float(occupancy.fractions().max()), 2 / 3)

    def test_speed_distribution(self):
        middle, count, status, p85, bins = speed_summary([5, 10, 20, 40])
        self.assertEqual(middle, 15)
        self.assertEqual(count, 4)
        self.assertEqual(bins, (2, 1, 1))

    def test_metric_speed_from_projection(self):
        a = RoadAnalytics(720, 480, regions())
        for n in range(11):
            a.measure([(1, "Car", box_for(a, T, 0, 10 + n * 2))], n * .2)
        self.assertAlmostEqual(a.lane_readings[1][2], 10 * 3600 / 1609.344, places=3)

    def test_nonmetric_view_has_no_physical_speed(self):
        a = RoadAnalytics(720, 480, regions(), metric_calibrated=False)
        for n in range(11):
            a.measure([(1, "Car", box_for(a, T, 0, 10 + n * 2))], n * .2)
        self.assertFalse(a.lane_readings)
        self.assertFalse(a.queues)

    def test_stream_wait_preserves_last_frame(self):
        from globe_server import CameraWorker
        worker = CameraWorker(CAMERAS["tracy-i205"], None, 768)
        worker.publish(({"counts": {"Car": 0, "Motorbike": 0}, "directions": []},
                        np.zeros((480, 720, 3), np.uint8), np.zeros((480, 288, 3), np.uint8)), "")
        before = worker.snapshot["seq"]
        worker.publish(None, "Waiting for live video...")
        self.assertTrue(worker.snapshot["has_images"])
        self.assertEqual(worker.snapshot["seq"], before)
        worker.publish(None, "Camera connection failed")
        self.assertFalse(worker.snapshot["has_images"])

    def test_optical_flow_corrects_shake_and_rejects_large_pan(self):
        rng = np.random.default_rng(17)
        reference = cv2.GaussianBlur(rng.integers(0, 256, (480, 720), dtype=np.uint8), (5, 5), 0)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "reference.png"
            cv2.imwrite(str(path), reference[20:440])
            view = CameraView([path], reference_top=20, optical_flow=True)
            # Exercise the fallback when ORB cannot find usable descriptors.
            view.detector = Mock()
            view.detector.detectAndCompute.return_value = ([], None)
            small = cv2.warpAffine(reference, np.float32([[1, 0, 5], [0, 1, 3]]), (720, 480))
            aligned = view.align(cv2.cvtColor(small, cv2.COLOR_GRAY2BGR))
            self.assertIsNotNone(aligned)
            error = np.mean(np.abs(aligned[30:430, 100:620, 0].astype(float) - reference[30:430, 100:620]))
            self.assertLess(error, 1)
            large = cv2.warpAffine(reference, np.float32([[1, 0, 90], [0, 1, 3]]), (720, 480))
            self.assertIsNone(view.align(cv2.cvtColor(large, cv2.COLOR_GRAY2BGR)))

    def test_upstream_wave(self):
        wave = upstream_fit([(1, 0, 30), (2, 2, 26), (3, 4, 22)], 4)
        self.assertIsNotNone(wave)
        self.assertAlmostEqual(wave.speed_mps, -2)


if __name__ == "__main__":
    unittest.main()
