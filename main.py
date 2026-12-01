import argparse
import math
import sys
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit

import cv2
import numpy as np
from ultralytics import YOLO

from live_capture import LatestCapture
from road_analytics import CameraView, LANES_PER_DIRECTION, RoadAnalytics


VEHICLE_GROUPS = {2: "Car", 3: "Motorbike", 5: "Car", 7: "Car"}
COLORS = {"Car": (80, 230, 80), "Motorbike": (0, 220, 255)}
TRACKER = Path(__file__).with_name("bytetrack.yaml").resolve()
DEFAULT_STREAM = "https://s52.nysdot.skyvdn.com/rtplive/R11_020/playlist.m3u8"
DEFAULT_LIVE_FPS = 6
DEFAULT_LIVE_IMAGE_SIZE = 960
DEFAULT_CLIP_IMAGE_SIZE = 640


def draw_panel(frame, rows, x, max_width, accent=(235, 235, 235)):
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.43
    width = max(cv2.getTextSize(row, font, scale, 1)[0][0] for row in rows)
    if width > max_width - 14:
        scale *= (max_width - 14) / width
    width = min(max_width, width + 14)
    cv2.rectangle(frame, (x, 8), (x + width, 15 + len(rows) * 17), (25, 25, 25), cv2.FILLED)
    for index, row in enumerate(rows):
        cv2.putText(frame, row, (x + 7, 24 + index * 17), font, scale,
                    accent if index == 0 else (235, 235, 235), 1, cv2.LINE_AA)


def annotate(frame, boxes, analytics, timestamp, y_offset=0):
    counts = dict.fromkeys(COLORS, 0)
    tracks = []
    if boxes is not None and boxes.is_track:
        tracks = [
            (track_id, VEHICLE_GROUPS[class_id], (x1, y1 + y_offset, x2, y2 + y_offset))
            for track_id, class_id, (x1, y1, x2, y2) in zip(
                boxes.id.int().tolist(), boxes.cls.int().tolist(), boxes.xyxy.int().tolist()
            )
        ]
    speeds = {}
    if analytics is not None:
        direction_counts, speeds = analytics.measure(tracks, timestamp)
        lanes, directions = analytics.speed_summaries()
        flow = analytics.flow(timestamp)
        travel = analytics.travel_summary(timestamp)
        for section in analytics.section_lines.values():
            for endpoints in section:
                cv2.line(frame, tuple(endpoints[0]), tuple(endpoints[1]), (190, 150, 255), 1)
        for endpoints in analytics.count_lines.values():
            cv2.line(frame, tuple(endpoints[0]), tuple(endpoints[1]), (255, 210, 50), 2)

    font = cv2.FONT_HERSHEY_SIMPLEX
    for track_id, group, (x1, y1, x2, y2) in tracks:
        counts[group] += 1
        color = COLORS[group]
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        label = f"{group} #{track_id}"
        if track_id in speeds:
            label += f" | ~{speeds[track_id]:.0f} mph"
        (text_width, text_height), baseline = cv2.getTextSize(label, font, 0.5, 1)
        label_x = max(0, min(x1, frame.shape[1] - text_width - 6))
        label_y = max(text_height + 3, y1 - baseline - 3)
        cv2.rectangle(
            frame, (label_x, label_y - text_height - 3),
            (label_x + text_width + 6, label_y + baseline), (25, 25, 25), cv2.FILLED,
        )
        cv2.putText(frame, label, (label_x + 3, label_y), font, 0.5, color, 1, cv2.LINE_AA)

    if analytics is None:
        draw_panel(frame, [f"{group}s: {count}" for group, count in counts.items()], 8, frame.shape[1] - 16)
    else:
        width = frame.shape[1] // 2
        for index, (direction, group_counts) in enumerate(direction_counts.items()):
            rows = []
            recent = flow[direction]
            total = sum(analytics.totals[direction].values())
            status = "No speed data"
            distribution = "Speed bins: --"
            if direction in directions:
                _, count, status, p85, bins = directions[direction]
                distribution = f"<15 / 15-34 / 35+ mph: {bins[0]}/{bins[1]}/{bins[2]}  P85 {p85:.0f}"
                status = f"{status} (n={count})"
            rows.append(f"{direction} | {status}")
            rows.append(f"Visible: {group_counts['Car']} cars / {group_counts['Motorbike']} bikes  Total passed: {total}")
            if direction in travel:
                middle, p90, count = travel[direction]
                rows.append(f"Travel time (5m): {middle:.1f}s median / {p90:.1f}s P90 (n={count})")
            else:
                rows.append("Travel time (5m): awaiting completed trips")
            rows.append(distribution)
            for lane in range(LANES_PER_DIRECTION):
                cars, bikes = (recent[lane, group] for group in COLORS)
                label = f"L{lane + 1}  {cars}C/{bikes}B crossed (60s)"
                if (direction, lane) in lanes:
                    speed, count, lane_status, _, _ = lanes[direction, lane]
                    label += f" | {speed:.0f} mph, {lane_status} ({count})"
                else:
                    label += " | -- mph"
                rows.append(label)
            accent = (100, 140, 255) if status.startswith("Congested") else (130, 230, 245)
            draw_panel(frame, rows, width * index + 8, width - 16, accent)
    return len(tracks)


