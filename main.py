import argparse
import math
import sys
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit

import cv2
import numpy as np
from ultralytics import YOLO

from lane_map import LaneMap
from live_capture import LatestCapture
from road_analytics import (
    CameraView, FAIRFAX_REFERENCES, FAIRFAX_REGIONS, PEKANBARU_REFERENCES, PEKANBARU_REGIONS,
    PEKANBARU_SECTION_METRES, RoadAnalytics,
)
from session_history import SessionHistory
from track_identity import TrackIdentity
from vehicle_footprint import footprint_from_contour


VEHICLE_GROUPS = {2: "Car", 3: "Motorbike", 5: "Car", 7: "Car"}
COLORS = {"Car": (80, 230, 80), "Motorbike": (0, 220, 255)}
TRACKER = Path(__file__).with_name("bytetrack.yaml").resolve()
LIVE_TRACKER = TRACKER.with_name("bytetrack-live.yaml")
DEFAULT_STREAM = "https://cctv.pekanbaru.go.id/hls/cam-10.200.16.4/index.m3u8"
FAIRFAX_STREAM = "https://media-sfs5.vdotcameras.com/rtplive/NO0328/playlist_sfm4s.m3u8"
CROSS_BRONX_STREAM = "https://s52.nysdot.skyvdn.com/rtplive/R11_020/playlist.m3u8"
DEFAULT_LIVE_FPS = 6
DEFAULT_LIVE_IMAGE_SIZE = 960
DEFAULT_CLIP_IMAGE_SIZE = 640
PREVIEW_HEIGHT = 600
ANALYTICS_WIDTH = 520
WINDOW_WIDTH = 1600
WINDOW_TITLE = "Traffic analytics"


def draw_panel(frame, rows, y, accent=(235, 235, 235)):
    font = cv2.FONT_HERSHEY_SIMPLEX
    x = 16
    max_width = frame.shape[1] - x * 2
    bottom = y + 16 + len(rows) * 23
    cv2.rectangle(frame, (x, y), (x + max_width, bottom), (38, 38, 38), cv2.FILLED)
    for index, row in enumerate(rows):
        scale = 0.70 if index == 0 else 0.62
        thickness = 2 if index == 0 else 1
        width = cv2.getTextSize(row, font, scale, thickness)[0][0]
        if width > max_width - 26:
            scale *= (max_width - 26) / width
        cv2.putText(frame, row, (x + 13, y + 24 + index * 23), font, scale,
                    accent if index == 0 else (248, 248, 248), thickness, cv2.LINE_AA)
    return bottom + 12


