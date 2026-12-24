"""Fixed-view road geometry for the cameras shown on the globe."""
from dataclasses import dataclass
from pathlib import Path

from main import DEFAULT_STREAM, FAIRFAX_STREAM
from road_analytics import (
    CameraView,
    PEKANBARU_SECTION_METRES, SECTION_METRES, RoadAnalytics,
)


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

    def make_view(self):
        return CameraView(self.references, reference_top=self.reference_top, landmark_regions=self.landmark_regions)

    def make_analytics(self, width, height):
        return RoadAnalytics(
            width, height, self.regions, metric_calibrated=self.metres is not None,
            section_metres=self.metres or SECTION_METRES, lanes_per_direction=self.lanes,
        )

    def public(self, camera_id):
        return {
            "id": camera_id, "city": self.city, "country": self.country, "road": self.road,
            "lat": self.lat, "lon": self.lon, "provider": self.provider, "provider_url": self.provider_url,
            "distance_note": "Speed and queue distance estimates use an approximate road scale."
            if self.metres is not None else "This view supports lane analytics without distance-based estimates.",
        }


# Refreshed against live feeds on 2026-12-24 UTC, using visual road geometry.
# Coordinates are in a normalized 720 × 480 frame. The approach quadrilaterals
# list far-left, far-right, near-right, then near-left, excluding turn pockets.
CAMERAS = {
    "fairfax": Camera(
        "Fairfax County", "United States", "US-50 at Route 28, Chantilly", 38.8974, -77.4398,
        FAIRFAX_STREAM, "Virginia 511 / VDOT", "https://511.vdot.virginia.gov/",
        tuple(REFERENCES / f"fairfax-current-{light}.jpg" for light in ("a", "b")), 58, {
            "Toward camera": ((145, 140), (267, 140), (815, 412), (338, 412)),
            "Away from camera": ((247, 102), (342, 102), (810, 249), (562, 249)),
        }, 3, 100,
        road_only=True,
        # Match fixed poles, trees and roadside scenery instead of moving traffic.
        landmark_regions=(((0, 58), (155, 58), (155, 288), (0, 288)),
                          ((350, 58), (720, 58), (720, 116), (350, 116))),
    ),
    "redwood-city": Camera(
        "Redwood City", "United States", "US-101 near Maple Street, north of Woodside Road", 37.4918, -122.22067,
        "https://wzmedia.dot.ca.gov/D4/S101_NOF_84_Woodside_Rd.stream/playlist.m3u8",
        "Caltrans QuickMap", "https://quickmap.dot.ca.gov/",
        tuple(REFERENCES / f"redwood-city-current-{light}.jpg" for light in ("a", "b")), 135, {
            "Toward camera": ((354, 265), (398, 265), (628, 416), (425, 416)),
            "Away from camera": ((405, 265), (446, 265), (733, 387), (581, 387)),
        }, 4, 220,
        road_only=True,
    ),
    "oslo": Camera(
        "Oslo", "Norway", "E18 at Fiskevollbukta", 59.841663, 10.77669,
        "https://kamera.vegvesen.no/public/0329007_1/manifest.m3u8",
        "Statens vegvesen (NLOD)", "https://www.vegvesen.no/trafikk/",
        tuple(REFERENCES / f"oslo-current-{light}.jpg" for light in ("a", "b")), 26, {
            "Toward camera": ((133, 251), (173, 208), (693, 348), (500, 465)),
            "Away from camera": ((246, 184), (264, 165), (812, 290), (774, 346)),
        }, 2, 115,
        road_only=True,
    ),
    "aparecida": Camera(
        "Aparecida", "Brazil", "Via Dutra (BR-116) near km 76", -22.85, -45.24,
        "https://d3b8201cy0qzzb.cloudfront.net/out/v1/db7ff89ac2dc4a2fa37f763f27429d86/CMAF_HLS/index.m3u8",
        "CCR RioSP", "https://www.motiva.com.br/rodovias/riosp/",
        tuple(REFERENCES / f"aparecida-current-{light}.jpg" for light in ("a", "b")), 32, {
            "Toward camera": ((56, 138), (143, 138), (615, 450), (269, 450)),
            "Away from camera": ((159, 138), (282, 138), (741, 380), (510, 380)),
        }, 2, 75,
        road_only=True,
    ),
    "new-taipei": Camera(
        "New Taipei", "Taiwan", "Provincial Expressway 64 at km 17.14", 25.04416667, 121.4788611,
        "https://cctv-ss08.thb.gov.tw:443/T64-17K+140",
        "Taiwan Highway Bureau", "https://www.thb.gov.tw/",
        tuple(REFERENCES / f"new-taipei-current-{light}.jpg" for light in ("a", "b")), 25, {
            "Toward camera": ((122, 130), (189, 130), (291, 420), (-61, 420)),
            "Away from camera": ((204, 130), (271, 130), (538, 420), (331, 420)),
        }, 2, 45,
        arrival_timestamps=True, road_only=True,
    ),
    "kaohsiung": Camera(
        "Kaohsiung", "Taiwan", "Provincial Expressway 88 at km 9.55", 22.59214592, 120.4303131,
        "https://cctv-ss07.thb.gov.tw:443/T88-9K+550",
        "Taiwan Highway Bureau", "https://www.thb.gov.tw/",
        tuple(REFERENCES / f"kaohsiung-current-{light}.jpg" for light in ("a", "b")), 24, {
            "Toward camera": ((424, 132), (567, 132), (458, 420), (69, 420)),
            "Away from camera": ((343, 132), (406, 132), (-25, 340), (-216, 340)),
        }, 2, 53,
        arrival_timestamps=True, left_direction="Away from camera", road_only=True,
    ),
    "taichung": Camera(
        "Taichung", "Taiwan", "Provincial Expressway 74 at km 10.97", 24.1821226, 120.6354903,
        "https://cctv-ss04.thb.gov.tw:443/T74-010K+970",
        "Taiwan Highway Bureau", "https://www.thb.gov.tw/",
        tuple(REFERENCES / f"taichung-current-{light}.jpg" for light in ("a", "b")), 20, {
            "Toward camera": ((206, 133), (317, 133), (200, 420), (-225, 420)),
            "Away from camera": ((348, 133), (451, 133), (763, 420), (385, 420)),
        }, 3, 57,
        arrival_timestamps=True, road_only=True,
    ),
    "bandung": Camera(
        "Bandung", "Indonesia", "Paskal–RSHS underpass, Sukajadi approach", -6.900317, 107.597399,
        "https://atcs-dishub.bandung.go.id:1990/PaskalUt/index.m3u8",
        "ATCS Bandung", "https://atcs-dishub.bandung.go.id/",
        tuple(REFERENCES / f"bandung-current-{light}.jpg" for light in ("a", "b", "c")), 60, {
            "Toward camera": ((335, 105), (407, 105), (738, 354), (388, 354)),
            "Away from camera": ((259, 105), (320, 105), (375, 354), (66, 354)),
        }, 1, 55,
        left_direction="Away from camera", road_only=True,
    ),
    "pekanbaru": Camera(
        "Pekanbaru", "Indonesia", "Soekarno Hatta–Arifin Ahmad", 0.456, 101.419,
        DEFAULT_STREAM, "Pekanbaru CCTV", "https://cctv.pekanbaru.go.id/cam",
        tuple(REFERENCES / f"pekanbaru-current-{light}.jpg" for light in ("a", "b")), 10, {
            "Toward camera": ((269, 103), (422, 103), (482, 356), (17, 356)),
            "Away from camera": ((178, 103), (246, 103), (22, 288), (-158, 288)),
        }, 2, 60, PEKANBARU_SECTION_METRES,
        left_direction="Away from camera", road_only=True,
    ),
}


# Keep the demo camera order stable without depending on an old benchmark.
CAMERA_ORDER = (
    "pekanbaru", "aparecida", "taichung", "redwood-city", "new-taipei",
    "fairfax", "oslo", "kaohsiung", "bandung",
)
