"""Validate camera geometry and replay recorded clips through the browser pipeline."""
import argparse
import csv
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
from pathlib import Path
import platform
from time import perf_counter

import cv2
import numpy as np
import ultralytics

from globe_cameras import CAMERAS, REFERENCES
from globe_server import CameraWorker
from road_analytics import SECTION_METRES


def evaluate_camera(camera_id, camera, source, fps, image_size, previews=None):
    result = {"camera": camera_id, "city": camera.city, "status": "missing_clip", "target_fps": fps or camera.fps}
    if not source.exists():
        return result
    with source.open("rb") as handle:
        result["clip_sha256"] = file_digest(handle, "sha256").hexdigest()
    calibration = {"regions": camera.regions,
                   "lane_counts": camera.lane_counts or {d: camera.lanes for d in camera.regions},
                   "left_direction": camera.left_direction, "metres": camera.metres,
                   "references": [{"name": p.name, "sha256": sha256(p.read_bytes()).hexdigest()} for p in camera.references]}
    result["calibration"] = calibration
    result["calibration_sha256"] = sha256(json.dumps(calibration, sort_keys=True).encode()).hexdigest()
    analytics = camera.make_analytics(720, 480)
    for direction, (polygon, matrix) in analytics.regions.items():
        if not cv2.isContourConvex(polygon) or abs(cv2.contourArea(polygon)) < 100:
            raise ValueError(f"Invalid polygon for {camera_id}: {direction}")
        if not np.isfinite(matrix).all():
            raise ValueError(f"Invalid homography for {camera_id}: {direction}")
        lanes = analytics.lane_count(direction)
        if not 1 <= lanes <= 6:
            raise ValueError(f"Invalid lane count for {camera_id}: {direction}")
        destinations = np.float32([[[0, 0], [lanes, 0], [lanes, SECTION_METRES], [0, SECTION_METRES]]])
        projected = cv2.perspectiveTransform(polygon.reshape(1, 4, 2), matrix)
        if not np.allclose(projected, destinations, atol=0.01):
            raise ValueError(f"Incorrect projection for {camera_id}: {direction}")
    # The first half may supply reference images. Report only the held-out half.
    capture = cv2.VideoCapture(str(source))
    count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    result.update(clip_frames=count, clip_fps=capture.get(cv2.CAP_PROP_FPS),
                  clip_width=int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
                  clip_height=int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    split = count // 2
    capture.set(cv2.CAP_PROP_POS_FRAMES, split)
    view = camera.make_view()
    total = aligned = 0
    first = None
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        first = frame if first is None else first
        aligned += view.align(frame) is not None
        total += 1
    capture.release()
    if first is None:
        return {**result, "status": "unreadable_clip"}
    moved = cv2.warpAffine(cv2.resize(first, (720, 480)),
                           np.float32([[1, 0, 90], [0, 1, 0]]), (720, 480))
    result.update(status="ok" if aligned / total >= 0.9 else "calibration_unstable", held_out_frames=total, aligned_frames=aligned,
                  alignment_rate=round(aligned / total, 4),
                  large_camera_shift_rejected=view.align(moved) is None)
    worker = CameraWorker(replace(camera, url=str(source)), fps, image_size)
    publish = worker.publish
    frames = visible = mapped = 0
    best = -1

    def observe(panels, status):
        nonlocal frames, visible, mapped, best
        publish(panels, status)
        if panels is None:
            return
        stats, video, lanes = panels
        frames += 1
        current = sum(stats["counts"].values())
        visible += current > 0
        mapped += bool(stats["directions"]) and any(
            sum(direction["counts"].values()) > 0 for direction in stats["directions"]
        )
        if previews is not None and current > best:
            best = current
            previews.mkdir(parents=True, exist_ok=True)
            image = cv2.hconcat([cv2.resize(video, (720, 480)), lanes])
            cv2.imwrite(str(previews / f"{camera_id}.jpg"), image)

    worker.publish = observe
    start = perf_counter()
    worker.process(worker.args)
    duration = perf_counter() - start
    result.update(processed_frames=frames, frames_with_visible_vehicles=visible,
                  frames_with_mapped_tracks=mapped, processing_seconds=round(duration, 3),
                  offline_processing_fps=round(frames / duration, 2), pipeline=worker.result)
    if worker.result and "error" in worker.result:
        result["status"] = "pipeline_error"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("outputs/camera-evaluation.json"))
    parser.add_argument("--csv", type=Path, default=Path("outputs/camera-evaluation.csv"))
    parser.add_argument("--previews", type=Path)
    parser.add_argument("--ids", nargs="*")
    parser.add_argument("--fps", type=int, help="Override the configured camera FPS")
    parser.add_argument("--imgsz", type=int, default=768)
    args = parser.parse_args()
    if (args.fps is not None and not 1 <= args.fps <= 30) or args.imgsz < 32 or args.imgsz % 32:
        parser.error("Use 1-30 FPS and an image size divisible by 32")
    unknown = set(args.ids or ()) - set(CAMERAS)
    if unknown:
        parser.error(f"Unknown cameras: {', '.join(sorted(unknown))}")
    results = []
    for camera_id in args.ids or CAMERAS:
        row = evaluate_camera(camera_id, CAMERAS[camera_id], args.clips_dir / f"{camera_id}.mp4",
                              args.fps, args.imgsz, args.previews)
        results.append(row)
        print(f"{camera_id}: {row['status']}, alignment "
              f"{row.get('aligned_frames', 0)}/{row.get('held_out_frames', 0)}, "
              f"visible vehicles in {row.get('frames_with_visible_vehicles', 0)} frames", flush=True)
    report = {"evaluated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "fps": args.fps, "imgsz": args.imgsz,
              "versions": {"python": platform.python_version(), "opencv": cv2.__version__,
                           "ultralytics": ultralytics.__version__, "device": "cpu"},
              "registry_sha256": sha256((REFERENCES / "profiles.json").read_bytes()).hexdigest(),
              "scope": "Unlabeled pipeline and alignment checks. These are not accuracy scores.",
              "cameras": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    nested = {"pipeline", "calibration"}
    fields = list(dict.fromkeys(key for row in results for key in row if key not in nested)) or ["camera", "status"]
    with args.csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({k: v for k, v in row.items() if k not in nested} for row in results)
    print(f"Saved {args.output} and {args.csv}")


if __name__ == "__main__":
    main()
