# Fast & Curious

Traffic analytics for 28 public cameras across Indonesia, Taiwan, Brazil, Norway, and the United States. Detects and tracks vehicles to produce lane-level traffic metrics.

## Latest samples

![Globe with 28 camera locations](docs/images/amber-globe.png)

![Live Pekanbaru vehicle tracking, estimated speeds, directional analytics and bird’s-eye lane map](docs/images/amber-dashboard.jpg)

*Live samples captured on 25 December 2026. Public streams, traffic and lighting vary.*

<details>
<summary>Recalibration and another camera</summary>

![Recalibration editor with draggable road corners and lane controls](docs/images/amber-recalibration.png)

![Live Bandung tracking and its lane map after recalibration](docs/images/amber-bandung.png)

</details>

## Run locally

Use Python 3.11. From the project folder in PowerShell, run

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe globe_server.py
```

The app opens at [127.0.0.1:8765](http://127.0.0.1:8765). Drag the globe or use arrow keys, then select a camera. Click the logo or back arrow to return to the globe. Keep the terminal running. Closing the tab prints the session report. **Ctrl+C** stops the server.

Inference uses **5 FPS**, or **10 FPS** on six profiles where faster movement needs closer frame spacing. Image size defaults to **768**, with CPU execution. Startup options include `--fps`, `--imgsz`, `--port`, and `--no-browser`. Model weights download on first use. On macOS and Linux, use `.venv/bin/python`.

## Features and techniques

| Feature | Implementation |
| --- | --- |
| Detection | Ultralytics YOLO26n with PyTorch on CPU. Cars, buses, and trucks form the Car group. Motorcycles form Motorbike. |
| Tracking | ByteTrack with `persist=True`. Constant-velocity prediction and box overlap recover identities after brief occlusions. |
| Live processing | OpenCV/FFmpeg reads streams in a background thread. Inference consumes the newest frame. Reconnects reset tracker state. |
| Stabilization | ORB descriptors, Hamming matching, and RANSAC align fixed landmarks. Fairfax also tries reference-anchored Lucas–Kanade optical flow when ORB fails. Large view changes pause road analytics. |
| Bird’s-eye map | Per-camera homographies and lane counts project vehicle ground-contact points onto the road plane, including unequal and one-way carriageways. The map shows IDs, trails, lane changes, and time-weighted occupancy over 30 seconds. |
| Recalibration | Editable road quadrilaterals, per-direction lane counts and map orientation. Landmark checks validate a new reference against the latest frame; local profiles save atomically. |
| Direction and lane analytics | Crossing counts and 60-second flow by lane and vehicle group. Lane changes require 0.7 seconds in the new lane. Two section lines measure median and P90 travel time. |
| Speed and congestion | Median trajectory slopes and lane smoothing estimate speeds and distributions. Slow movement and vehicle gaps identify queues and spillback. Robust trajectory slopes identify upstream shockwaves. |
| Browser UI | HTML, CSS, vanilla JavaScript, and WebGL, served by a local Python HTTP server with JPEG frames and JSON metrics. |
| Reports and optional tools | Terminal session summaries, desktop CSV/MP4 export, offline evaluation, and optional YOLO segmentation for vehicle footprints. |

The blue line counts crossings. Pink lines mark the travel-time section. Available speeds use mph.

The tracking loop restricts detection to vehicle classes

```python
result = model.track(
    frame[y_offset:], persist=True, tracker=str(tracker), conf=0.1,
    imgsz=image_size, classes=list(VEHICLE_GROUPS), device="cpu", verbose=False,
)[0]
```

Road-contact points use OpenCV’s perspective transform

```python
matrix = cv2.getPerspectiveTransform(polygon, road_plane)
lateral, distance = cv2.perspectiveTransform(
    np.float32([[point]]), matrix
)[0, 0]
```

## Calibration and limitations

The [calibration report](docs/calibration.md) lists all 28 camera profiles and current alignment checks. The 19 added feeds passed 14 sampled availability/view checks over about 10 minutes before integration. Public operators can still move cameras or interrupt streams.

Road analytics pause when alignment fails. Nighttime glare, rain, small vehicles and changing light reduce reliability. The [evaluation report](docs/evaluation.md) separates detection accuracy, recorded alignment checks and current calibration tests. Availability and alignment checks are snapshots, rather than a guarantee of reliable detection across day and night.

Click **Recalibrate** above the lane map. For a lighting change, review the outlines and apply. If the camera moved, adjust the corners first. Settings persist per camera in the ignored `camera_references/local/` folder. Applying starts a new analytics segment and preserves the previous segment in the terminal session report.

Pekanbaru uses a provisional 32 m scale, so its speeds and queue distances are approximate. Other cameras omit physical speed and distance estimates. Editing a road outline clears its distance scale. Source URLs and preset geometry are in [profiles.json](camera_references/profiles.json).

## Video demo

[![Globe, live tracking and recalibration walkthrough](docs/demo/traffic-globe-preview.gif)](docs/demo/traffic-globe.mp4?raw=true)

[Watch or download the 34-second MP4](docs/demo/traffic-globe.mp4?raw=true). Silent live recording: 28-camera globe → Pekanbaru tracking → recalibration → resumed lane analytics. Captured on 25 December 2026. The GIF preview runs at twice the recording speed.

## Desktop and exports

The OpenCV preview accepts local footage, direct HLS/HTTP/RTSP streams, and webcam indices. Press **q** to stop.

```powershell
New-Item -ItemType Directory -Force outputs | Out-Null
./.venv/Scripts/python.exe main.py
./.venv/Scripts/python.exe main.py --csv outputs/session.csv
./.venv/Scripts/python.exe main.py traffic.mp4 --no-display --output outputs/output.mp4
```

Use `--pekanbaru`, `--fairfax`, or `--cross-bronx` only with footage matching the preset’s original view. Generic footage supports detection and tracking without calibrated lane analytics. Add `--footprints` for optional segmentation.


## Evaluation

The rerun benchmark scores **107 hand-labeled vehicle boxes across 18 sampled frames from four clips**. Matching is class-agnostic and one-to-one at **IoU ≥ 0.50**. Each frame is scored inside a defined region of interest.

<details>
<summary>Detection scores by clip</summary>

| Clip | Sampled frames | Scored boxes | YOLO26n precision | YOLO26n recall |
| --- | ---: | ---: | ---: | ---: |
| Cross Bronx Expressway | 4 | 18 | 85.7% | 100% |
| Brooklyn Heights BQE trench | 4 | 17 | 81.0% | 100% |
| Gowanus Expressway, daytime | 5 | 60 | 57.1% | 20.0% |
| Bandung, rain | 5 | 12 | 75.0% | 50.0% |


</details>

| Measurement | Result |
| --- | --- |
| YOLO26n detection, all four clips | **74.6% precision**, **49.5% recall** (53 true positives, 18 false positives, 54 misses) |
| ByteTrack with motion recovery, all four clips | **94.9% precision**, **34.6% recall** for tracked boxes (37 true positives, 2 false positives, 70 misses) |
| ID continuity through two labeled occlusions | **2/2 preserved** with motion recovery, **0/2** with plain ByteTrack, **2/2** with BoT-SORT ReID |
| Crossing events in one audited Bronx lane | **7/7 matched**, zero duplicates, **0.55 s** median timestamp error |

The [full evaluation report](docs/evaluation.md) includes **3,400 processed frames**, **26 passing functional tests**, live browser checks, environment versions, and reproduction commands. After recalibration, the same daylight samples for Pekanbaru and Bandung improved from **0/50 to 50/50 aligned held-out frames** each. These unlabeled camera replays measure operation and alignment, rather than detection accuracy.

Gowanus contributed the largest share of the labels and contains many small, tightly spaced vehicles. The two targeted occlusions and seven audited crossings come from the original Bronx pilot. Speed, queue, congestion, travel time, and lane-change accuracy still need labeled examples.

To reproduce it, use the original local recordings in `.venv` or point `--clips-dir` at their folder. The files are `quality-bronx.mp4`, `quality-brooklyn.mp4`, `us-gowanus.mp4`, and `bandung-ranking-diagnostic.mp4`. The [labels](evaluation/traffic-labels.json) include recording checksums. The command prints results and writes CSV and JSON reports.

```powershell
New-Item -ItemType Directory -Force outputs | Out-Null
./.venv/Scripts/python.exe benchmark_tracking.py evaluation/traffic-labels.json --clips-dir .venv --csv outputs/evaluation-report.csv --output outputs/tracker-benchmark.json
./.venv/Scripts/python.exe -m unittest discover -s tests -v
```

Earth imagery comes from NASA Goddard Space Flight Center’s [Blue Marble](https://science.nasa.gov/earth/earth-observatory/the-blue-marble-true-color-global-imagery-at-1km-resolution/). Camera providers are credited on each dashboard. The Barlow font license is included in [web/OFL.txt](web/OFL.txt).
