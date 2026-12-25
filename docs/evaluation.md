# Evaluation results

Detection/tracking benchmark and initial camera replay evaluated on 24 December 2026 (UTC). Recalibration and functional checks updated on 25 December 2026. Generated CSV/JSON reports and input recordings remain under the ignored `outputs/` folder. The original four labeled benchmark clips remain local in `.venv/`.

## Scope

Three checks serve different purposes. The existing manual labels score detection/tracking on four fixed recordings. Short recordings from all 28 current cameras exercise the application and scene alignment. Deterministic tests check metric logic on known trajectories. Passing a pipeline or logic test does not establish real-world accuracy.

Python 3.11.9, OpenCV 5.1.0 and Ultralytics 8.4.224 were used with CPU inference. The browser application processes one selected camera at a time.

## Labeled detection and tracking

The unchanged annotation set contains **107 scored vehicle boxes on 18 sampled frames from four clips**. Boxes match one-to-one at IoU ≥ 0.50, class-agnostically, inside each labeled region of interest. Scores are precision/recall at one operating point, not mAP or a class-classification score. Clips are validated against the SHA-256 checksums stored with the [labels](../evaluation/traffic-labels.json).

| Mode | TP | FP | FN | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| YOLO26n detection | 53 | 18 | 54 | 74.6% | 49.5% |
| ByteTrack | 37 | 2 | 70 | 94.9% | 34.6% |
| ByteTrack + motion recovery | 37 | 2 | 70 | 94.9% | 34.6% |
| BoT-SORT ReID | 38 | 2 | 69 | 95.0% | 35.5% |

The same clips, sampling rate (6 FPS) and image size (960) were used across modes. BoT-SORT is an offline comparison; the live app continues using ByteTrack with motion recovery. The new camera replay uses its own live tracker configuration and 768-pixel inference, so these labeled scores do not describe the 19 added cameras.

| Targeted event check | Result |
| --- | --- |
| Two labeled Bronx occlusions | ByteTrack preserved 0/2 identities; motion recovery 2/2; BoT-SORT ReID 2/2 |
| Seven audited crossings in one Bronx lane | 7 matched, 0 missed, 0 duplicates; median timestamp error 0.55 s |

These are small targeted samples. Gowanus contributes 60/107 boxes and many small crowded vehicles; detector recall there remains 20.0%. Speed, travel time, queue/spillback, congestion, lane changes, occupancy and shockwaves have no manually labeled accuracy score. No additional manual labels were created for this integration.

## Current camera pipeline

All 28 sources opened and returned live frames. The recorded pipeline processed **3,400 frames** across 28 approximately 20-second clips without a processing exception. Held-out alignment passed the ≥90% threshold for **27/28 profiles**; Fairfax is unstable at night. All 28 rejected a simulated 90-pixel displacement. See [calibration and direct sources](calibration.md).

The table counts frames containing at least one displayed vehicle or confirmed projected track. It does not count unique vehicles and is not a detection recall estimate. A zero cannot distinguish an empty road from missed vehicles without manual review.

| Camera | Frames processed | Frames displaying vehicles | Frames with mapped tracks | Offline FPS |
| --- | ---: | ---: | ---: | ---: |
| Pekanbaru | 100 | 1 | 0 | 11.61 |
| Aparecida | 100 | 58 | 58 | 13.08 |
| Taichung | 100 | 7 | 3 | 15.43 |
| Redwood City | 100 | 60 | 60 | 17.42 |
| New Taipei | 100 | 6 | 4 | 16.10 |
| Fairfax County | 100 | 1 | 0 | 5.78 |
| Oslo | 100 | 8 | 7 | 16.77 |
| Kaohsiung | 100 | 2 | 0 | 15.74 |
| Bandung | 100 | 0 | 0 | 17.01 |
| Tracy | 200 | 75 | 75 | 15.49 |
| Livermore | 200 | 200 | 200 | 14.55 |
| Eagan north ramps | 100 | 50 | 50 | 15.20 |
| Eagan south ramps | 100 | 44 | 43 | 14.47 |
| Lake Charles | 200 | 200 | 200 | 15.42 |
| Port Allen | 200 | 92 | 91 | 14.52 |
| Fidjane | 100 | 0 | 0 | 16.19 |
| Bjorum | 100 | 0 | 0 | 16.79 |
| Djupdalen | 100 | 0 | 0 | 19.52 |
| Gardermoen | 100 | 0 | 0 | 14.93 |
| Sandvika | 100 | 1 | 0 | 17.04 |
| Sonsveien | 100 | 0 | 0 | 18.22 |
| Lierskogen | 100 | 0 | 0 | 16.62 |
| Skaret | 100 | 0 | 0 | 17.44 |
| Tasikmalaya - Panyerutan | 200 | 10 | 9 | 18.54 |
| Tasikmalaya - Pataruman | 200 | 2 | 1 | 15.57 |
| Yogyakarta - McDonalds | 100 | 0 | 0 | 15.01 |
| Yogyakarta - Raminten | 100 | 11 | 11 | 15.80 |
| Cianjur | 100 | 0 | 0 | 16.52 |

