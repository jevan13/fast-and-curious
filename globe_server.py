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
        args = SimpleNamespace(
            source=camera.url, fps=fps, imgsz=image_size, output=None,
            csv=None, no_display=True, footprints=False, cross_bronx=False, fairfax=False, pekanbaru=False,
        )
        self.thread = threading.Thread(target=self.process, args=(args,), daemon=True)

    def publish(self, panels, status):
        previous = self.snapshot
        if panels is None:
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
            self.result = run(args, frame_sink=self.publish, stop=self.stop, profile=self.camera, web_stats=True)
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
        self.deadline = 0.0
        self.reports = []
        self.stopping = threading.Event()

    def finish_camera(self):
        if self.worker is None:
            return
        worker, self.worker = self.worker, None
        worker.stop.set()
        worker.thread.join()
        self.reports.append((worker.camera.city, worker.result or {}))

    def finish_session(self):
        self.finish_camera()
        if self.reports:
            print("\nTraffic globe session report", flush=True)
            for name, report in self.reports:
                print(f"  {name} | {report.get('frames', 0)} frames, "
                      f"{report.get('tracked_frames', 0)} with tracks, "
                      f"{report.get('recovered_ids', 0)} IDs recovered")
                for direction, counts in report.get("crossings", {}).items():
                    changes = report["lane_changes"][direction]
                    print(f"    {direction}: {counts.get('Car', 0)} cars, "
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

    def action(self, action, viewer, camera_id=None, seq=-1):
        with self.lock:
            if self.viewer is not None and self.viewer != viewer:
                return 409, {"status": "The dashboard is open in another tab."}
            if action == "close":
                if self.viewer == viewer:
                    self.finish_session()
                return 200, {}
            if self.viewer is None and action != "select":
                return 410, {"status": "Camera session expired. Return to the globe and reopen the camera."}
            if action == "select":
                if camera_id is not None and camera_id not in CAMERAS:
                    return 404, {"status": "Unknown camera"}
                self.finish_camera()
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
        if action not in {"select", "state", "close"}:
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
        self.json(*self.server.dashboard.action(action, viewer, camera_id, data.get("seq", -1)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--fps", type=int, default=5)
    parser.add_argument("--imgsz", type=int, default=768)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.fps <= 30 or args.imgsz < 32 or args.imgsz % 32:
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

