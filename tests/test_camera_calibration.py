"""Recalibration persistence, geometry and session isolation."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from camera_calibration import geometry, load_override, save_override
from globe_cameras import CAMERAS
from globe_server import CameraWorker, Dashboard


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.camera = replace(CAMERAS["pekanbaru"], landmark_regions=(), optical_flow=False)
        self.data = {"regions": {d: [list(p) for p in pts] for d, pts in self.camera.regions.items()},
                     "lane_counts": {d: self.camera.lanes for d in self.camera.regions},
                     "left_direction": self.camera.left_direction}
        rng = np.random.default_rng(27)
        self.frame = cv2.GaussianBlur(rng.integers(0, 256, (480, 720, 3), dtype=np.uint8), (5, 5), 0)

    def test_every_preset_can_be_refreshed_without_geometry_changes(self):
        for camera in CAMERAS.values():
            data = {"regions": {d: [list(p) for p in pts] for d, pts in camera.regions.items()},
                    "lane_counts": camera.lane_counts or {d: camera.lanes for d in camera.regions},
                    "left_direction": camera.left_direction}
            geometry(camera, data)

    def test_refresh_survives_reload_and_retains_distance_scale(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            camera = save_override("pekanbaru", self.camera, self.data, self.frame, self.frame, root)
            self.assertEqual(camera.metres, self.camera.metres)
            loaded = load_override("pekanbaru", self.camera, root)
            self.assertEqual(loaded.regions, self.data["regions"])
            self.assertEqual(loaded.references, camera.references)
            self.assertIsNotNone(loaded.make_view().align(self.frame))

    def test_geometry_edit_clears_physical_scale(self):
        with TemporaryDirectory() as folder:
            data = deepcopy(self.data)
            direction = next(iter(data["regions"]))
            data["regions"][direction] = [[x + 5, y] for x, y in data["regions"][direction]]
            camera = save_override("pekanbaru", self.camera, data, self.frame, self.frame, Path(folder))
            self.assertIsNone(camera.metres)
            self.assertFalse(camera.make_analytics(720, 480).metric_calibrated)
            self.assertIsNone(load_override("pekanbaru", self.camera, Path(folder)).metres)

    def test_failed_reference_does_not_replace_saved_calibration(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            camera = save_override("pekanbaru", self.camera, self.data, self.frame, self.frame, root)
            metadata = root / "pekanbaru" / "profile.json"
            before = metadata.read_bytes()
            shifted = cv2.warpAffine(self.frame, np.float32([[1, 0, 90], [0, 1, 0]]), (720, 480))
            with self.assertRaisesRegex(ValueError, "view changed"):
                save_override("pekanbaru", camera, self.data, self.frame, shifted, root)
            self.assertEqual(metadata.read_bytes(), before)
            self.assertEqual(len(list(metadata.parent.glob("reference-*.png"))), 1)

    def test_dark_featureless_image_is_rejected(self):
        with TemporaryDirectory() as folder, self.assertRaisesRegex(ValueError, "landmarks"):
            save_override("pekanbaru", self.camera, self.data, np.zeros_like(self.frame), self.frame, Path(folder))

    def test_repeated_refresh_bounds_reference_storage(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            camera = self.camera
            for _ in range(5):
                camera = save_override("pekanbaru", camera, self.data, self.frame, self.frame, root)
            self.assertEqual(len(camera.references), 3)
            self.assertEqual(len(list((root / "pekanbaru").glob("reference-*.png"))), 3)

    def test_invalid_geometry_is_rejected(self):
        for value in [float("nan"), True, 2000]:
            data = deepcopy(self.data)
            data["regions"][next(iter(data["regions"]))][0][0] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                geometry(self.camera, data)
        data = deepcopy(self.data)
        data["regions"][next(iter(data["regions"]))] = [[10, 10]] * 4
        with self.assertRaises(ValueError):
            geometry(self.camera, data)

    def test_corrupt_local_file_falls_back_to_preset(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder) / "pekanbaru"
            directory.mkdir()
            (directory / "profile.json").write_text("{bad json")
            with self.assertWarns(UserWarning):
                self.assertIs(load_override("pekanbaru", self.camera, Path(folder)), self.camera)

    def test_override_for_changed_source_is_ignored(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            save_override("pekanbaru", self.camera, self.data, self.frame, self.frame, root)
            other = replace(self.camera, url="https://example.test/other.m3u8")
            with self.assertWarns(UserWarning):
                self.assertIs(load_override("pekanbaru", other, root), other)

    def test_stale_camera_image_cannot_be_used(self):
        worker = CameraWorker(self.camera, 5, 768)
        worker.raw = (monotonic() - 11, self.frame)
        with self.assertRaisesRegex(ValueError, "recent camera"):
            worker.preview_calibration()

    def test_recalibration_is_bound_to_camera_viewer_and_preview(self):
        dashboard = Dashboard(None, 768)
        dashboard.viewer = "current-viewer-123"
        dashboard.camera_id = "pekanbaru"
        dashboard.worker = CameraWorker(self.camera, None, 768)
        dashboard.worker.receive_raw(self.frame)
        self.assertEqual(dashboard.action("calibration", "other-viewer-123", "pekanbaru")[0], 409)
        self.assertEqual(dashboard.action("calibration", dashboard.viewer, "bandung")[0], 409)
        code, preview = dashboard.action("calibration", dashboard.viewer, "pekanbaru")
        self.assertEqual(code, 200)
        self.assertIn("image", preview)
        self.assertEqual(dashboard.action("recalibrate", dashboard.viewer, "pekanbaru", calibration={"frame_id": "wrong"})[0], 422)

    def test_apply_restarts_only_selected_worker_and_keeps_previous_report(self):
        dashboard = Dashboard(None, 768)
        dashboard.viewer = "current-viewer-123"
        dashboard.camera_id = "pekanbaru"
        previous = CameraWorker(self.camera, None, 768)
        previous.thread = Mock()
        previous.result = {"frames": 30, "crossings": {}, "lane_changes": {}}
        previous.receive_raw(self.frame)
        dashboard.worker = previous
        _, preview = dashboard.action("calibration", dashboard.viewer, "pekanbaru")
        refreshed = replace(self.camera, crop=59)
        with patch.dict(CAMERAS), patch("globe_server.save_override", return_value=refreshed), patch("globe_server.CameraWorker") as factory:
            code, _ = dashboard.action("recalibrate", dashboard.viewer, "pekanbaru",
                                      calibration={**self.data, "frame_id": preview["frame_id"]})
            self.assertEqual(code, 200)
            self.assertTrue(previous.stop.is_set())
            factory.return_value.thread.start.assert_called_once()
            self.assertEqual(dashboard.reports[0][1]["frames"], 30)
            self.assertIs(CAMERAS["pekanbaru"], refreshed)


if __name__ == "__main__":
    unittest.main()
