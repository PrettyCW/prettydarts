"""X01 board observations and like-for-like equipment analytics."""
import json
import sqlite3

import pytest

from analytics import report, stream_report
from test_analytics import game, finish
from test_foundation import client, register, P
from test_history import post
from test_live import action, headers, new


@pytest.mark.parametrize("unit", ["match", "leg"])
@pytest.mark.parametrize("period", ["last", "custom", "lifetime"])
def test_equipment_windows_match_weighted_reference(unit, period):
    records = [
        dict(game(i, [dict(total=0)]*(i%4) + [finish()], start=40),
             dart_type=("bar", "metal", "unspecified")[i%3])
        for i in range(1, 43)
    ]
    args = dict(unit=unit, period=period, n=5, lo=19, hi=41, prev_lo=2)
    combined = stream_report(iter(records), **args, compare_equipment=True)
    assert combined["current"] == report(records, **args)["current"]
    selected_bar = stream_report(iter(records), **args, compare_equipment=True, dart_type="bar")
    assert selected_bar["equipment"] == combined["equipment"]
    bars = [m for m in records if m["dart_type"] == "bar"]
    assert selected_bar["current"] == report(bars, **args)["current"]
    sample_key = "legs" if unit == "leg" else "matches"
    for kind, metrics in combined["equipment"].items():
        expected = report([m for m in records if m["dart_type"] == kind], **args)
        current, previous = expected["current"], expected["previous"]
        assert metrics["records"] == current[sample_key]
        assert metrics["previous_records"] == previous[sample_key]
        assert metrics["previous_known_darts"] == previous["known_darts"]
        assert metrics["previous_average"] == previous["average"]
        assert metrics["average_change"] == expected["average_change"]
        for key in ("average", "known_darts", "consistency", "consistency_visits",
                    "checkout_pct", "checkout_attempts", "checkout_visit_pct",
                    "checkout_eligible_visits"):
            assert metrics[key] == current[key]


def test_exact_segments_and_corrections_exclude_aggregate_routes(tmp_path):
    with client(tmp_path/"db") as c:
        register(c)
        h = headers(c)
        r = post(c, h, "detailed", start=100, dart_type="bar", visits=[
            dict(player=0, mode="total", total=60),
            dict(player=0, mode="dart", darts=["MISS", "D20"], checkout_attempts=2),
        ])
        assert r.status_code == 201, r.text
        match = r.json()
        url = P+"/api/stats?start=100&compare_equipment=true"
        d = c.get(url).json()
        assert d["current"]["known_darts"] == 5
        assert d["current"]["exact_darts"] == 2
        assert d["current"]["segments"] == [
            dict(segment="D20", hits=1, pct=50), dict(segment="MISS", hits=1, pct=50)
        ]
        assert d["equipment"]["bar"]["average"] == 60
        assert d["equipment"]["bar"]["checkout_pct"] == 50
        assert d["equipment"]["metal"]["checkout_pct"] is None
        corrected = c.post(P+f"/api/history/{match['id']}/correct", headers=h, json=dict(
            key="equipment-correction-1", revision=match["revision"], reason="Actual visit",
            visit_id=match["visits"][0]["id"],
            visit=dict(player=0, mode="dart", darts=["MISS","T20","MISS"]),
        ))
        assert corrected.status_code == 200, corrected.text
        d = c.get(url).json()
        assert d["current"]["exact_darts"] == 5
        assert d["current"]["segments"] == [
            dict(segment="MISS", hits=3, pct=60), dict(segment="D20", hits=1, pct=20),
            dict(segment="T20", hits=1, pct=20),
        ]
        assert d["equipment"]["bar"]["known_darts"] == 5


def test_equipment_owner_compatibility_and_payload(tmp_path):
    db = tmp_path/"db"
    with client(db) as a, client(db) as b:
        register(a)
        register(b, "second")
        for c,kind,out_rule in ((a,"bar","double"),(a,"metal","straight"),
                                (a,"unspecified","double"),(b,"metal","double")):
            h = headers(c)
            m = new(c,h,start=40,dart_type=kind,out_rule=out_rule,
                    key=f"equipment-filter-{kind}")
            assert action(c,h,m,player=0,mode="dart",darts=["D20"]).status_code == 200
        h = headers(a)
        m = new(a,h,start=40,dart_type="metal",key="equipment-old-version")
        assert action(a,h,m,player=0,mode="dart",darts=["D20"]).status_code == 200
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE matches SET rule_version=2 WHERE id=?", (m["id"],))
        path = P+"/api/stats?start=40"
        assert "equipment" not in a.get(path).json()
        d = a.get(path+"&compare_equipment=true&dart_type=unspecified").json()
        assert d["current"]["exact_darts"] == 1 and d["filters"]["rule_version"] == 1
        assert d["equipment"]["bar"]["records"] == 1
        assert d["equipment"]["metal"]["records"] == 0
        assert a.get(path+"&compare_equipment=true&out_rule=straight").json()["equipment"]["metal"]["records"] == 1
        assert b.get(path+"&compare_equipment=true").json()["equipment"]["bar"]["records"] == 0

    prototype = game(1, [finish()], start=40)
    rows = (dict(prototype,id=i,played_at=i,dart_type="bar" if i%2 else "metal")
            for i in range(1500))
    d = stream_report(rows, period="lifetime", charts=True, compare_equipment=True)
    assert len(d["charts"]) == 100
    assert len(d["current"]["segments"]) <= 63
    assert all(m["records"] == 750 for m in d["equipment"].values())
    assert len(json.dumps(d["equipment"])) < 1000