def annotate(frame, boxes, analytics, timestamp, y_offset=0, session=None, identity=None, masks=None, panel=None,
             road_only=False, show_unconfirmed=False, stats=None):
    counts = dict.fromkeys(COLORS, 0)
    detections = []
    unconfirmed = []
    if boxes is not None and boxes.is_track:
        detections = [
            (track_id, class_id, (x1, y1 + y_offset, x2, y2 + y_offset))
            for track_id, class_id, (x1, y1, x2, y2) in zip(
                boxes.id.int().tolist(), boxes.cls.int().tolist(), boxes.xyxy.int().tolist()
            )
        ]
    elif show_unconfirmed and boxes is not None:
        unconfirmed = [
            (None, VEHICLE_GROUPS[class_id], (x1, y1 + y_offset, x2, y2 + y_offset))
            for class_id, score, (x1, y1, x2, y2) in zip(
                boxes.cls.int().tolist(), boxes.conf.tolist(), boxes.xyxy.int().tolist()
            )
            if score >= 0.25
        ]
    if road_only and analytics is not None:
        def on_road(detection):
            x1, _, x2, y2 = detection[2]
            return any(cv2.pointPolygonTest(polygon, ((x1 + x2) / 2, float(y2)), False) >= 0
                       for polygon, _ in analytics.regions.values())

        kept = [
            index for index, detection in enumerate(detections) if on_road(detection)
        ]
        if masks is not None and len(masks) == len(detections):
            masks = [masks[index] for index in kept]
        detections = [detections[index] for index in kept]
        unconfirmed = [detection for detection in unconfirmed if on_road(detection)]
    if identity is not None:
        detections = identity.assign(detections, timestamp)
    tracks = [(track_id, VEHICLE_GROUPS[class_id], coords) for track_id, class_id, coords in detections]
    footprints = {}
    if masks is not None and len(masks) == len(tracks):
        for (track_id, _, _), contour in zip(tracks, masks):
            footprint = footprint_from_contour(contour, y_offset)
            if footprint is not None:
                footprints[track_id] = footprint
    speeds = {}
    if analytics is not None:
        ground_points = {track_id: contact for track_id, (_, contact) in footprints.items()}
        direction_counts, speeds = analytics.measure(tracks, timestamp, ground_points)
        if session is not None:
            session.observe(analytics, timestamp)
        lanes, directions = analytics.speed_summaries()
        flow = analytics.flow(timestamp)
        travel = analytics.travel_summary(timestamp)
        for section in analytics.section_lines.values():
            for endpoints in section:
                cv2.line(frame, tuple(endpoints[0]), tuple(endpoints[1]), (190, 150, 255), 1)
        for endpoints in analytics.count_lines.values():
            cv2.line(frame, tuple(endpoints[0]), tuple(endpoints[1]), (255, 210, 50), 2)

    font = cv2.FONT_HERSHEY_SIMPLEX
    label_scale = max(0.55, min(0.80, frame.shape[0] / 950))
    label_rects = []
    if stats is not None:
        # Small source frames are enlarged in the browser.
        label_scale = max(0.34, min(label_scale, frame.shape[1] / 950))
    for track_id, group, (x1, y1, x2, y2) in tracks + unconfirmed:
        counts[group] += 1
        color = COLORS[group]
        if track_id in footprints:
            contour, contact = footprints[track_id]
            cv2.polylines(frame, [contour], True, color, 1, cv2.LINE_AA)
            cv2.circle(frame, tuple(map(round, contact)), 3, (255, 255, 255), cv2.FILLED, cv2.LINE_AA)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 1 if track_id is None else 2)
        label = f"{group} (unconfirmed)" if track_id is None else f"{group} #{track_id}"
        if track_id in speeds:
            label += f" | ~{speeds[track_id]:.0f} mph"
        (text_width, text_height), baseline = cv2.getTextSize(label, font, label_scale, 1)
        label_x = max(0, min(x1, frame.shape[1] - text_width - 6))
        label_y = max(text_height + 3, y1 - baseline - 3)
        if stats is not None:
            # Try above and below the vehicle before stacking crowded labels.
            step = text_height + baseline + 5
            below = y2 + text_height + 5
            right = label_x + text_width + 6
            for candidate in (label_y, below, label_y - step, below + step):
                if candidate < text_height + 3 or candidate + baseline >= frame.shape[0]:
                    continue
                if all(right < left or label_x > edge or abs(candidate - y) >= step
                       for left, edge, y in label_rects):
                    label_y = candidate
                    break
            label_rects.append((label_x, right, label_y))
        cv2.rectangle(
            frame, (label_x, label_y - text_height - 3),
            (label_x + text_width + 6, label_y + baseline), (25, 25, 25), cv2.FILLED,
        )
        cv2.putText(frame, label, (label_x + 3, label_y), font, label_scale, (255, 255, 255), 1, cv2.LINE_AA)

    if stats is not None:
        stats.update(counts=counts, directions=[])
    elif panel is None:
        return len(tracks)
    if analytics is None and panel is not None:
        draw_panel(panel, ["Visible vehicles", *(f"{group}s: {count}" for group, count in counts.items())], 56)
    elif analytics is not None:
        panel_y = 56
        for direction, group_counts in direction_counts.items():
            rows = []
            recent = flow[direction]
            total = sum(analytics.totals[direction].values())
            status = "No speed data" if analytics.metric_calibrated else "Speed calibration unavailable"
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
            changes = analytics.lane_changes[direction]
            if changes:
                most = max(changes.values())
                pairs = ", ".join(f"L{old + 1}>L{new + 1}" for old, new in sorted(changes) if changes[old, new] == most)
                rows.append(f"Lane changes: {sum(changes.values())} | Top: {pairs} ({most})")
            else:
                rows.append("Lane changes: 0")
            spillback_lanes = []
            for lane in range(analytics.lane_count(direction)):
                cars, bikes = (recent[lane, group] for group in COLORS)
                queued, spillback = analytics.queues.get((direction, lane), (0, False))
                label = f"L{lane + 1}  {cars}C/{bikes}B (60s)"
                if analytics.metric_calibrated:
                    label += f"  Q:{queued}"
                if spillback:
                    spillback_lanes.append(f"L{lane + 1}")
                if (direction, lane) in lanes:
                    speed, count, lane_status, _, _ = lanes[direction, lane]
                    label += f" | {speed:.0f} mph, {lane_status} ({count})"
                elif analytics.metric_calibrated:
                    label += " | -- mph"
                rows.append(label)
            if spillback_lanes:
                rows.append(f"Possible spillback: {', '.join(spillback_lanes)}")
            waves = [
                f"L{lane + 1} {abs(wave.speed_mps) * 2.237:.1f} mph"
                for (side, lane), wave in sorted(analytics.shockwaves.waves.items())
                if side == direction
            ]
            if waves:
                rows.append(f"Upstream wave: {', '.join(waves)}")
            elif analytics.metric_calibrated:
                rows.append("Upstream wave: no reliable signal")
            accent = (100, 140, 255) if status.startswith("Congested") else (130, 230, 245)
            if stats is not None:
                stats["directions"].append({
                    "name": analytics.direction_labels.get(direction, direction), "direction": direction, "passed": int(total), "counts": {group: group_counts[group] for group in COLORS},
                    "median": round(float(directions[direction][0])) if direction in directions else None,
                    "condition": status, "details": rows[2:],
                })
            if panel is not None:
                panel_y = draw_panel(panel, rows, panel_y, accent)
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


