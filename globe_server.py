"""Local browser front end for the desktop traffic pipeline."""
import argparse
import base64
import json
import mimetypes
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from urllib.parse import urlsplit

import cv2

from camera_calibration import save_override
from globe_cameras import CAMERAS, CAMERA_ORDER
from main import run


WEB = Path(__file__).with_name("web")
LEASE_SECONDS = 12
ASSETS = {
    "/": "index.html",
    "/app.js": "app.js",
    "/styles.css": "styles.css",
    "/earth.jpg": "earth.jpg",
    "/apex.svg": "apex.svg",
    "/BarlowCondensed-Bold.ttf": "BarlowCondensed-Bold.ttf",
}


class CameraWorker:
    def __init__(self, camera, fps, image_size):
        self.camera = camera
        self.stop = threading.Event()
        self.snapshot = {"seq": 0, "status": "Connecting to camera…", "has_images": False}
        self.result = None
        self.raw = None
        self.calibration_preview = None
        args = SimpleNamespace(
            source=camera.url, fps=fps or camera.fps, imgsz=image_size, output=None,
            csv=None, no_display=True, footprints=False, cross_bronx=False, fairfax=False, pekanbaru=False,
        )
        self.args = args
        self.thread = threading.Thread(target=self.process, args=(args,), daemon=True)

    def receive_raw(self, frame):
        self.raw = (monotonic(), cv2.resize(frame, (720, 480), interpolation=cv2.INTER_AREA))

    def recent_frame(self):
        if self.raw is None or monotonic() - self.raw[0] > 10:
            raise ValueError("No recent camera image. Wait for video or retry the connection.")
        return self.raw[1]

    def preview_calibration(self):
        frame = self.recent_frame()
        frame_id = secrets.token_urlsafe(18)
        self.calibration_preview = (frame_id, frame)
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            raise ValueError("Could not prepare the camera image.")
        return {"frame_id": frame_id, "image": base64.b64encode(encoded).decode("ascii"),
                "regions": self.camera.regions,
                "lane_counts": self.camera.lane_counts or {d: self.camera.lanes for d in self.camera.regions},
                "direction_labels": self.camera.direction_labels or {},
                "left_direction": self.camera.left_direction}

    def publish(self, panels, status):
        previous = self.snapshot
        if panels is None:
            waiting = status.startswith(("Waiting for live video", "Connecting to live",
                                         "Live source unavailable. Reconnecting"))
            if waiting and previous.get("has_images"):
                self.snapshot = {**previous, "status": status}
            else:
                self.snapshot = {"seq": previous["seq"], "status": status, "has_images": False}
            return
        images = []
        stats, video, lanes = panels
        # The browser supplies the lane map heading.
        for panel in (video, lanes[30:]):
            ok, jpeg = cv2.imencode(".jpg", panel, [cv2.IMWRITE_JPEG_QUALITY, 81])
            if not ok:
                return
            images.append(base64.b64encode(jpeg).decode("ascii"))
        self.snapshot = {
            "seq": previous["seq"] + 1, "status": status,
            "images": images, "stats": stats, "has_images": True,
        }

    def process(self, args):
        try:
            self.result = run(args, frame_sink=self.publish, stop=self.stop, profile=self.camera, web_stats=True,
                              raw_frame_sink=self.receive_raw)
            if not self.stop.is_set() and "error" not in self.result:
                self.snapshot = {**self.snapshot, "status": "End of recording"}
        except Exception as exc:
            self.result = {"error": str(exc)}
            self.publish(None, str(exc))


