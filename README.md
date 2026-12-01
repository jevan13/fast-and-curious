# Fast and Curious

Track cars, motorcycles, buses, and trucks with YOLO26n and ByteTrack on CPU. The preview shows each confirmed track's class and ID, with counts for the current frame.

## Install

From the project folder, using Python 3.11:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Use `.venv/bin/python` on macOS or Linux. Ultralytics downloads `yolo26n.pt` on the first run if the weights are absent.

## Run

Save a traffic clip as `traffic.mp4` in the project folder. You can use your own footage or download the [public sample clip](https://raw.githubusercontent.com/soham04mehra/traffic-vision-analytics/main/data/sample_traffic.mp4).

```powershell
.\.venv\Scripts\python.exe main.py traffic.mp4 --output output.mp4
```

Press **q** in the preview window to stop. Use **Ctrl+C** to stop a headless run. Processing a saved clip ends automatically at the last readable frame.

For a webcam, use its index as the source. For a live stream, pass a direct RTSP or HTTP(S) video URL.

```powershell
.\.venv\Scripts\python.exe main.py 0
.\.venv\Scripts\python.exe main.py "rtsp://camera.example/live"
.\.venv\Scripts\python.exe main.py traffic.mp4 --no-display --output output.mp4
```

The saved MP4 contains the annotated frames without audio.