def file_frames(capture, source, target_fps):
    capture.open(source)
    ok, frame = capture.read()
    if not ok:
        raise RuntimeError(f"Could not read video file {source!r}. Check that it exists and plays locally.")
    source_fps = capture.get(cv2.CAP_PROP_FPS)
    if not math.isfinite(source_fps) or source_fps <= 0:
        source_fps = 30.0
    fps = min(source_fps, target_fps or source_fps)
    index = processed = 0
    while ok:
        yield frame, index / source_fps, fps, 0, ""
        processed += 1
        next_index = round(processed * source_fps / fps)
        while ok and index < next_index:
            ok = capture.grab()
            index += 1
        if ok:
            ok, frame = capture.retrieve()


def live_frames(capture, target_fps):
    sequence = 0
    next_at = 0.0
    received_at = monotonic()
    while True:
        packet, status, failed = capture.snapshot()
        if failed:
            raise RuntimeError(
                "Live source unavailable after reconnecting. Check the network or camera access, "
                "try another source, or run main.py traffic.mp4."
            )
        now = monotonic()
        if packet is not None and packet.sequence != sequence and now >= next_at:
            sequence = packet.sequence
            received_at = now
            fps = min(target_fps, packet.fps)
            next_at = max((next_at or now) + 1 / fps, now)
            yield packet.frame, packet.timestamp, fps, packet.generation, ""
        else:
            if not status and now - received_at > 2:
                status = "Waiting for live video..."
            yield None, 0, 0, 0, status
            sleep(0.03)


def reset_tracker(model):
    for tracker in getattr(model.predictor, "trackers", ()):
        tracker.reset()


