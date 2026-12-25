import argparse
import json
import math
import platform
from collections import Counter
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter

import cv2
import numpy as np
from lap import lapjv
from ultralytics import YOLO, __version__ as ultralytics_version

from evaluation_metrics import TrafficReplay, classification_scores, print_summary, traffic_scores, write_csv
from main import TRACKER, VEHICLE_GROUPS, file_frames, reset_tracker
from road_analytics import (
    CameraView, FAIRFAX_REFERENCES, FAIRFAX_REGIONS, PEKANBARU_REFERENCES,
    PEKANBARU_REGIONS, PEKANBARU_SECTION_METRES, RoadAnalytics,
)
from track_identity import TrackIdentity, overlap


REID_TRACKER = Path(__file__).with_name("botsort-reid.yaml").resolve()


def match_boxes(truth, tracks):
    if not truth or not tracks:
        return {}
    iou = np.array([[overlap(box, detected) for _, _, detected in tracks] for _, *box in truth])
    # Prefer the largest set of valid matches, then the greatest overlap.
    weights = (iou >= 0.5) * (len(truth) + len(tracks) + iou)
    _, assignments, _ = lapjv(-weights, extend_cost=True)
    return {
        truth[row][0]: tracks[column][0]
        for row, column in enumerate(assignments)
        if column >= 0 and iou[row, column] >= 0.5
    }


def within(box, roi):
    x = (box[0] + box[2]) / 2
    return roi[0] <= x < roi[2] and roi[1] <= box[3] < roi[3]


def evaluate(samples, labels, tracked=True):
    roi = labels["roi"]
    counts = Counter(tp=0, fp=0, fn=0)
    associations = []
    for key, frame_labels in sorted(labels["frames"].items(), key=lambda item: float(item[0])):
        moment = float(key)
        t, tracks = min(samples, key=lambda sample: abs(sample[0] - moment))
        if abs(t - moment) > 0.05:
            continue
        truth = [entry for entry in frame_labels if within(entry[1:], roi)]
        predictions = [track for track in tracks if within(track[2], roi)]
        matched = match_boxes(truth, predictions)
        counts.update(tp=len(matched), fp=len(predictions) - len(matched), fn=len(truth) - len(matched))
        associations.append((moment, {item[0] for item in truth}, matched))
    result = {
        "boxes": classification_scores(counts["tp"], counts["fp"], counts["fn"]),
        "scored_label_frames": len(associations), "label_frames": len(labels["frames"]),
    }
    if not tracked:
        return result
    eligible = comparisons = switches = 0
    for (t0, truth0, first), (t1, truth1, second) in zip(associations, associations[1:]):
        if t1 - t0 > 1.1:
            continue
        common = first.keys() & second.keys()
        eligible += len(truth0 & truth1)
        comparisons += len(common)
        switches += sum(first[key] != second[key] for key in common)

    occlusion = Counter(labeled_pairs=0, unmatched_pairs=0, preserved_ids=0, id_switches=0)
    for pair in labels.get("occlusion_pairs", []):
        ids = []
        for moment, box in pair["endpoints"]:
            t, tracks = min(samples, key=lambda sample: abs(sample[0] - moment))
            matched = match_boxes([("vehicle", *box)], tracks) if abs(t - moment) <= 0.04 else {}
            ids.append(matched.get("vehicle"))
        occlusion["labeled_pairs"] += 1
        if None in ids:
            occlusion["unmatched_pairs"] += 1
        elif ids[0] == ids[1]:
            occlusion["preserved_ids"] += 1
        else:
            occlusion["id_switches"] += 1
    return {
        **result, "manual_pairs": eligible, "matched_pairs": comparisons,
        "id_switches": switches, "occlusion_pairs": dict(occlusion),
    }


