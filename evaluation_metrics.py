import csv
from statistics import mean, median

import numpy as np
from lap import lapjv

from main import VEHICLE_GROUPS
from track_identity import overlap


def ratio(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def classification_scores(tp, fp, fn):
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
    }


def pair_events(truth, predictions, tolerance=1.0):
    valid = np.zeros((len(truth), len(predictions)), dtype=bool)
    costs = np.zeros(valid.shape)
    for row, expected in enumerate(truth):
        for column, observed in enumerate(predictions):
            delta = abs(expected["t"] - observed["t"])
            same_event = all(observed.get(key) == expected[key] for key in (
                "direction", "lane", "group", "from_lane", "to_lane"
            ) if key in expected)
            if delta <= tolerance and same_event:
                valid[row, column] = True
                costs[row, column] = len(truth) + len(predictions) + 1 - delta
    if not costs.size:
        return [], 0
    _, assigned, _ = lapjv(-costs, extend_cost=True)
    matched = [(row, col) for row, col in enumerate(assigned) if col >= 0 and valid[row, col]]
    used = {col for _, col in matched}
    duplicates = sum(col not in used and valid[:, col].any() for col in range(len(predictions)))
    return matched, duplicates


def event_scores(audit, predictions, durations=False):
    if audit is None:
        return {"status": "unlabeled"}
    if predictions is None:
        return {"status": "calibration unavailable"}
    scope, truth = audit["scope"], audit["labels"]
    def in_scope(event):
        return scope["start"] <= event["t"] <= scope["end"] and all(
            event.get(key) == value for key, value in scope.items() if key not in ("start", "end")
        )

    if scope["start"] > scope["end"] or any(not in_scope(event) for event in truth):
        raise ValueError("Event labels must fall within the audit scope")
    predictions = [event for event in predictions if in_scope(event)]
    matched, duplicates = pair_events(truth, predictions, audit.get("tolerance_s", 1.0))
    tp = len(matched)
    result = {
        "status": "scored", **classification_scores(tp, len(predictions) - tp, len(truth) - tp),
        "duplicates": duplicates,
    }
    if matched:
        result["median_timestamp_error_s"] = round(median(
            abs(truth[row]["t"] - predictions[col]["t"]) for row, col in matched
        ), 3)
        if durations:
            result["duration_mae_s"] = round(mean(
                abs(truth[row]["duration_s"] - predictions[col]["duration_s"]) for row, col in matched
            ), 3)
    return result


def observation_scores(labels, frames, metric):
    if labels is None:
        return {"status": "unlabeled"}
    if frames is None:
        return {"status": "calibration unavailable"}
    values = []
    for observation in labels:
        near = min(frames, key=lambda frame: abs(frame[0] - observation["t"]), default=None)
        if near is None or abs(near[0] - observation["t"]) > 0.15:
            continue
        if metric == "speed":
            matches = [(overlap(observation["box"], box), track_id) for track_id, _, box in near[1]["tracks"]]
            if not matches or max(matches)[0] < 0.5:
                continue
            key = max(matches)[1]
        else:
            lane = observation["lane"] if metric == "queue" else observation.get("lane")
            key = observation["direction"], lane
        sample = near[1][metric]
        if metric == "queue" and sample is not None:
            predicted = sample.get(key, 0)
        else:
            predicted = sample.get(key) if sample is not None else None
        if predicted is not None:
            values.append((observation["value"], predicted))
    output = {"status": "scored" if values else "no matched samples", "labeled": len(labels), "matched": len(values)}
    if values:
        if metric == "congestion":
            output["accuracy"] = ratio(sum(a == b for a, b in values), len(values))
        else:
            output["mae_mph" if metric == "speed" else "mae_vehicles"] = round(
                mean(abs(a - b) for a, b in values), 3
            )
    return output


class TrafficReplay:
    def __init__(self, analytics):
        self.analytics = analytics
        self.frames = []
        self.crossings = []
        self.lane_changes = []
        self.trips = []

    def record(self, timestamp, tracks):
        analytics = self.analytics
        previous = {side: counts.copy() for side, counts in analytics.lane_changes.items()}
        _, speeds = analytics.measure(
            [(track_id, VEHICLE_GROUPS[cls], box) for track_id, cls, box in tracks], timestamp
        )
        lanes, directions = analytics.speed_summaries()
        congestion = {(direction, None): summary[2] for direction, summary in directions.items()}
        congestion.update({(direction, lane + 1): summary[2] for (direction, lane), summary in lanes.items()})
        queues = {(direction, lane + 1): entry[0] for (direction, lane), entry in analytics.queues.items()}
        self.frames.append((timestamp, {
            "tracks": tracks, "speed": speeds, "congestion": congestion,
            "queue": queues if analytics.metric_calibrated else None,
        }))

        for direction in analytics.regions:
            for when, lane, group in reversed(analytics.crossings[direction]):
                if when != timestamp:
                    break
                self.crossings.append({"t": when, "direction": direction, "lane": lane + 1, "group": group})
            for when, duration in reversed(analytics.travel_times[direction]):
                if when != timestamp:
                    break
                self.trips.append({"t": when, "direction": direction, "duration_s": duration})
            for (old, new), count in (analytics.lane_changes[direction] - previous[direction]).items():
                self.lane_changes.extend(
                    {"t": timestamp, "direction": direction, "from_lane": old + 1, "to_lane": new + 1}
                    for _ in range(count)
                )


def traffic_scores(labels, replay):
    frames = replay.frames if replay is not None else None
    return {
        "crossings": event_scores(labels.get("crossings"), replay.crossings if replay else None),
        "lane_changes": event_scores(labels.get("lane_changes"), replay.lane_changes if replay else None),
        "travel_time": event_scores(labels.get("travel_time"), replay.trips if replay else None, durations=True),
        "speed": observation_scores(labels.get("speed"), frames, "speed"),
        "queue": observation_scores(labels.get("queue"), frames, "queue"),
        "congestion": observation_scores(labels.get("congestion"), frames, "congestion"),
    }


def write_csv(path, report):
    def flatten(values, prefix=""):
        for key, value in values.items():
            field = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                yield from flatten(value, field)
            else:
                yield field, value

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("clip", "mode", "metric", "value", "replay_fps", "image_size"))
        for clip, modes in report["clips"].items():
            for mode, results in modes.items():
                for metric, value in flatten(results):
                    writer.writerow((clip, mode, metric, value, report["fps"], report["imgsz"]))


def print_summary(clip, modes):
    def percent(value):
        return "--" if value is None else f"{value:.1%}"

    print(f"\n{clip}", flush=True)
    print(f"{'Mode':20} {'Precision':>10} {'Recall':>8} {'ID swaps':>9} {'P95 ms':>8}")
    for mode, stats in modes.items():
        boxes = stats["boxes"]
        timing = "--" if stats["p95_ms"] is None else f"{stats['p95_ms']:.1f}"
        print(f"{mode:20} {percent(boxes['precision']):>10} {percent(boxes['recall']):>8} "
              f"{str(stats.get('id_switches', '--')):>9} {timing:>8}")
        occlusion = stats.get("occlusion_pairs", {})
        if occlusion.get("labeled_pairs"):
            print(f"  occlusions: {occlusion['preserved_ids']} preserved, {occlusion['id_switches']} switched, "
                  f"{occlusion['unmatched_pairs']} unmatched")
        for metric, result in stats.get("traffic", {}).items():
            if result["status"] != "scored":
                print(f"  {metric}: {result['status']}")
                continue
            details = ", ".join(f"{key}={value}" for key, value in result.items()
                                if key != "status" and value is not None)
            print(f"  {metric}: {details}")