class Dashboard:
    def __init__(self, fps, image_size):
        self.fps = fps
        self.image_size = image_size
        self.lock = threading.RLock()
        self.viewer = None
        self.worker = None
        self.camera_id = None
        self.deadline = 0.0
        self.reports = []
        self.stopping = threading.Event()

    def finish_camera(self):
        if self.worker is None:
            return
        worker, self.worker = self.worker, None
        worker.stop.set()
        worker.thread.join()
        self.reports.append((worker.camera, worker.result or {}))

    def finish_session(self):
        self.finish_camera()
        if self.reports:
            print("\nTraffic globe session report", flush=True)
            for camera, report in self.reports:
                print(f"  {camera.city} | {report.get('frames', 0)} frames, "
                      f"{report.get('tracked_frames', 0)} with tracks, "
                      f"{report.get('recovered_ids', 0)} IDs recovered")
                for direction, counts in report.get("crossings", {}).items():
                    changes = report["lane_changes"][direction]
                    label = (camera.direction_labels or {}).get(direction, direction)
                    print(f"    {label}: {counts.get('Car', 0)} cars, "
                          f"{counts.get('Motorbike', 0)} motorbikes, {changes} lane changes")
                if "error" in report:
                    print(f"    {report['error']}")
            print("", flush=True)
        self.reports.clear()
        self.viewer = None

    def expire(self):
        while not self.stopping.wait(1):
            with self.lock:
                if self.viewer is not None and monotonic() >= self.deadline:
                    self.finish_session()

    def action(self, action, viewer, camera_id=None, seq=-1, calibration=None):
        with self.lock:
            if self.viewer is not None and self.viewer != viewer:
                return 409, {"status": "The dashboard is open in another tab."}
            if action == "close":
                if self.viewer == viewer:
                    self.finish_session()
                return 200, {}
            if self.viewer is None and action != "select":
                return 410, {"status": "Camera session expired. Return to the globe and reopen the camera."}
            if action in {"calibration", "recalibrate"}:
                if self.worker is None or camera_id != self.camera_id:
                    return 409, {"status": "The selected camera changed. Reopen Recalibrate."}
                self.deadline = monotonic() + LEASE_SECONDS
                try:
                    if action == "calibration":
                        return 200, self.worker.preview_calibration()
                    preview = self.worker.calibration_preview
                    if not isinstance(calibration, dict) or preview is None or calibration.get("frame_id") != preview[0]:
                        raise ValueError("Reopen Recalibrate to capture a fresh image.")
                    camera = save_override(camera_id, self.worker.camera, calibration, preview[1], self.worker.recent_frame())
                except ValueError as exc:
                    return 422, {"status": str(exc)}
                except OSError:
                    return 500, {"status": "Could not save calibration. Check that the project folder is writable."}
                self.finish_camera()
                CAMERAS[camera_id] = camera
                self.worker = CameraWorker(camera, self.fps, self.image_size)
                self.worker.thread.start()
                self.deadline = monotonic() + LEASE_SECONDS
                return 200, {"status": "Calibration saved. Camera analytics restarted.",
                             "distance_note": camera.public(camera_id)["distance_note"]}
            if action == "select":
                if camera_id is not None and camera_id not in CAMERAS:
                    return 404, {"status": "Unknown camera"}
                self.finish_camera()
                self.camera_id = camera_id
                if camera_id is not None:
                    self.worker = CameraWorker(CAMERAS[camera_id], self.fps, self.image_size)
                    self.worker.thread.start()
            self.viewer = viewer
            self.deadline = monotonic() + LEASE_SECONDS
            state = self.worker.snapshot if self.worker is not None else {"seq": 0, "status": ""}
            if state["seq"] == seq:
                state = {key: value for key, value in state.items() if key not in {"images", "stats"}}
            return 200, state


class WebServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, dashboard):
        super().__init__(("127.0.0.1", port), Handler)
        self.dashboard = dashboard
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.token = secrets.token_urlsafe(32)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        pass

    def send(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def json(self, code, value):
        self.send(code, json.dumps(value).encode(), "application/json")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/cameras":
            self.json(200, {
                "token": self.server.token,
                "cameras": [CAMERAS[camera_id].public(camera_id) for camera_id in CAMERA_ORDER],
            })
        elif path in ASSETS:
            file = WEB / ASSETS[path]
            self.send(200, file.read_bytes(), mimetypes.guess_type(file)[0] or "application/octet-stream")
        else:
            self.json(404, {"status": "Page unavailable"})

    def do_POST(self):
        action = urlsplit(self.path).path.removeprefix("/api/")
        if action not in {"select", "state", "close", "calibration", "recalibrate"}:
            self.json(404, {"status": "Unknown action"})
            return
        if self.headers.get("Origin") != self.server.origin:
            self.json(403, {"status": "Open the dashboard from its terminal URL"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2048:
                raise ValueError("Invalid payload")
            data = json.loads(self.rfile.read(length))
            viewer = data["viewer"]
            if not isinstance(viewer, str) or not 12 <= len(viewer) <= 64:
                raise ValueError("Invalid viewer")
            if data.get("token") != self.server.token:
                self.json(403, {"status": "Reload the dashboard"})
                return
            camera_id = data.get("camera")
            if camera_id is not None and not isinstance(camera_id, str):
                raise ValueError("Invalid camera")
        except (KeyError, ValueError, TypeError):
            self.json(400, {"status": "Invalid request"})
            return
        self.json(*self.server.dashboard.action(action, viewer, camera_id, data.get("seq", -1), data.get("calibration")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--fps", type=int, help="Override each camera's configured processing rate")
    parser.add_argument("--imgsz", type=int, default=768)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if (args.fps is not None and not 1 <= args.fps <= 30) or args.imgsz < 32 or args.imgsz % 32:
        parser.error("Use 1–30 FPS and an image size divisible by 32")
    dashboard = Dashboard(args.fps, args.imgsz)
    with WebServer(args.port, dashboard) as server:
        threading.Thread(target=dashboard.expire, daemon=True).start()
        print(f"Traffic globe running at {server.origin}. Press Ctrl+C to stop.", flush=True)
        if not args.no_browser:
            webbrowser.open(server.origin)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            dashboard.stopping.set()
            with dashboard.lock:
                dashboard.finish_session()


if __name__ == "__main__":
    main()