def camera_profile(profile):
    if profile == "bronx":
        return CameraView(), 100, RoadAnalytics
    if profile == "fairfax":
        return (CameraView(FAIRFAX_REFERENCES, reference_top=58), 100,
                lambda w, h: RoadAnalytics(w, h, FAIRFAX_REGIONS, metric_calibrated=False))
    if profile == "pekanbaru":
        return (CameraView(PEKANBARU_REFERENCES), 60, lambda w, h: RoadAnalytics(
            w, h, PEKANBARU_REGIONS, section_metres=PEKANBARU_SECTION_METRES, lanes_per_direction=2
        ))
    if profile is not None:
        raise ValueError(f"Unknown camera profile {profile!r}")
    return None, 0, None


def track_clip(source, profile, config, fps, image_size, use_recovery, label_times=()):
    model = YOLO("yolo26n.pt")
    camera, crop, make_analytics = camera_profile(profile)
    recovery = TrackIdentity() if use_recovery else None
    detector = YOLO("yolo26n.pt") if label_times else None
    detector_warmed = False
    capture = cv2.VideoCapture()
    results = {mode: [] for mode in ("native", "recovery", "detection")}
    timings = {mode: [] for mode in results}
    traffic = {}
    epoch = 0
    was_aligned = True
    options = dict(conf=0.1, imgsz=image_size, classes=list(VEHICLE_GROUPS), device="cpu", verbose=False)
    try:
        for image, timestamp, _, _, _ in file_frames(capture, str(source), fps):
            if camera is not None:
                image = camera.align(image)
                if image is None:
                    if was_aligned:
                        reset_tracker(model)
                        epoch += 1
                        if recovery is not None:
                            recovery.reset()
                        for replay in traffic.values():
                            replay.analytics.reset_tracks()
                    was_aligned = False
                    continue
            was_aligned = True
            height, width = image.shape[:2]
            y_offset = round(height * crop / 480)
            cropped = image[y_offset:]
            if detector is not None and not detector_warmed:
                detector.predict(cropped, **options)
                detector_warmed = True
            start = perf_counter()
            boxes = model.track(cropped, persist=True, tracker=str(config), **options)[0].boxes
            tracks = [
                (track_id, cls, (x1, y1 + y_offset, x2, y2 + y_offset))
                for track_id, cls, (x1, y1, x2, y2) in zip(
                    boxes.id.int().tolist(), boxes.cls.int().tolist(), boxes.xyxy.int().tolist()
                )
            ] if boxes.is_track else []
            native_ms = (perf_counter() - start) * 1000
            timings["native"].append(native_ms)
            frame_tracks = {"native": tracks}
            if recovery is not None:
                start = perf_counter()
                recovered = recovery.assign(tracks, timestamp)
                timings["recovery"].append(native_ms + (perf_counter() - start) * 1000)
                frame_tracks["recovery"] = recovered
            for mode, data in frame_tracks.items():
                scoped = [((epoch, track_id), cls, box) for track_id, cls, box in data]
                results[mode].append((timestamp, scoped))
                if make_analytics is not None:
                    if mode not in traffic:
                        traffic[mode] = TrafficReplay(make_analytics(width, height))
                    traffic[mode].record(timestamp, scoped)
            if detector is not None and any(abs(timestamp - t) <= 0.05 for t in label_times):
                start = perf_counter()
                found = detector.predict(cropped, **options)[0].boxes
                predicted = [
                    (index, None, (x1, y1 + y_offset, x2, y2 + y_offset))
                    for index, (x1, y1, x2, y2) in enumerate(found.xyxy.tolist())
                ]
                timings["detection"].append((perf_counter() - start) * 1000)
                results["detection"].append((timestamp, predicted))
    finally:
        capture.release()
    return results, timings, traffic


