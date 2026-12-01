# Fast and Curious

CPU-based traffic analytics for the [Cross Bronx Expressway camera at Arthur Avenue](https://511ny.org/map/Cctv/5482). The app tracks cars, buses, and trucks as **Cars**, and motorcycles as **Motorbikes**.

## Run

From the project folder in PowerShell with Python 3.11:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Press **q** to quit. On macOS or Linux, use `.venv/bin/python`. Ultralytics downloads `yolo26n.pt` if needed. For a lighter preview, add `--fps 5 --imgsz 768`.

```powershell
.\.venv\Scripts\python.exe main.py traffic.mp4 --no-display --output output.mp4
```

You can also pass a direct HLS, HTTP video, or RTSP URL, or use `0` for a webcam. Add `--cross-bronx` to recordings from the same Arthur Avenue view to enable calibrated analytics.

## Features

- **Flow.** The blue lines count each track once in its direction of travel. The overlay shows visible vehicles, total crossings by direction, and crossings by lane and vehicle group over the past 60 seconds.
- **Travel time.** The first pink line starts the timer and the second stops it for the same tracking ID. Each direction shows the five-minute median, 90th percentile, and completed trip count.
- **Speed and congestion.** Vehicle speeds appear above the boxes. The panels show lane medians and sample counts, directional speed bands and P85, and congestion by lane and direction. Congestion labels require at least three recent vehicles.

## How it works

- **Python, OpenCV, NumPy, and Ultralytics.** OpenCV reads and draws video, YOLO26n detects vehicles, and ByteTrack maintains IDs across frames.
- **Perspective calibration.** A homography maps the bottom center of each box to the road plane. The app estimates speed from the median of timed movements, with light smoothing from similarly moving vehicles in the same lane. Distances use nominal lane markings, so speeds are approximate. [FHWA marking guidance](https://mutcd.fhwa.dot.gov/pdfs/11th_Edition/mutcd11thedition.pdf#page=578)
- **Live performance and recovery.** Capture keeps the newest frame for inference at up to 6 FPS. YOLO skips the skyline in the calibrated view. ORB landmark matching pauses analytics if the view changes, and the reader retries dropped connections.
