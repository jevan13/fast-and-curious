"""Local, user-edited road geometry and lighting references."""
from dataclasses import replace
import json
import math
from pathlib import Path
from uuid import uuid4
import warnings

import cv2
import numpy as np


LOCAL_REFERENCES = Path(__file__).with_name("camera_references") / "local"


def geometry(camera, data):
    if not isinstance(data, dict):
        raise ValueError("Calibration must contain road outlines and lane counts.")
    regions = data.get("regions")
    counts = data.get("lane_counts")
    if not isinstance(regions, dict) or set(regions) != set(camera.regions):
        raise ValueError("Keep one road outline for each configured direction.")
    if not isinstance(counts, dict) or set(counts) != set(regions):
        raise ValueError("Set the lane count for each direction.")
    clean = {}
    for direction, points in regions.items():
        if not isinstance(points, list) or len(points) != 4:
            raise ValueError("Each road outline needs four corners.")
        for point in points:
            if not isinstance(point, list) or len(point) != 2 or any(
                isinstance(n, bool) or not isinstance(n, (float, int)) or not math.isfinite(n) for n in point
            ):
                raise ValueError("Road corners must contain finite coordinates.")
            if not -720 <= point[0] <= 1440 or not -480 <= point[1] <= 960:
                raise ValueError("Road corners are too far outside the image.")
        polygon = np.float32(points)
        original = np.float32(camera.regions[direction])
        if (not cv2.isContourConvex(polygon) or abs(cv2.contourArea(polygon)) < 400
                or cv2.contourArea(polygon, oriented=True) * cv2.contourArea(original, oriented=True) <= 0):
            raise ValueError("Keep the corners in order and draw a convex road area.")
        visible, _ = cv2.intersectConvexConvex(polygon, np.float32([[0, 0], [720, 0], [720, 480], [0, 480]]))
        if visible < 400:
            raise ValueError("Each road outline must cover part of the visible image.")
        if type(counts[direction]) is not int or not 1 <= counts[direction] <= 6:
            raise ValueError("Choose between one and six lanes per direction.")
        clean[direction] = points
    left = data.get("left_direction")
    if left not in regions:
        raise ValueError("Choose which direction appears on the left of the lane map.")
    return clean, counts, left


def load_override(camera_id, camera, root=LOCAL_REFERENCES):
    directory = root / camera_id
    try:
        saved = (directory / "profile.json").read_text(encoding="utf-8")
    except FileNotFoundError:
        return camera
    except OSError as exc:
        warnings.warn(f"Ignoring local calibration for {camera_id}: {exc}", stacklevel=2)
        return camera
    try:
        record = json.loads(saved)
        if not isinstance(record, dict):
            raise ValueError("Invalid calibration file.")
        if record.get("version") != 1 or record.get("source") != camera.url:
            raise ValueError("The saved calibration belongs to a different source.")
        regions, counts, left = geometry(camera, record)
        names = record["references"]
        if not isinstance(names, list) or not 1 <= len(names) <= 3 or any(
            not isinstance(name, str) or Path(name).name != name or not name.startswith("reference-")
            or Path(name).suffix != ".png" for name in names
        ):
            raise ValueError("Invalid calibration reference names.")
        references = tuple(directory / name for name in names)
        if any(cv2.imread(str(path), 0) is None for path in references):
            raise ValueError("A saved calibration image is missing or unreadable.")
        return replace(camera, regions=regions, lane_counts=counts, lanes=max(counts.values()),
                       left_direction=left, references=references,
                       metres=camera.metres if record.get("keep_distance_scale") is True else None,
                       landmark_regions=camera.landmark_regions if record.get("keep_landmarks") is True else (),
                       crop=min(camera.crop, max(0, int(min(p[1] for pts in regions.values() for p in pts)))))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        warnings.warn(f"Ignoring local calibration for {camera_id}: {exc}", stacklevel=2)
        return camera


def save_override(camera_id, camera, data, frame, latest, root=LOCAL_REFERENCES):
    """Validate the chosen frame against a newer frame before atomically saving."""
    regions, counts, left = geometry(camera, data)
    unchanged = all(np.allclose(regions[d], camera.regions[d], atol=0.01, rtol=0) for d in regions)
    directory = root / camera_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"reference-{uuid4().hex}.png"
    temporary = directory / f"profile-{uuid4().hex}.tmp"
    candidate = replace(camera, regions=regions, lane_counts=counts, lanes=max(counts.values()),
                        left_direction=left, references=(path,),
                        metres=camera.metres if unchanged else None,
                        landmark_regions=camera.landmark_regions if unchanged else (),
                        crop=min(camera.crop, max(0, int(min(p[1] for pts in regions.values() for p in pts)))))
    committed = False
    try:
        gray = cv2.cvtColor(cv2.resize(frame, (720, 480)), cv2.COLOR_BGR2GRAY)
        if not cv2.imwrite(str(path), gray[camera.reference_top:440]):
            raise OSError("Could not save the calibration image.")
        view = candidate.make_view()
        points, descriptors = view.references[0]
        if descriptors is None or len(points) < 20 or np.any(np.ptp(np.float32([p.pt for p in points]), axis=0) < 30):
            raise ValueError("This image has too few clear landmarks. Try a clearer frame.")
        if view.align(latest) is None:
            raise ValueError("The view changed while editing. Reopen Recalibrate to capture a fresh image.")
        previous = [p for p in camera.references if p.parent == directory and p.is_file()] if unchanged else []
        references = (path, *previous[:2])
        record = {"version": 1, "source": camera.url, "regions": regions, "lane_counts": counts,
                  "left_direction": left, "references": [p.name for p in references],
                  "keep_distance_scale": candidate.metres is not None,
                  "keep_landmarks": bool(candidate.landmark_regions)}
        temporary.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        temporary.replace(directory / "profile.json")
        committed = True
        # Bound local reference storage; never remove the versioned presets.
        for old in directory.glob("reference-*.png"):
            if old not in references:
                try:
                    old.unlink()
                except OSError:
                    pass
        return replace(candidate, references=references)
    finally:
        temporary.unlink(missing_ok=True)
        if not committed:
            path.unlink(missing_ok=True)