def benchmark(labels_path, fps, image_size, clips_dir=None, skip_reid=False):
    labels = json.loads(labels_path.read_text(encoding="utf-8-sig"))["clips"]
    report = {
        "evaluated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fps": fps, "imgsz": image_size,
        "labels_sha256": sha256(labels_path.read_bytes()).hexdigest(),
        "timing": "CPU inference and tracking only. Excludes one detector and five tracker warm-up frames when available.",
        "versions": {"python": platform.python_version(), "opencv": cv2.__version__, "ultralytics": ultralytics_version},
        "inputs": {}, "clips": {},
    }
    for name, spec in labels.items():
        source = (clips_dir or labels_path.parent) / spec.get("video", f"quality-{name}.mp4")
        profile = spec.get("profile", "bronx" if spec.get("cross_bronx", name == "bronx") else None)
        with source.open("rb") as clip:
            checksum = file_digest(clip, "sha256").hexdigest()
        if spec.get("sha256", checksum) != checksum:
            raise ValueError(f"{source} does not match the recording used for these labels")
        report["inputs"][name] = {"video": source.name, "sha256": checksum, "profile": profile}
        native, native_times, native_traffic = track_clip(
            source, profile, TRACKER, fps, image_size, True, tuple(map(float, spec["frames"]))
        )
        measurements = {}
        modes = [
            ("detection", native["detection"], native_times["detection"], None),
            ("bytetrack", native["native"], native_times["native"], native_traffic.get("native")),
            ("motion_recovery", native["recovery"], native_times["recovery"], native_traffic.get("recovery")),
        ]
        if not skip_reid:
            reid, reid_times, reid_traffic = track_clip(source, profile, REID_TRACKER, fps, image_size, False)
            modes.append(("botsort_reid", reid["native"], reid_times["native"], reid_traffic.get("native")))
        for key, samples, durations, replay in modes:
            tracked = key != "detection"
            if not samples:
                if tracked:
                    raise RuntimeError(f"No usable frames from {source}")
                measurements[key] = {
                    "boxes": classification_scores(0, 0, 0), "frames": 0,
                    "scored_label_frames": 0, "label_frames": len(spec["frames"]), "p95_ms": None,
                }
                continue
            warm = (durations[5:] or durations) if tracked else durations
            p95 = quantiles(warm, n=20, method="inclusive")[18] if len(warm) > 1 else warm[0]
            measurements[key] = {
                **evaluate(samples, spec, tracked=tracked), "frames": len(samples),
                "median_ms": round(median(warm), 2), "p95_ms": round(p95, 2),
            }
            if tracked:
                measurements[key]["traffic"] = traffic_scores(spec.get("traffic", {}), replay)
        report["clips"][name] = measurements
        print_summary(name, measurements)
    return report


def main():
    parser = argparse.ArgumentParser(description="Compare ByteTrack, motion recovery, and BoT-SORT ReID.")
    parser.add_argument("labels", type=Path, help="Truth JSON next to the recorded clips")
    parser.add_argument("--output", type=Path, default=Path("tracker-benchmark.json"))
    parser.add_argument("--csv", type=Path, default=Path("evaluation-report.csv"))
    parser.add_argument("--clips-dir", type=Path, help="Override the directory containing the labeled clips")
    parser.add_argument("--skip-reid", action="store_true", help="Skip BoT-SORT for a quicker evaluation")
    parser.add_argument("--fps", type=float, default=6)
    parser.add_argument("--imgsz", type=int, default=960)
    args = parser.parse_args()
    if not math.isfinite(args.fps) or args.fps < 1 or args.imgsz < 32 or args.imgsz % 32:
        parser.error("Use an FPS of at least 1 and an image size divisible by 32")
    cv2.setNumThreads(1)
    try:
        if args.output.resolve() == args.csv.resolve() or args.labels.resolve() in (
            args.output.resolve(), args.csv.resolve()
        ):
            raise ValueError("Use separate files for labels, JSON output, and CSV output")
        result = benchmark(args.labels, args.fps, args.imgsz, args.clips_dir, args.skip_reid)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        write_csv(args.csv, result)
    except (OSError, RuntimeError, ValueError, KeyError, cv2.error) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Saved benchmark to {args.output}")
    print(f"Saved CSV to {args.csv}")


if __name__ == "__main__":
    main()
