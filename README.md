# Fast & Curious

Traffic analytics for nine public cameras across Indonesia, Taiwan, Brazil, Norway, and the United States. Detects and tracks vehicles to produce lane-level traffic metrics.

## Screenshots

![Amber globe with all nine camera locations](docs/images/amber-globe.png)

![Dashboard with camera switching, frame age, tracking, and lane analytics](docs/images/amber-dashboard.png)

*Browser screenshot using recorded Fairfax footage. Public streams and lighting vary throughout the day.*

<details>
<summary>Connection failure example</summary>

![Camera unavailable message with retry button](docs/images/amber-connection-error.png)

*Simulated failure used to verify the retry interface.*

</details>

## Run locally

Use Python 3.11. From the project folder in PowerShell, run

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe globe_server.py
```

The app opens at [127.0.0.1:8765](http://127.0.0.1:8765). Drag the globe or use arrow keys, then select a camera. Click the logo or back arrow to return to the globe. Keep the terminal running. Closing the tab prints the session report. **Ctrl+C** stops the server.

Inference defaults to **5 FPS**, image size **768**, and CPU execution. Startup options include `--fps`, `--imgsz`, `--port`, and `--no-browser`. Model weights download on first use. On macOS and Linux, use `.venv/bin/python`.

## Features and techniques

| Feature | Implementation |
| --- | --- |
| Detection | Ultralytics YOLO26n with PyTorch on CPU. Cars, buses, and trucks form the Car group. Motorcycles form Motorbike. |
| Tracking | ByteTrack with `persist=True`. Constant-velocity prediction and box overlap recover identities after brief occlusions. |
| Live processing | OpenCV/FFmpeg reads streams in a background thread. Inference consumes the newest frame. Reconnects reset tracker state. |
| Stabilization | ORB descriptors, Hamming matching, and a RANSAC affine fit align fixed landmarks. Fairfax restricts matching to roadside scenery. |
| Bird’s-eye map | Per-camera homographies project vehicle ground-contact points onto the road plane. The map shows IDs, trails, lane changes, and time-weighted occupancy over 30 seconds. |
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

The [calibration report](docs/calibration.md) documents the latest live checks. In fresh 40-frame samples, seven cameras aligned on every frame, Aparecida aligned on 38, and Bandung aligned on 29. These measure scene alignment.

Road analytics pause when alignment fails. Nighttime glare, rain, small vehicles, and camera movement can reduce reliability. Bandung remains intermittent under severe reflections.

Pekanbaru’s road scale is approximate, so its speed and queue distances are estimates. Other globe cameras provide geometry-based metrics without distance-based speed estimates. Profiles are configured in [globe_cameras.py](globe_cameras.py). There is currently no recalibration control in the UI.

## Video demo

[![Live walkthrough with the current amber UI](docs/demo/traffic-globe-preview.gif)](docs/demo/traffic-globe.mp4?raw=true)

[Watch or download the MP4](docs/demo/traffic-globe.mp4?raw=true). Current live recording through Pekanbaru, Aparecida, and Fairfax, edited for length.

## Desktop and exports

The OpenCV preview accepts local footage, direct HLS/HTTP/RTSP streams, and webcam indices. Press **q** to stop.

```powershell
New-Item -ItemType Directory -Force outputs | Out-Null
./.venv/Scripts/python.exe main.py
./.venv/Scripts/python.exe main.py --csv outputs/session.csv
./.venv/Scripts/python.exe main.py traffic.mp4 --no-display --output outputs/output.mp4
```

Use `--pekanbaru`, `--fairfax`, or `--cross-bronx` only with footage matching the preset’s original view. Generic footage supports detection and tracking without calibrated lane analytics. Add `--footprints` for optional segmentation.

<details>
<summary>Original desktop preview and lane-map detail</summary>

![Original OpenCV desktop preview](docs/images/live-traffic-preview.jpg)

![Lane map with IDs, trails, and occupancy heatmap](docs/images/lane-map-detail.jpg)

*Earlier desktop screenshots showing the original presets.*

</details>

## Evaluation

The CPU benchmark scores **107 hand-labeled vehicle boxes across 18 sampled frames from four clips**. Matching is class-agnostic and one-to-one at **IoU ≥ 0.50**. Each frame is scored inside a defined region of interest.

| Clip | Sampled frames | Scored boxes | YOLO26n precision | YOLO26n recall |
| --- | ---: | ---: | ---: | ---: |
| Cross Bronx Expressway | 4 | 18 | 85.7% | 100% |
| Brooklyn Heights BQE trench | 4 | 17 | 81.0% | 100% |
| Gowanus Expressway, daytime | 5 | 60 | 57.1% | 20.0% |
| Bandung, rain | 5 | 12 | 75.0% | 50.0% |

| Measurement | Result |
| --- | --- |
| YOLO26n detection, all four clips | **74.6% precision**, **49.5% recall** (53 true positives, 18 false positives, 54 misses) |
| ByteTrack with motion recovery, all four clips | **94.9% precision**, **34.6% recall** for tracked boxes (37 true positives, 2 false positives, 70 misses) |
| ID continuity through two labeled occlusions | **2/2 preserved** with motion recovery, **0/2** with plain ByteTrack, **2/2** with BoT-SORT ReID |
| Crossing events in one audited Bronx lane | **7/7 matched**, zero duplicates, **0.55 s** median timestamp error |

Gowanus contributed the largest share of the labels and contains many small, tightly spaced vehicles. The two targeted occlusions and seven audited crossings come from the original Bronx pilot. Speed, queue, congestion, travel time, and lane-change accuracy still need labeled examples.

To reproduce it, use the original local recordings in `.venv` or point `--clips-dir` at their folder. The files are `quality-bronx.mp4`, `quality-brooklyn.mp4`, `us-gowanus.mp4`, and `bandung-ranking-diagnostic.mp4`. The [labels](evaluation/traffic-labels.json) include recording checksums. The command prints results and writes CSV and JSON reports.

```powershell
New-Item -ItemType Directory -Force outputs | Out-Null
./.venv/Scripts/python.exe benchmark_tracking.py evaluation/traffic-labels.json --clips-dir .venv --csv outputs/evaluation-report.csv --output outputs/tracker-benchmark.json
```

Earth imagery comes from NASA Goddard Space Flight Center’s [Blue Marble](https://science.nasa.gov/earth/earth-observatory/the-blue-marble-true-color-global-imagery-at-1km-resolution/). Camera providers are credited on each dashboard. The Barlow font license is included in [web/OFL.txt](web/OFL.txt).
