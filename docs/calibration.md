# Camera calibration and sources

Checked on 24 December 2026 (UTC). The catalogue contains 28 cameras across five countries. Source URLs, coordinates, references, direction labels and lane geometry are versioned in [profiles.json](../camera_references/profiles.json).

## What was checked

The 19 added feeds passed 14 sampled availability and ORB/RANSAC view checks between 21:30 and 21:40 UTC, approximately ten minutes. Three decoded frames were checked per sample. This does not establish continuous availability or guarantee that operators never pan or zoom. Eighteen other candidates were excluded for failed access, changing views, or unsuitable conditions.

All 28 configured sources subsequently returned five fresh decoded frames each. Clips of 20 seconds per camera were replayed through the actual browser processing pipeline. References may use the first half of a clip; alignment is reported only on the second half. The fresh live checks are separate from these recorded clips.

| Camera / direct feed | Road | Calibrated lanes | Held-out alignment | Fresh live alignment | Target FPS |
| --- | --- | --- | ---: | ---: | ---: |
| [Pekanbaru, Indonesia](https://cctv.pekanbaru.go.id/hls/cam-10.200.16.4/index.m3u8) | Soekarno Hattaâ€“Arifin Ahmad | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Aparecida, Brazil](https://d3b8201cy0qzzb.cloudfront.net/out/v1/db7ff89ac2dc4a2fa37f763f27429d86/CMAF_HLS/index.m3u8) | Via Dutra (BR-116) near km 76 | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Taichung, Taiwan](https://cctv-ss04.thb.gov.tw:443/T74-010K+970) | Provincial Expressway 74 at km 10.97 | Toward camera 3; Away from camera 3 | 50/50 | 5/5 | 5 |
| [Redwood City, United States](https://wzmedia.dot.ca.gov/D4/S101_NOF_84_Woodside_Rd.stream/playlist.m3u8) | US-101 near Maple Street, north of Woodside Road | Toward camera 4; Away from camera 4 | 50/50 | 5/5 | 5 |
| [New Taipei, Taiwan](https://cctv-ss08.thb.gov.tw:443/T64-17K+140) | Provincial Expressway 64 at km 17.14 | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Fairfax County, United States](https://media-sfs5.vdotcameras.com/rtplive/NO0328/playlist_sfm4s.m3u8) | US-50 at Route 28, Chantilly | Toward camera 3; Away from camera 3 | 10/50 | 0/5 | 5 |
| [Oslo, Norway](https://kamera.vegvesen.no/public/0329007_1/manifest.m3u8) | E18 at Fiskevollbukta | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Kaohsiung, Taiwan](https://cctv-ss07.thb.gov.tw:443/T88-9K+550) | Provincial Expressway 88 at km 9.55 | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Bandung, Indonesia](https://atcs-dishub.bandung.go.id:1990/PaskalUt/index.m3u8) | Paskalâ€“RSHS underpass, Sukajadi approach | Toward camera 1; Away from camera 1 | 49/50 | 0/5 | 5 |
| [Tracy, United States](https://wzmedia.dot.ca.gov/D10/ALA_EB205_Jct580.stream/playlist.m3u8) | I-205 at I-580 interchange | Toward camera 4; Away from camera 3 | 100/100 | 5/5 | 10 |
| [Livermore, United States](https://wzmedia.dot.ca.gov/D10/ALA_EB580_WO_FlynnRd.stream/playlist.m3u8) | I-580 west of Flynn Road | Toward camera 3; Away from camera 4 | 100/100 | 5/5 | 10 |
| [Eagan north ramps, United States](https://video.dot.state.mn.us/public/C30228.stream/playlist.m3u8) | Cliff Road at I-35E northbound ramps | Right to left 2; Left to right 2 | 50/50 | 5/5 | 5 |
| [Eagan south ramps, United States](https://video.dot.state.mn.us/public/C30227.stream/playlist.m3u8) | Cliff Road at I-35E southbound ramps | Right to left 2; Left to right 2 | 49/50 | 5/5 | 5 |
| [Lake Charles, United States](https://itsstreamingbr2.dotd.la.gov/public/lkc-cam-421.streams/playlist.m3u8) | I-10 at North Thompson Avenue | Toward camera 3; Away from camera 3 | 100/100 | 5/5 | 10 |
| [Port Allen, United States](https://itsstreamingbr.dotd.la.gov/public/br-cam-260.streams/playlist.m3u8) | I-10 eastbound before LA 415 | Toward camera 2; Away from camera 2 | 100/100 | 5/5 | 10 |
| [Fidjane, Norway](https://kamera.vegvesen.no/public/1029002_1/manifest.m3u8) | E39 toward Kristiansand | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Bjorum, Norway](https://kamera.vegvesen.no/public/3001091_1/manifest.m3u8) | E16 toward Sandvika | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Djupdalen, Norway](https://kamera.vegvesen.no/public/0229018_1/manifest.m3u8) | E6 toward Skedsmo | Toward camera 3; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Gardermoen, Norway](https://kamera.vegvesen.no/public/0229019_1/manifest.m3u8) | E16 toward Gardermoen | Toward camera 2; Away from camera 3 | 50/50 | 5/5 | 5 |
| [Sandvika, Norway](https://kamera.vegvesen.no/public/0229009_1/manifest.m3u8) | E18 east toward Drammen | Toward camera 3; Away from camera 3 | 50/50 | 5/5 | 5 |
| [Sonsveien, Norway](https://kamera.vegvesen.no/public/0229002_1/manifest.m3u8) | E6 toward Moss | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Lierskogen, Norway](https://kamera.vegvesen.no/public/0629001_1/manifest.m3u8) | E18 toward Oslo | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Skaret, Norway](https://kamera.vegvesen.no/public/3001092_1/manifest.m3u8) | E16 toward Sandvika | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |
| [Tasikmalaya - Panyerutan, Indonesia](https://atcs.tasikmalayakota.go.id/camera/panyerutanarahnagarawangi.m3u8) | Simpang Panyerutan FIX, Nagarawangi approach | To Nagarawangi 3 | 100/100 | 5/5 | 10 |
| [Tasikmalaya - Pataruman, Indonesia](https://atcs.tasikmalayakota.go.id/camera/patarumanarahnagarawangi.m3u8) | Simpang Pataruman FIX, Nagarawangi approach | To Nagarawangi 3 | 100/100 | 5/5 | 10 |
| [Yogyakarta - McDonalds, Indonesia](https://cctvjss.jogjakota.go.id/kotabaru/ANPR-Jl-FM-Noto-McDonalds.stream/playlist.m3u8) | Jalan F. M. Noto, McDonalds view | Left to right 1; Right to left 1 | 50/50 | 5/5 | 5 |
| [Yogyakarta - Raminten, Indonesia](https://cctvjss.jogjakota.go.id/kotabaru/ANPR-Jl-FM-Noto-Raminten.stream/playlist.m3u8) | Jalan F. M. Noto, Raminten view | Toward camera 1; Away from camera 1 | 50/50 | 5/5 | 5 |
| [Cianjur, Indonesia](https://atcs.cianjurkab.go.id:5443/LieApp/streams/Tugu-Gentur-DrMuwahrdi.m3u8) | Gentur roundabout, Dr. Muwardi approach | Toward camera 2; Away from camera 2 | 50/50 | 5/5 | 5 |

## Geometry and safeguards

Road polygons were visually reviewed in normalized 720 × 480 coordinates. Homographies map each road quadrilateral to its own lane count and longitudinal coordinate. Side-on views use left-to-right/right-to-left labels. Tasikmalaya profiles show one calibrated corridor; the other map column reads “Not in view.” Turning movements and areas outside the polygons are excluded. Lane boundaries are approximate, particularly where road markings are obscured.

ORB/Hamming matching and a RANSAC partial affine fit align fixed scene features. Tracy masks the changing sky. Fairfax masks roadside landmarks and optionally tries pyramidal Lucas–Kanade flow directly against references, with forward/backward consistency checks. This avoids cumulative drift. All 28 profiles rejected an artificial 90-pixel displacement. Small simulated shake and large-pan rejection also pass the functional test.

References include daytime/dusk/night examples where available. These are examples of lighting conditions, not a guarantee of performance under all weather. Reference images are calibration assets and are separate from the hand-labeled evaluation set.

## Current limitations

**Fairfax failed the night-time alignment threshold**, aligning on only 10/50 held-out frames and 0/5 subsequent live frames under rain and strong headlight glare. Its analytics correctly pause when alignment cannot be verified. A preceding dusk sample aligned on 49/50 frames. Use a clearer view for a live demonstration. Aparecida needed a night reference after sunset and then aligned on 50/50 held-out and 5/5 fresh live frames.

The remaining 27 cameras met the replay alignment threshold of 90%. This is a scene-alignment result, not a detection or lane-assignment accuracy score. Several night-time Norwegian and Indonesian samples produced no vehicles; lighting, empty road periods and detection failures have not been separated by manual labels.

Pekanbaru retains a provisional 32 m section scale. Its speed, queue distance and shockwave estimates are approximate. All other profiles deliberately omit physical distance and speed outputs. Counts, flow, occupancy, lane changes and section travel time do not require surveyed distances, but still depend on correct geometry and tracking.

Public feeds can change after these checks. A large pan or zoom requires visual recalibration rather than automatically accepting the new scene. Providers are credited on the camera dashboard. See [evaluation details](evaluation.md) for pipeline results and reproduction commands.

## Local recalibration

Click **Recalibrate** above the lane map while the camera is receiving frames. Review the numbered road outlines on the current image. Drag corners, adjust lane counts or change which direction is on the left of the map as needed, then choose **Apply calibration**. For a lighting-only refresh, leave the outlines unchanged. Arrow keys move a focused corner by one pixel; Shift plus an arrow moves it by ten. Cancel leaves calibration unchanged.

The server checks for a fresh image, sufficient landmarks, valid convex road areas, and consistency with the latest frame before saving. Settings and up to three reference images per camera are stored in `camera_references/local/`, which Git ignores. They reload on restart. The configured preset files remain available. Physical distance scales are cleared when road outlines change; lane calibration does not supply measured distances.

Applying restarts tracking and counters for the selected camera. Earlier segments remain in the terminal report printed when the session closes. Offline camera evaluation also uses any local overrides present, so retain their files when reproducing results.

### Recalibration check, 25 December 2026

Fresh daylight samples had failed alignment for Pekanbaru and Bandung (0/50 held-out frames each). Applying the new control restored live lane analytics on both feeds. Replaying those same samples with the saved local references aligned on 50/50 frames each, with mapped tracks in 100/100 processed Pekanbaru frames and 65/100 Bandung frames. These are alignment and pipeline observations, not detection accuracy scores. Raw results are in `outputs/recalibration-ui/clip-check.json` and `.csv`.

All 26 functional tests passed, including persistence, bad geometry, stale images, featureless frames, large view changes, failed-save rollback, bounded reference storage and camera/session isolation. Browser tests covered corner dragging, keyboard edits, cancel/reopen, apply, and live analytics resuming.
