# Current camera calibration

Updated from the configured public feeds on 24 December 2026 (UTC).

Road polygons, lane divisions, map direction and detection crops were visually reviewed in normalized 720 × 480 coordinates. New reference images are stored in camera_references. The desktop presets and original reference images remain available.

Fairfax matches fixed roadside regions to avoid relying on moving vehicles. Bandung uses three references covering different wet-road lighting conditions. The ORB/RANSAC acceptance thresholds are unchanged.

## Validation

Each result below uses a new 40-frame live sample captured after creating the references. Bandung used a third capture after selecting its three references. These measure scene alignment, not detection accuracy, lane assignment accuracy or speed accuracy.

| Camera | Aligned frames |
| --- | --- |
| Fairfax County | 40 / 40 |
| Redwood City | 40 / 40 |
| Oslo | 40 / 40 |
| Aparecida | 38 / 40 |
| New Taipei | 40 / 40 |
| Kaohsiung | 40 / 40 |
| Taichung | 40 / 40 |
| Bandung | 29 / 40 |
| Pekanbaru | 40 / 40 |

All nine profiles rejected a simulated 90-pixel camera displacement. The full YOLO/ByteTrack pipeline was also run on the initial clips, with a further run on the final Bandung clip.

## Limits

Bandung still pauses intermittently under severe glare and changing reflections. Aparecida briefly lost alignment. Other nighttime feeds can align successfully while detecting few vehicles. A successful alignment is not a guarantee of accurate vehicle detections.

Road geometry is based on visual inspection. Pekanbaru retains its provisional 32 m road scale, so its speed and distance figures remain approximate. No surveyed measurements were introduced. A later camera pan, zoom or lighting change may require another reference update.
