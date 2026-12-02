"""Fixed-view road geometry for the cameras shown on the globe."""
from dataclasses import dataclass
from pathlib import Path

from main import DEFAULT_STREAM, FAIRFAX_STREAM
from road_analytics import (
    CameraView, FAIRFAX_REFERENCES, FAIRFAX_REGIONS, PEKANBARU_REFERENCES, PEKANBARU_REGIONS,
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

    def make_view(self):
        return CameraView(self.references, reference_top=self.reference_top)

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


# Coordinates are in a normalized 720 × 480 frame. The approach quadrilaterals
# list far-left, far-right, near-right, then near-left, excluding turn pockets.
CAMERAS = {
    "fairfax": Camera(
        "Fairfax County", "United States", "US-50 at Route 28, Chantilly", 38.8974, -77.4398,
        FAIRFAX_STREAM, "Virginia 511 / VDOT", "https://511.vdot.virginia.gov/",
        FAIRFAX_REFERENCES, 58, FAIRFAX_REGIONS, 3, 100,
    ),
    "redwood-city": Camera(
        "Redwood City", "United States", "US-101 near Maple Street, north of Woodside Road", 37.4918, -122.22067,
        "https://wzmedia.dot.ca.gov/D4/S101_NOF_84_Woodside_Rd.stream/playlist.m3u8",
        "Caltrans QuickMap", "https://quickmap.dot.ca.gov/",
        (REFERENCES / "redwood-city.jpg",), 135, {
            "Toward camera": ((206, 280), (349, 280), (97, 392), (-130, 392)),
            "Away from camera": ((365, 280), (463, 280), (347, 414), (94, 414)),
        }, 3, 168,
    ),
    "oslo": Camera(
        "Oslo", "Norway", "E18 at Fiskevollbukta", 59.841663, 10.77669,
        "https://kamera.vegvesen.no/public/0329007_1/manifest.m3u8",
        "Statens vegvesen (NLOD)", "https://www.vegvesen.no/trafikk/",
        (REFERENCES / "oslo.jpg",), 26, {
            "Toward camera": ((133, 251), (173, 208), (693, 348), (500, 465)),
            "Away from camera": ((246, 184), (264, 165), (812, 290), (774, 346)),
        }, 2, 115, road_only=True,
    ),
    "aparecida": Camera(
        "Aparecida", "Brazil", "Via Dutra (BR-116) near km 76", -22.85, -45.24,
        "https://d3b8201cy0qzzb.cloudfront.net/out/v1/db7ff89ac2dc4a2fa37f763f27429d86/CMAF_HLS/index.m3u8",
        "CCR RioSP", "https://www.motiva.com.br/rodovias/riosp/",
        (REFERENCES / "aparecida.jpg",), 32, {
            "Toward camera": ((83, 151), (175, 151), (520, 350), (225, 350)),
            "Away from camera": ((186, 151), (300, 151), (703, 320), (496, 320)),
        }, 2, 75, road_only=True,
    ),
    "new-taipei": Camera(
        "New Taipei", "Taiwan", "Provincial Expressway 64 at km 17.14", 25.04416667, 121.4788611,
        "https://cctv-ss08.thb.gov.tw:443/T64-17K+140",
        "Taiwan Highway Bureau", "https://www.thb.gov.tw/",
        (REFERENCES / "new-taipei.jpg",), 25, {
            "Toward camera": ((116, 108), (181, 108), (225, 342), (-38, 342)),
            "Away from camera": ((195, 108), (234, 108), (465, 342), (287, 342)),
        }, 2, 45, arrival_timestamps=True,
    ),
    "kaohsiung": Camera(
        "Kaohsiung", "Taiwan", "Provincial Expressway 88 at km 9.55", 22.59214592, 120.4303131,
        "https://cctv-ss07.thb.gov.tw:443/T88-9K+550",
        "Taiwan Highway Bureau", "https://www.thb.gov.tw/",
        (REFERENCES / "kaohsiung.jpg",), 24, {
            "Toward camera": ((396, 121), (471, 121), (160, 311), (-130, 311)),
            "Away from camera": ((482, 121), (558, 121), (521, 353), (167, 353)),
        }, 2, 53, arrival_timestamps=True, road_only=True,
    ),
    "taichung": Camera(
        "Taichung", "Taiwan", "Provincial Expressway 74 at km 10.97", 24.1821226, 120.6354903,
        "https://cctv-ss04.thb.gov.tw:443/T74-010K+970",
        "Taiwan Highway Bureau", "https://www.thb.gov.tw/",
        (REFERENCES / "taichung.jpg",), 20, {
            "Toward camera": ((230, 143), (306, 143), (206, 382), (-115, 382)),
            "Away from camera": ((351, 143), (429, 143), (756, 382), (393, 382)),
        }, 3, 57, arrival_timestamps=True, road_only=True,
    ),
    "bandung": Camera(
        "Bandung", "Indonesia", "Paskal–RSHS underpass, Sukajadi approach", -6.900317, 107.597399,
        "https://atcs-dishub.bandung.go.id:1990/PaskalUt/index.m3u8",
        "ATCS Bandung", "https://atcs-dishub.bandung.go.id/",
        (REFERENCES / "bandung.jpg",), 60, {
            "Toward camera": ((338, 130), (440, 130), (690, 343), (396, 343)),
            "Away from camera": ((215, 130), (316, 130), (373, 343), (76, 343)),
        }, 1, 55, left_direction="Away from camera", road_only=True,
    ),
    "pekanbaru": Camera(
        "Pekanbaru", "Indonesia", "Soekarno Hatta–Arifin Ahmad", 0.456, 101.419,
        DEFAULT_STREAM, "Pekanbaru CCTV", "https://cctv.pekanbaru.go.id/cam",
        PEKANBARU_REFERENCES, 10, PEKANBARU_REGIONS, 2, 60, PEKANBARU_SECTION_METRES,
        left_direction="Away from camera",
    ),
}

