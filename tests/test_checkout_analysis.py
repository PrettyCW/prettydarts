"""Checkout observations and bounded comparable windows."""
from analytics import stream_report
from test_analytics import game,finish
from test_foundation import client,register,P
from test_live import headers,new,action

def test_checkout_windows_and_granularity():
    rows=[dict(game(i,[finish()],start=40),dart_type="bar") for i in range(1,6)]
    rows += [dict(game(i,[dict(total=0,checkout_attempts=2),["D20"]],start=40),dart_type="bar") for i in range(6,11)]
    rows += [dict(game(11,[["D20"]],start=40),dart_type="metal")]
    for unit in ("match","leg"):
        d=stream_report(iter(rows),n=5,unit=unit,dart_type="bar",checkout=True)
        a=d["checkout"];c=a["current"];p=a["previous"]
        assert c["finishes"]==p["finishes"]==5
        assert c["known_segments"]==p["known_segments"]==5
        assert c["scores"]==[dict(score=40,eligible=10,finishes=5,visit_pct=50.0,declared_visits=5,attempts=10,declared_finishes=0,attempt_pct=0.0)]
        assert p["scores"][0]["visit_pct"]==100 and p["scores"][0]["attempt_pct"] is None
        assert c["target_accuracy"] is None and c["target_known_darts"]==0
        assert next(s for s in c["segments"] if s["segment"]=="D20")["share"]==100
        assert c["recent"][0]["match_id"]==10 and p["recent"][0]["granularity"]=="total"
        assert a["lifetime"]["highest"]["match_id"]==1
    a=stream_report(iter(rows),period="custom",lo=6,hi=11,prev_lo=1,checkout=True)["checkout"]
    assert a["current"]["finishes"]==a["previous"]["finishes"]==5
    assert "checkout" not in stream_report(iter(rows))

def test_checkout_bounds_empty_and_score_coverage():
    prototype=game(1,[dict(total=60),["MISS","D20"]],start=100)
    d=stream_report((dict(prototype,id=i,played_at=i) for i in range(1,501)),period="lifetime",checkout=True)
    a=d["checkout"];c=a["current"]
    assert c["finishes"]==500 and len(c["recent"])==20
    assert c["recent"][0]["match_id"]==500
    assert len(c["scores"])==2
    assert next(s for s in c["scores"] if s["score"]==100)["visit_pct"]==0
    assert a["previous"]["finishes"]==0 and a["previous"]["highest"] is None
    empty=stream_report(iter([]),checkout=True)["checkout"]["current"]
    assert all(s["share"] is None for s in empty["segments"])
    assert empty["target_accuracy"] is None

def test_checkout_api_owner_equipment_version_and_correction(tmp_path):
    import sqlite3
    from test_history import post
    with client(tmp_path/"db") as a,client(tmp_path/"db") as b:
        register(a);register(b,"checkoutother");h=headers(a)
        r=post(a,h,"detailed",start=40,dart_type="bar",visits=[dict(player=0,mode="dart",darts=["MISS","D20"],checkout_attempts=2)])
        assert r.status_code==201,r.text
        m=r.json();url=P+"/api/stats?start=40&dart_type=bar&checkout=true"
        d=a.get(url).json()
        assert d["filters"]["rule_version"]==1
        assert d["checkout"]["current"]["scores"][0]["attempt_pct"]==50
        assert b.get(url).json()["checkout"]["current"]["finishes"]==0
        assert a.get(url.replace("dart_type=bar","dart_type=metal")).json()["checkout"]["current"]["finishes"]==0
        r=a.post(P+f"/api/history/{m['id']}/correct",headers=h,json=dict(key="checkout-correction-01",revision=m["revision"],reason="Correct finish",visit_id=m["visits"][0]["id"],visit=dict(player=0,mode="dart",darts=["S20","D10"],checkout_attempts=1)))
        assert r.status_code==200,r.text
        c=a.get(url).json()["checkout"]["current"]
        assert c["recent"][0]["segment"]=="D10" and c["scores"][0]["attempt_pct"]==100
        with sqlite3.connect(tmp_path/"db") as db:
            db.execute("UPDATE matches SET rule_version=999 WHERE id=?",(m["id"],))
        assert a.get(url).json()["checkout"]["current"]["finishes"]==0