Median replay throughput was **15.77 FPS**, ranging from **5.78 to 19.52 FPS**. This includes decode, per-camera model initialization, inference, stabilization, metrics and JPEG encoding. It excludes network delivery and browser rendering. These are single-run local measurements, not a hardware-independent performance guarantee.

Most profiles target 5 FPS. Tracy, Livermore, Lake Charles, Port Allen and both Tasikmalaya views target 10 FPS because 5 FPS created large inter-frame movements and poor track association. Frames are consumed from the newest available position. HLS buffering at the provider can still introduce delay.

**Best views observed in these clips:** Livermore and Lake Charles had displayed vehicles and mapped tracks on 200/200 frames. Port Allen had mapped tracks on 91/200. These observations are time-dependent. Norwegian views were dark and several Indonesian clips produced few or no detections.

## Functional and browser checks

The latest suite has **26 passing functional tests**, including the original 14 metric checks and 12 recalibration checks. They cover profile loading and map rendering, unequal lane projection, both crossing directions without duplicates, interpolated section travel time, lane-change dwell and jitter, one-way views, queue/spillback, time-weighted occupancy, speed distributions, known projected speeds, suppression of physical speeds without a scale, temporary stream waits, optical-flow shake correction/pan rejection, and an upstream shockwave trajectory.

Headless Chrome verified all 28 directory entries, globe buttons and switcher options, with no overlapping buttons in the Norway cluster and no JavaScript exceptions. Live Livermore, Eagan north ramps, Tasikmalaya–Panyerutan and Lake Charles dashboards each returned changing video and lane-map images. The analytics/video/map column order and camera switching passed. Results are in `outputs/browser-validation.json`; current screenshots are in the README.

## Reproduce locally

Run these commands from the project folder after installing dependencies. On macOS/Linux replace the Python executable with `.venv/bin/python`.

```powershell
New-Item -ItemType Directory -Force outputs | Out-Null
./.venv/Scripts/python.exe -m unittest discover -s tests -v
./.venv/Scripts/python.exe benchmark_tracking.py evaluation/traffic-labels.json --clips-dir .venv --csv outputs/evaluation-report.csv --output outputs/tracker-benchmark.json
./.venv/Scripts/python.exe evaluate_cameras.py --clips-dir outputs/integration-28 --csv outputs/camera-evaluation.csv --output outputs/camera-evaluation.json
```

For the labeled benchmark, provide the original `quality-bronx.mp4`, `quality-brooklyn.mp4`, `us-gowanus.mp4` and `bandung-ranking-diagnostic.mp4`. Different recordings cannot reuse these labels. For the camera replay, provide `<camera-id>.mp4` per profile, such as `livermore-i580.mp4`; `--ids livermore-i580 lake-charles-i10` limits a run. The current local samples are available in `outputs/integration-28/`. Recordings are not included in Git. New live recordings will produce different observations.

The camera evaluator records clip checksums, input dimensions/FPS, registry checksum, effective geometry and reference-image checksums, package versions, alignment results and pipeline counters in JSON, plus a flat CSV. Local calibration overrides affect a run and must be retained to reproduce it. It reports unstable calibration separately from runtime errors. Add `--previews outputs/previews` to save annotated stills. No accuracy score is generated without ground truth.

## Recalibration regression, 25 December 2026

Fresh daylight clips from Pekanbaru and Bandung initially aligned on 0/50 held-out frames each against their night-time references. Browser tests used the new Recalibrate control to refresh the references while keeping the road geometry. The same clips then aligned on 50/50 held-out frames each, with mapped tracks in 100/100 processed Pekanbaru frames and 65/100 Bandung frames. These results measure alignment and pipeline behavior, rather than detection accuracy.

The new tests cover valid preset geometry, persistence, preservation or removal of physical scales, failed-save rollback, rejection of featureless frames and large view changes, bounded reference storage, malformed saved settings, changed sources, stale frames, camera/viewer/preview isolation and selected-camera restart with session history preserved. Browser checks also exercised pointer and keyboard edits, cancel/reopen, apply and live analytics resuming. Raw regression results remain in `outputs/recalibration-ui/clip-check.json` and `.csv`.
