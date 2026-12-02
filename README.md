# Fast and Curious

CPU-based live traffic analytics with vehicle tracking, lane-level metrics, and a bird's-eye map. The default feed shows Soekarno Hatta–Arifin Ahmad in Pekanbaru, Indonesia. **Cars** includes cars, buses, and trucks. **Motorbikes** includes motorcycles. [Pekanbaru camera directory](https://cctv.pekanbaru.go.id/cam)

![Live Pekanbaru preview with directional analytics on the left, tracked vehicle footage in the center, and a bird’s-eye lane map on the right](docs/images/live-traffic-preview.jpg)

*Live Pekanbaru preview. Green boxes mark cars, yellow boxes mark motorbikes, blue lines count crossings, and pink lines time trips.*

## Run

From the project folder in PowerShell with Python 3.11:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Press **q** to quit. On macOS or Linux, use `.venv/bin/python`. Model weights download on first use if needed.

```powershell
# Save minute-by-minute summaries from the live feed
.\.venv\Scripts\python.exe main.py --csv session.csv

# Record a matched Pekanbaru clip with vehicle outlines and analytics
.\.venv\Scripts\python.exe main.py pekanbaru.mp4 --pekanbaru --footprints --no-display --output output.mp4
```

Pass a direct HLS, HTTP video, or RTSP URL, a local video path, or `0` for a webcam. Use `--fairfax` or `--cross-bronx` to open those cameras or apply their profiles to matching recordings. For a lighter preview, add `--fps 5 --imgsz 768`.

## Features

| Feature | What the app shows |
| --- | --- |
| Vehicle tracking | Class, tracking ID, and estimated speed above each box. Optional segmentation adds vehicle contours and a road-contact point. |
| Flow and travel time | Current vehicle counts, running crossing totals by direction, 60-second crossings by lane and vehicle group, and five-minute median and P90 trip times. |
| Lane changes and occupancy | Confirmed transitions, recent vehicle trails, and a 30-second occupancy heatmap in the side-by-side lane map. |
| Congestion and queues | Speed distributions, congestion by lane and direction, estimated queue length, and possible spillback. An upstream shockwave is shown when the data supports a fit. |
| Session history | CSV summaries by minute and direction, including the final partial minute. Saved MP4s include the analytics and lane map. |

![Close-up of the live two-direction lane map, showing vehicle IDs, trails, counting lines, and the occupancy heatmap](docs/images/lane-map-detail.jpg)

*Lane map detail. Warmer cells were occupied for a larger share of observed time. Orange vehicle markers indicate confirmed lane changes.*

## Implementation logic

1. **Capture and align.** OpenCV reads the newest live frame for inference at up to 6 FPS. ORB matches static landmarks, and a RANSAC affine fit corrects small camera shifts. An unclear or changed view pauses calibrated metrics while vehicle detection continues.
2. **Detect and track.** Ultralytics YOLO26n detects vehicles and ByteTrack links them across frames. Motion prediction and box overlap recover clear ID matches after brief gaps. With `--footprints`, YOLO26n segmentation estimates ground contact from the mask’s lower edge. Regular detection uses the box’s bottom center.
3. **Project onto the road.** A NumPy/OpenCV homography maps each contact point into a road coordinate system. Crossings follow the same ID through the blue line. Trip timing follows it between both pink lines. Lane changes require 0.7 seconds inside the adjacent lane.
4. **Aggregate trajectories.** The app smooths speed over recent movement, weights occupancy by elapsed video time, and estimates upstream shockwave speed from the times and locations where vehicles slow down in the same lane.

Pekanbaru models two monitored lanes per direction. Its provisional 32 m road scale makes speed readings approximate. Fairfax supports the lane map, crossing counts, and travel time. Distance-based metrics require a matching distance calibration.

## Tracker benchmark

Run the same labeled clips through ByteTrack, ByteTrack with motion recovery, and BoT-SORT ReID. The benchmark uses one-to-one box matches at IoU ≥ 0.50 and records matched boxes, ID switches, optional occlusion-pair continuity, and CPU processing times.

```powershell
.\.venv\Scripts\python.exe benchmark_tracking.py .venv/tracking-quality-labels.json
```

Place the label JSON next to its matching clips. Each optional occlusion pair has two `endpoints` entries of the form `[seconds, [x1, y1, x2, y2]]`.
