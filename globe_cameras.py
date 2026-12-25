"""Fixed-view road geometry for the cameras shown on the globe."""
from dataclasses import dataclass
from pathlib import Path
import json

from camera_calibration import load_override
from road_analytics import CameraView, RoadAnalytics, SECTION_METRES


REFERENCES = Path(__file__).with_name("camera_references")


@dataclass(frozen=True)
class Camera:
    city: str
    country: str
    road: str
    lat: float
    lon: float
    url: str
    provider: str
    provider_url: str
    references: tuple
    reference_top: int
    regions: dict
    lanes: int
    crop: int
    metres: float | None = None
    arrival_timestamps: bool = False
    left_direction: str = "Toward camera"
    road_only: bool = False
    landmark_regions: tuple = ()
    lane_counts: dict | None = None
    direction_labels: dict | None = None
    forward_directions: tuple | None = None
    fps: int = 5
    optical_flow: bool = False

    def make_view(self):
        return CameraView(self.references, reference_top=self.reference_top,
                          landmark_regions=self.landmark_regions, optical_flow=self.optical_flow)

    def make_analytics(self, width, height):
        return RoadAnalytics(
            width, height, self.regions, metric_calibrated=self.metres is not None,
            section_metres=self.metres or SECTION_METRES, lanes_per_direction=self.lanes,
            lane_counts=self.lane_counts, direction_labels=self.direction_labels,
            forward_directions=self.forward_directions,
        )

    def public(self, camera_id):
        return {
            "id": camera_id, "city": self.city, "country": self.country, "road": self.road,
            "lat": self.lat, "lon": self.lon, "provider": self.provider, "provider_url": self.provider_url,
            "distance_note": "Speed and queue distance estimates use an approximate road scale."
            if self.metres is not None else "This view supports lane analytics without distance-based estimates.",
        }


def load_cameras():
    """Load road geometry and references from the versioned camera registry."""
    records = json.loads((REFERENCES / "profiles.json").read_text(encoding="utf-8"))
    cameras = {}
    for record in records:
        camera_id = record.pop("id")
        if camera_id in cameras:
            raise ValueError(f"Duplicate camera ID {camera_id}")
        record["references"] = tuple(REFERENCES / name for name in record["references"])
        camera = Camera(**record)
        if not camera.regions or any(len(points) != 4 for points in camera.regions.values()):
            raise ValueError(f"Invalid road geometry for {camera_id}")
        cameras[camera_id] = load_override(camera_id, camera)
    return cameras


CAMERAS = load_cameras()
CAMERA_ORDER = tuple(CAMERAS)
