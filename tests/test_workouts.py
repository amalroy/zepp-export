"""Tests for workout decoding and TCX export."""

import os
import tempfile
from xml.etree.ElementTree import parse as xml_parse

from zepp_export.client import ZeppClient
from zepp_export.decoders import decode_workout_detail
from zepp_export.export import export_tcx

DETAIL = {
    "heart_rate": "8,141;,2;,-1;3,0",
    "speed": "0,0.33;1,1.50;1,2.00",
    "currentDistance": "0,0;1,150;1,350",
    "time_delta_altitude": "1,2312;1,2310;",
    "longitude_latitude": "",
    "time": "0;1;1",
}


class TestDecodeWorkoutDetail:
    def test_heart_rate_is_cumulative(self):
        hr = decode_workout_detail(DETAIL)["heart_rate"]
        assert hr == [
            {"offset": 8, "bpm": 141},
            {"offset": 9, "bpm": 143},
            {"offset": 10, "bpm": 142},
            {"offset": 13, "bpm": 142},
        ]

    def test_absolute_streams(self):
        d = decode_workout_detail(DETAIL)
        assert d["speed"][-1] == {"offset": 2, "mps": 2.0}
        assert d["distance"][-1] == {"offset": 2, "meters": 3.5}
        assert d["altitude"] == [{"offset": 1, "meters": 23.12},
                                 {"offset": 2, "meters": 23.1}]
        assert d["gps"] == []

    def test_gps_deltas(self):
        d = decode_workout_detail({
            "longitude_latitude": "958000000,7650000000;100,-200",
            "time": "0;1",
        })
        assert d["gps"][0] == {"offset": 0, "lat": 9.58, "lon": 76.5}
        assert d["gps"][1]["offset"] == 1
        assert abs(d["gps"][1]["lat"] - 9.580001) < 1e-9

    def test_empty(self):
        d = decode_workout_detail({})
        assert all(v == [] for v in d.values())


class TestNormalizeWorkout:
    def test_sentinels_become_none(self):
        w = ZeppClient._normalize_workout({
            "trackid": "1793280935", "source": "run.x.huami.com", "type": 1,
            "dis": "3526.0", "run_time": "2233", "avg_pace": "0.633",
            "calorie": "300.0", "avg_heart_rate": "146.0", "max_heart_rate": 170,
            "avg_cadence": -1, "altitude_ascend": -1, "VO2_max": 45, "te": 32,
        })
        assert w["type"] == "outdoor_running"
        assert w["distance_meters"] == 3526.0
        assert w["avg_pace_sec_per_km"] == 633.0
        assert w["avg_cadence"] is None
        assert w["altitude_ascend"] is None
        assert w["training_effect"] == 3.2
        assert w["vo2_max"] == 45

    def test_unknown_type(self):
        w = ZeppClient._normalize_workout({"trackid": "1", "type": 99})
        assert w["type"] == "sport_99"


class TestExportTCX:
    def test_writes_trackpoints(self):
        workout = {"start_timestamp": 1793280935, "type": "outdoor_running",
                   "duration_seconds": 13, "distance_meters": 3.5,
                   "calories": 10, "avg_heart_rate": 142, "max_heart_rate": 143}
        with tempfile.NamedTemporaryFile(suffix=".tcx", delete=False) as f:
            path = f.name
        try:
            n = export_tcx(workout, decode_workout_detail(DETAIL), path)
            ns = {"t": "http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"}
            root = xml_parse(path).getroot()
            assert root.find(".//t:Activity", ns).get("Sport") == "Running"
            tps = root.findall(".//t:Trackpoint", ns)
            assert len(tps) == n
            assert tps[0].find("t:Time", ns).text == "2026-10-29T13:35:35Z"
        finally:
            os.unlink(path)