def run(args, *, frame_sink=None, stop=None, profile=None, observation_sink=None, web_stats=False,
        raw_frame_sink=None):
    cv2.setNumThreads(1)
    default = CROSS_BRONX_STREAM if args.cross_bronx else FAIRFAX_STREAM if args.fairfax else DEFAULT_STREAM
    source = args.source if args.source is not None else default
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

    fairfax = args.fairfax or source == FAIRFAX_STREAM
    pekanbaru = args.pekanbaru or source == DEFAULT_STREAM
    if args.cross_bronx or source == CROSS_BRONX_STREAM:
        view = CameraView()
        fairfax = pekanbaru = False
    elif fairfax:
        view = CameraView(FAIRFAX_REFERENCES, reference_top=58)
        pekanbaru = False
    elif pekanbaru:
        view = CameraView(PEKANBARU_REFERENCES)
    else:
        view = None
    if profile is not None:
        view = profile.make_view()
    lanes = profile.lanes if profile is not None else 2 if pekanbaru else 3
    left_direction = profile.left_direction if profile is not None else (
        "Away from camera" if pekanbaru else "Toward camera"
    )
    lane_map = LaneMap(
        lanes=lanes, left_direction=left_direction,
        lane_counts=(profile.lane_counts or {d: lanes for d in profile.regions}) if profile else None,
        direction_labels=profile.direction_labels if profile else None,
        forward_directions=profile.forward_directions if profile else None,
    ) if view is not None else None
    tracker = LIVE_TRACKER if profile is not None else TRACKER
    identity = TrackIdentity()
    capture = (LatestCapture(source, arrival_timestamps=profile is not None and profile.arrival_timestamps)
               if is_live else cv2.VideoCapture())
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
    window_sized = False
    session = None
    error = None
    try:
        if args.csv:
            session = SessionHistory(args.csv)
        for frame, timestamp, fps, generation, status in inputs:
            if stop is not None and stop.is_set():
                reason = "Camera session closed."
                break
            if status:
                previous_generation = None
            if frame is not None:
                if raw_frame_sink is not None:
                    raw_frame_sink(frame)
                if session is not None:
                    session.advance(timestamp, fps)
                height, width = frame.shape[:2]
                if model is None:
                    model = YOLO("yolo26n-seg.pt" if args.footprints else "yolo26n.pt")
                    if view is not None:
                        if profile is not None:
                            analytics = profile.make_analytics(width, height)
                        elif pekanbaru:
                            analytics = RoadAnalytics(width, height, PEKANBARU_REGIONS,
                                                      section_metres=PEKANBARU_SECTION_METRES,
                                                      lanes_per_direction=2)
                        elif fairfax:
                            analytics = RoadAnalytics(width, height, FAIRFAX_REGIONS, metric_calibrated=False)
                        else:
                            analytics = RoadAnalytics(width, height)
                aligned_frame = frame if view is None else view.align(frame)
                aligned = aligned_frame is not None
                if generation != previous_generation or calibrated != aligned:
                    reset_tracker(model)
                    identity.reset()
                    if analytics is not None:
                        analytics.reset_tracks()
                        lane_map.reset()
                if analytics is not None:
                    analytics.resize(width, height)
                previous_generation, calibrated = generation, aligned
                if aligned:
                    frame = aligned_frame
                # Crop only when the road lines up with the calibrated view.
                active_analytics = analytics if aligned else None
                crop = profile.crop if profile is not None else 60 if pekanbaru else 100
                y_offset = round(height * crop / 480) if active_analytics is not None else 0
                result = model.track(
                    frame[y_offset:], persist=True, tracker=str(tracker), conf=0.1, imgsz=image_size,
                    classes=list(VEHICLE_GROUPS), device="cpu", verbose=False,
                )[0]
                display_height = max(PREVIEW_HEIGHT, height)
                stats = {} if web_stats else None
                panel = None
                if not web_stats or display or args.output:
                    panel = np.full((display_height, ANALYTICS_WIDTH, 3), 25, dtype=np.uint8)
                    cv2.putText(panel, "Traffic analytics", (16, 37), cv2.FONT_HERSHEY_SIMPLEX,
                                0.86, (248, 248, 248), 2, cv2.LINE_AA)
                frames_with_tracks += annotate(
                    frame, result.boxes, active_analytics, timestamp, y_offset, session, identity,
                    result.masks.xy if result.masks is not None else None, panel=panel,
                    road_only=profile is not None and profile.road_only,
                    show_unconfirmed=profile is not None, stats=stats,
                ) > 0
                if observation_sink is not None:
                    observation_sink(active_analytics.map_points.keys() if active_analytics is not None else None)
                if not aligned and panel is not None:
                    draw_panel(panel, ["Calibrated analytics paused", "Camera view changed or is unclear."], 155)
                if display_height != height:
                    frame = cv2.resize(frame, (round(width * display_height / height), display_height),
                                       interpolation=cv2.INTER_LINEAR)
                lane_panel = lane_map.render(active_analytics, timestamp) if lane_map is not None else None
                if frame_sink is not None:
                    frame_sink((stats if web_stats else panel, frame, lane_panel), "" if aligned else "Road analytics paused")
                frames += 1
                if args.output or display:
                    if lane_panel is not None:
                        lane_panel = cv2.resize(lane_panel, (round(lane_panel.shape[1] * display_height /
                                                                  lane_panel.shape[0]), display_height))
                        frame = cv2.hconcat([frame, lane_panel])
                    frame = cv2.hconcat([panel, frame])
                if args.output:
                    rendered_size = frame.shape[1], frame.shape[0]
                    if writer is None:
                        output_size = tuple(dimension + dimension % 2 for dimension in rendered_size)
                        writer = cv2.VideoWriter(str(args.output), cv2.VideoWriter_fourcc(*"mp4v"), fps, output_size)
                        if not writer.isOpened():
                            raise RuntimeError(f"Could not open the output video for writing: {args.output}")
                    writer.write(frame if rendered_size == output_size else cv2.resize(frame, output_size))
            elif frame_sink is not None and status:
                frame_sink(None, status)
            if display:
                try:
                    if not window_open:
                        cv2.namedWindow(WINDOW_TITLE, cv2.WINDOW_NORMAL)
                        cv2.resizeWindow(WINDOW_TITLE, WINDOW_WIDTH, PREVIEW_HEIGHT)
                        window_open = True
                    if frame is not None:
                        if not window_sized:
                            preview_height = round(frame.shape[0] * WINDOW_WIDTH / frame.shape[1])
                            cv2.resizeWindow(WINDOW_TITLE, WINDOW_WIDTH, preview_height)
                            window_sized = True
                        cv2.imshow(WINDOW_TITLE, frame)
                        displayed_status = ""
                    elif status and status != displayed_status:
                        status_canvas.fill(0)
                        cv2.putText(status_canvas, status, (20, 120), cv2.FONT_HERSHEY_SIMPLEX,
                                    0.6, (255, 255, 255), 1, cv2.LINE_AA)
                        cv2.imshow(WINDOW_TITLE, status_canvas)
                        displayed_status = status
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        reason = "Stopped by user."
                        break
                except cv2.error:
                    if args.output is None and args.csv is None:
                        raise RuntimeError("OpenCV display unavailable. Use --no-display --output output.mp4.") from None
                    print("OpenCV display unavailable. Continuing to save the requested output.", file=sys.stderr)
                    display = False
    except KeyboardInterrupt:
        reason = "Stopped by user."
    except (OSError, RuntimeError, ValueError, cv2.error) as exc:
        if frame_sink is None:
            raise
        error = str(exc)
        frame_sink(None, error)
    finally:
        if is_live:
            capture.close()
        else:
            capture.release()
        if writer is not None:
            writer.release()
        if window_open:
            cv2.destroyAllWindows()
        if session is not None:
            session.close()

    report = {"frames": frames, "tracked_frames": frames_with_tracks, "recovered_ids": identity.recovered}
    if error is not None:
        report["error"] = error
    if analytics is not None:
        report["crossings"] = {side: dict(totals) for side, totals in analytics.totals.items()}
        report["lane_changes"] = {side: sum(counts.values()) for side, counts in analytics.lane_changes.items()}
    if frame_sink is not None:
        return report
    print(f"{reason} Processed {frames} frames, {frames_with_tracks} with tracked vehicles.")
    if frames:
        print(f"Recovered {identity.recovered} tracking IDs after brief gaps.")
    if args.output and frames:
        print(f"Saved annotated video to {args.output}")
    if session is not None:
        print(f"Saved session history to {args.csv}")