def run(args):
    cv2.setNumThreads(1)
    source = args.source if args.source is not None else DEFAULT_STREAM
    if source.isdecimal():
        source = int(source)
    is_stream = isinstance(source, str) and urlsplit(source).scheme.lower() in {
        "rtsp", "rtsps", "http", "https",
    }
    is_live = is_stream or isinstance(source, int)
    if args.output and isinstance(source, str) and not is_stream:
        input_path = Path(source)
        if input_path.resolve() == args.output.resolve() or (
            input_path.exists() and args.output.exists() and input_path.samefile(args.output)
        ):
            raise RuntimeError("Choose an output path different from the input video.")

    view = CameraView() if source == DEFAULT_STREAM or args.cross_bronx else None
    capture = LatestCapture(source) if is_live else cv2.VideoCapture()
    inputs = live_frames(capture, args.fps or DEFAULT_LIVE_FPS) if is_live else file_frames(capture, source, args.fps)
    image_size = args.imgsz or (DEFAULT_LIVE_IMAGE_SIZE if is_live else DEFAULT_CLIP_IMAGE_SIZE)
    writer = None
    display = not args.no_display
    window_open = False
    frames = 0
    frames_with_tracks = 0
    reason = "End of video."
    model = None
    analytics = None
    previous_generation = None
    calibrated = False
    status_canvas = np.zeros((240, 640, 3), dtype=np.uint8)
    displayed_status = ""
    try:
        for frame, timestamp, fps, generation, status in inputs:
            if status:
                previous_generation = None
            if frame is not None:
                height, width = frame.shape[:2]
                if model is None:
                    model = YOLO("yolo26n.pt")
                    if view is not None:
                        analytics = RoadAnalytics(width, height)
                    if args.output:
                        output_size = width, height
                        writer = cv2.VideoWriter(str(args.output), cv2.VideoWriter_fourcc(*"mp4v"), fps, output_size)
                        if not writer.isOpened():
                            raise RuntimeError(f"Could not open the output video for writing: {args.output}")
                aligned = view is None or view.check(frame)
                if generation != previous_generation or calibrated != aligned:
                    reset_tracker(model)
                    if analytics is not None:
                        analytics.reset_tracks()
                if analytics is not None:
                    analytics.resize(width, height)
                previous_generation, calibrated = generation, aligned
                if aligned:
                    # The skyline is above the calibrated road and adds pixels
                    # to every YOLO pass. Keep road detail at the same input size.
                    y_offset = round(height * 100 / 480) if analytics is not None else 0
                    result = model.track(
                        frame[y_offset:], persist=True, tracker=str(TRACKER), conf=0.1, imgsz=image_size,
                        classes=list(VEHICLE_GROUPS), device="cpu", verbose=False,
                    )[0]
                    frames_with_tracks += annotate(frame, result.boxes, analytics, timestamp, y_offset) > 0
                else:
                    cv2.rectangle(frame, (8, 8), (435, 40), (25, 25, 25), cv2.FILLED)
                    cv2.putText(frame, "Camera view changed or unclear. Analytics paused.",
                                (16, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 1, cv2.LINE_AA)
                frames += 1
                if writer is not None:
                    writer.write(frame if (width, height) == output_size else cv2.resize(frame, output_size))
            if display:
                try:
                    if frame is not None:
                        cv2.imshow("Traffic analytics", frame)
                        window_open = True
                        displayed_status = ""
                    elif status and status != displayed_status:
                        status_canvas.fill(0)
                        cv2.putText(status_canvas, status, (20, 120), cv2.FONT_HERSHEY_SIMPLEX,
                                    0.6, (255, 255, 255), 1, cv2.LINE_AA)
                        cv2.imshow("Traffic analytics", status_canvas)
                        window_open = True
                        displayed_status = status
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        reason = "Stopped by user."
                        break
                except cv2.error:
                    if args.output is None:
                        raise RuntimeError("OpenCV display unavailable. Use --no-display --output output.mp4.") from None
                    print("OpenCV display unavailable. Continuing to write the output video.", file=sys.stderr)
                    display = False
    except KeyboardInterrupt:
        reason = "Stopped by user."
    finally:
        if is_live:
            capture.close()
        else:
            capture.release()
        if writer is not None:
            writer.release()
        if window_open:
            cv2.destroyAllWindows()

    print(f"{reason} Processed {frames} frames, {frames_with_tracks} with tracked vehicles.")
    if args.output and frames:
        print(f"Saved annotated video to {args.output}")


def main():
    parser = argparse.ArgumentParser(description="Detect and track vehicles on CPU.")
    parser.add_argument(
        "source", nargs="?",
        help="Video path, direct stream URL, or webcam index (default: Cross Bronx Expressway live feed)",
    )
    parser.add_argument(
        "--fps", type=float,
        help=f"Maximum processing FPS (default: {DEFAULT_LIVE_FPS} for live inputs, source FPS for files)",
    )
    parser.add_argument(
        "--imgsz", type=int,
        help=f"YOLO input size (default: {DEFAULT_LIVE_IMAGE_SIZE} live, {DEFAULT_CLIP_IMAGE_SIZE} for files)",
    )
    parser.add_argument("--output", type=Path, help="Save annotated frames to an MP4 file")
    parser.add_argument("--cross-bronx", action="store_true", help="Apply the Arthur Avenue calibration to a recording")
    parser.add_argument("--no-display", action="store_true", help="Skip the OpenCV preview window")
    args = parser.parse_args()
    if args.fps is not None and (not math.isfinite(args.fps) or args.fps < 1):
        parser.error("--fps must be a finite number of at least 1")
    if args.imgsz is not None and (args.imgsz < 32 or args.imgsz % 32):
        parser.error("--imgsz must be a positive multiple of 32")
    if args.no_display and not args.output:
        parser.error("--no-display requires --output")
    if args.output and args.output.suffix.lower() != ".mp4":
        parser.error("--output must end in .mp4")
    try:
        run(args)
    except (OSError, RuntimeError, ValueError, cv2.error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
