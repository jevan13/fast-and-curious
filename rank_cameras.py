"""Rank live cameras by confirmed vehicle tracks in equal-length samples."""
import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace

import cv2

from globe_cameras import CAMERAS
from live_capture import LatestCapture
from main import run


FPS = 5
IMAGE_SIZE = 768
OUTPUT = Path(__file__).with_name("outputs") / "camera-ranking.json"


def capture_clip(camera, path, frames_required):
    capture = LatestCapture(camera.url, arrival_timestamps=camera.arrival_timestamps)
    writer = None
    generation = sequence = None
    frames = 0
    next_at = 0
    deadline = monotonic() + frames_required / FPS + 35
    try:
        while monotonic() < deadline and frames < frames_required:
            packet, _, failed = capture.snapshot()
            if failed:
                break
            now = monotonic()
            if packet is None or packet.sequence == sequence or now < next_at:
                sleep(0.02)
                continue
            if packet.generation != generation:
                if writer is not None:
                    writer.release()
                height, width = packet.frame.shape[:2]
                writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (width, height))
                if not writer.isOpened():
                    raise RuntimeError(f"Could not write sample for {camera.city}")
                generation = packet.generation
                frames = 0
            writer.write(packet.frame)
            frames += 1
            sequence = packet.sequence
            next_at = max(next_at + 1 / FPS, now)
    finally:
        capture.close()
        if writer is not None:
            writer.release()
    return frames


def measure(camera, path):
    sightings = Counter()
    aligned = 0

    def observe(ids):
        nonlocal aligned
        if ids is not None:
            aligned += 1
            sightings.update(ids)

    args = SimpleNamespace(
        source=str(path), fps=FPS, imgsz=IMAGE_SIZE, output=None, csv=None, no_display=True,
        footprints=False, cross_bronx=False, fairfax=False, pekanbaru=False,
    )
    run(args, frame_sink=lambda *_: None, profile=camera, observation_sink=observe)
    return aligned, sum(count >= 2 for count in sightings.values())


def rank(seconds, output):
    required = seconds * FPS
    sampled_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results = []
    with TemporaryDirectory(prefix="traffic-ranking-") as directory:
        paths = {key: Path(directory) / f"{key}.mp4" for key in CAMERAS}
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = {key: pool.submit(capture_clip, camera, paths[key], required)
                    for key, camera in CAMERAS.items()}
            for key, camera in CAMERAS.items():
                aligned, tracks = 0, None
                frames = 0
                try:
                    frames = jobs[key].result()
                    if frames == required:
                        aligned, count = measure(camera, paths[key])
                        if aligned >= .9 * required:
                            tracks = count
                except (OSError, RuntimeError, ValueError, cv2.error) as error:
                    print(f"{camera.city}: {error}", flush=True)
                results.append({"id": key, "tracks": tracks, "captured_frames": frames, "aligned_frames": aligned})
                status = f"{tracks} confirmed road tracks" if tracks is not None else "insufficient aligned footage"
                print(f"{camera.city:18} {status} ({frames} captured, {aligned} aligned)", flush=True)
    results.sort(key=lambda row: (row["tracks"] is None, -(row["tracks"] or 0)))
    print("\nCamera ranking")
    previous = None
    for index, row in enumerate(results, 1):
        tracks = row["tracks"]
        if tracks is not None and tracks != previous:
            place = index
        previous = tracks
        label = "Unranked" if tracks is None else f"#{place} · {tracks} tracks"
        print(f"{CAMERAS[row['id']].city:18} {label}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        "sampled_at": sampled_at, "sample_seconds": seconds, "fps": FPS, "image_size": IMAGE_SIZE,
        "cameras": results,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Saved ranking to {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if not 5 <= args.seconds <= 120:
        parser.error("Choose a sample length from 5 to 120 seconds")
    rank(args.seconds, args.output)


if __name__ == "__main__":
    main()

