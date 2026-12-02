# Fast and Curious

Fast and Curious tracks vehicles on live traffic cameras and projects their movements onto a bird’s-eye lane map. The browser app runs locally on CPU and opens a rotatable **WebGL globe with nine live cameras**.

## Video demo

[![Animated demo of the globe rotating to Indonesia and opening Pekanbaru’s live dashboard](docs/demo/traffic-globe-preview.gif)](docs/demo/traffic-globe.mp4?raw=true)

[Watch or download the MP4](docs/demo/traffic-globe.mp4?raw=true). The demo rotates the globe, opens the Pekanbaru camera, and ends with a view of Aparecida at night.

## Screenshots

![The traffic globe with camera markers and a ranked camera list](docs/images/traffic-globe.jpg)

*Select a marker on the globe or a camera from the ranked list.*

![Pekanbaru browser dashboard with traffic analytics, tracked vehicles, and a bird’s-eye lane map](docs/images/pekanbaru-dashboard.jpg)

*Pekanbaru’s browser dashboard shows the analytics panel, annotated video, and lane map.*

![Aparecida browser dashboard showing nighttime truck traffic and lane occupancy](docs/images/aparecida-dashboard.jpg)

*Aparecida, Brazil, at night.*

## Run locally

From the project folder, using Python 3.11 and PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe globe_server.py
```

The globe opens at [127.0.0.1:8765](http://127.0.0.1:8765). Drag it or use the arrow keys, then select a marker or camera from the list. **Pekanbaru, Aparecida, and Taichung** had the most consistent tracking in the demo check below. Close the tab to print the session report in the terminal. Press **Ctrl+C** to stop the server. The globe defaults to **5 FPS** on CPU and accepts `--fps` and `--imgsz`.

<details>
<summary>Desktop preview, CSV, and MP4</summary>

![Live Pekanbaru desktop preview with the analytics panel, tracked footage, and bird’s-eye map](docs/images/live-traffic-preview.jpg)

*Green boxes represent cars, buses, and trucks. Yellow boxes represent motorcycles. Blue lines count crossings, and pink lines time trips.*

```powershell
.\.venv\Scripts\python.exe main.py
.\.venv\Scripts\python.exe main.py --csv session.csv
.\.venv\Scripts\python.exe main.py pekanbaru.mp4 --pekanbaru --footprints --no-display --output output.mp4
```

The desktop app also accepts HLS, HTTP, and RTSP video URLs, local files, and webcam indices. `--fairfax` and `--cross-bronx` select the corresponding geometry for live feeds or matching recordings. Press **q** to quit. On macOS and Linux, use `.venv/bin/python`. Model weights download on first use.

</details>

## Features and implementation

| Feature | Tools and techniques |
| --- | --- |
| **Interactive globe** | HTML, CSS, and vanilla JavaScript. A WebGL shader renders the Earth and projects camera coordinates onto the visible hemisphere. A local Python HTTP server serves the UI and the three JPEG panels. |
| **Live video and stabilization** | OpenCV with FFmpeg reads streams in a background thread and gives inference the newest frame. Reconnects reset tracking state. ORB descriptors, Hamming-distance matching, and a RANSAC affine fit align fixed landmarks to each camera’s reference. |
| **Vehicle detection and tracking** | Ultralytics YOLO26n on PyTorch detects cars, trucks, buses, and motorcycles. ByteTrack links detections across frames. Constant-velocity prediction and box overlap recover IDs after brief occlusions. Optional YOLO26n segmentation estimates road contact from the lower mask edge. |
| **Bird’s-eye lane map** | OpenCV and NumPy apply a camera-specific homography to each road-contact point. The map matches the camera’s left-to-right direction, shows trails and IDs, and weights its 30-second occupancy heatmap by elapsed observation time. |
| **Flow, lane changes, and travel time** | A track crossing the blue line contributes to flow by direction, lane, and vehicle group. Lane changes require 0.7 seconds inside an adjacent lane. Interpolated crossing times at the two pink lines feed the median and P90 trip estimates. |
| **Speed, queues, and shockwaves** | Median trajectory slopes and same-lane smoothing estimate vehicle speed. Sustained low speeds and distance gaps identify queues and possible spillback. A median-of-pairwise-slopes fit estimates upstream slowdown propagation. |
| **Reports and exports** | The browser prints a session report when the viewer closes. The desktop app can write per-minute CSV summaries and annotated MP4s. The offline benchmark exports CSV and JSON. |

Road analytics pause when the current view fails alignment. Pekanbaru’s road scale is approximate, so its speed and queue metrics are estimates. Other globe profiles provide geometry-based analytics such as crossings, lane occupancy, and travel time.

![Bird’s-eye lane map detail with vehicle IDs, trails, counting lines, and lane occupancy](docs/images/lane-map-detail.jpg)

*Warmer cells were occupied for a larger share of observed time. Orange markers flag recent lane changes.*

### Code snippets

The live loop preserves tracker state across frames and restricts inference to vehicle classes. [Tracking loop](main.py)

```python
result = model.track(
    frame[y_offset:], persist=True, tracker=str(tracker), conf=0.1, imgsz=image_size,
    classes=list(VEHICLE_GROUPS), device="cpu", verbose=False,
)[0]
```

Each camera’s road quadrilateral maps to a plane measured in lane widths and road depth. [Road projection](road_analytics.py)

```python
matrix = cv2.getPerspectiveTransform(polygon, road_plane)
lateral, distance = cv2.perspectiveTransform(np.float32([[point]]), matrix)[0, 0]
```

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

To reproduce it, use the original local recordings in `.venv` or point `--clips-dir` at their folder. The files are `quality-bronx.mp4`, `quality-brooklyn.mp4`, `us-gowanus.mp4`, and `bandung-ranking-diagnostic.mp4`. The [labels](evaluation/traffic-labels.json) include recording checksums. The command prints results and writes `evaluation-report.csv` and `tracker-benchmark.json`.

```powershell
.\.venv\Scripts\python.exe benchmark_tracking.py evaluation/traffic-labels.json --clips-dir .venv
```

### Live demo check

In a separate **15-second sample per feed** on December 2, 2026, the most consistent views were **Pekanbaru** (68 of 75 frames with confirmed on-road tracks), **Aparecida** (66 of 75), and **Taichung** (41 of 75). Each showed tracks in all three five-second segments. These counts vary with traffic, lighting, and alignment. The optional `rank_cameras.py --seconds 15` measures unique road tracks and refreshes the snapshot shown in the globe list.

Earth imagery from NASA Goddard Space Flight Center’s [Blue Marble](https://science.nasa.gov/earth/earth-observatory/the-blue-marble-true-color-global-imagery-at-1km-resolution/). Camera providers are credited on their dashboards.
