import argparse
import math
import sys
from pathlib import Path
from urllib.parse import urlsplit

import cv2
from ultralytics import YOLO


VEHICLES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
COLORS = {2: (80, 230, 80), 3: (0, 220, 255), 5: (255, 190, 60), 7: (160, 120, 255)}


def annotate(frame, boxes):
    counts = dict.fromkeys(VEHICLES, 0)
    if boxes is not None and boxes.is_track:
        for coords, class_id, track_id in zip(
            boxes.xyxy.int().tolist(), boxes.cls.int().tolist(), boxes.id.int().tolist()
        ):
            counts[class_id] += 1
            x1, y1, x2, y2 = coords
            color = COLORS[class_id]
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                frame, f"{VEHICLES[class_id]} #{track_id}", (x1, max(16, y1 - 5)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2, cv2.LINE_AA,
            )

    cv2.rectangle(frame, (8, 8), (150, 102), (25, 25, 25), cv2.FILLED)
    for row, (class_id, label) in enumerate(VEHICLES.items()):
        cv2.putText(
            frame, f"{label}: {counts[class_id]}", (16, 27 + row * 21),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, COLORS[class_id], 1, cv2.LINE_AA,
        )
    return sum(counts.values())


def run(args):
    source = int(args.source) if args.source.isdecimal() else args.source
    is_stream = isinstance(source, str) and urlsplit(source).scheme.lower() in {
        "rtsp", "rtsps", "http", "https",
    }
    if args.output and isinstance(source, str) and not is_stream:
        input_path = Path(source)
        if input_path.resolve() == args.output.resolve() or (
            input_path.exists() and args.output.exists() and input_path.samefile(args.output)
        ):
            raise RuntimeError("Choose an output path different from the input video.")

    capture = cv2.VideoCapture()
    writer = None
    display = not args.no_display
    window_open = False
    frames = 0
    frames_with_tracks = 0
    reason = "End of video."
    try:
        if is_stream:
            capture.open(source, cv2.CAP_FFMPEG, [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
            ])
        else:
            capture.open(source)
        if not capture.isOpened():
            raise RuntimeError("Could not open the video source. Check the path, stream URL, or camera index.")
        ok, frame = capture.read()
        if not ok:
            raise RuntimeError("The video source opened but did not provide a readable frame.")

        model = YOLO("yolo26n.pt")
        if args.output:
            fps = capture.get(cv2.CAP_PROP_FPS)
            if not math.isfinite(fps) or fps <= 0:
                fps = 30.0
            height, width = frame.shape[:2]
            writer = cv2.VideoWriter(
                str(args.output), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height)
            )
            if not writer.isOpened():
                raise RuntimeError(f"Could not open the output video for writing: {args.output}")

        while ok:
            result = model.track(
                frame, persist=True, tracker="bytetrack.yaml",
                classes=list(VEHICLES), device="cpu", verbose=False,
            )[0]
            frames_with_tracks += annotate(frame, result.boxes) > 0
            frames += 1
            if writer is not None:
                writer.write(frame)
            if display:
                try:
                    cv2.imshow("Traffic analytics", frame)
                    window_open = True
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        reason = "Stopped by user."
                        break
                except cv2.error:
                    if writer is None:
                        raise RuntimeError("OpenCV display unavailable. Use --no-display --output output.mp4.") from None
                    print("OpenCV display unavailable. Continuing to write the output video.", file=sys.stderr)
                    display = False
            ok, frame = capture.read()
            if not ok and (is_stream or isinstance(source, int)):
                reason = "The live source stopped providing frames."
    except KeyboardInterrupt:
        reason = "Stopped by user."
    finally:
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
    parser.add_argument("source", help="Video path, RTSP/HTTP stream URL, or webcam index")
    parser.add_argument("--output", type=Path, help="Save annotated frames to an MP4 file")
    parser.add_argument("--no-display", action="store_true", help="Skip the OpenCV preview window")
    args = parser.parse_args()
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