def main():
    parser = argparse.ArgumentParser(description="Detect and track vehicles on CPU.")
    parser.add_argument(
        "source", nargs="?",
        help="Video path, direct stream URL, or webcam index (default: Pekanbaru live feed)",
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
    parser.add_argument("--csv", type=Path, help="Save minute summaries from a calibrated source to a new CSV")
    cameras = parser.add_mutually_exclusive_group()
    cameras.add_argument("--cross-bronx", action="store_true", help="Use the Arthur Avenue feed or its matching recording")
    cameras.add_argument("--fairfax", action="store_true", help="Use the Fairfax feed or its matching recording")
    cameras.add_argument("--pekanbaru", action="store_true", help="Apply Pekanbaru camera geometry to a matching recording")
    parser.add_argument("--footprints", action="store_true", help="Use segmentation masks for vehicle ground contacts")
    parser.add_argument("--no-display", action="store_true", help="Skip the OpenCV preview window")
    args = parser.parse_args()
    if args.fps is not None and (not math.isfinite(args.fps) or args.fps < 1):
        parser.error("--fps must be a finite number of at least 1")
    if args.imgsz is not None and (args.imgsz < 32 or args.imgsz % 32):
        parser.error("--imgsz must be a positive multiple of 32")
    if args.no_display and not (args.output or args.csv):
        parser.error("--no-display requires --output or --csv")
    if args.output and args.output.suffix.lower() != ".mp4":
        parser.error("--output must end in .mp4")
    if args.csv and args.csv.suffix.lower() != ".csv":
        parser.error("--csv must end in .csv")
    if (args.csv and args.source not in (None, DEFAULT_STREAM, CROSS_BRONX_STREAM, FAIRFAX_STREAM)
            and not (args.cross_bronx or args.fairfax or args.pekanbaru)):
        parser.error("--csv requires a supported camera or a matching recording with its calibration flag")
    try:
        run(args)
    except (OSError, RuntimeError, ValueError, cv2.error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
