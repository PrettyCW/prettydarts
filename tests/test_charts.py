"""Graph data uses the same weighted facts and coverage as existing statistics."""
from analytics import report,stream_report
from test_analytics import game,finish
from test_final_qa import mixed
from test_foundation import client,register,P
from test_live import headers,new,action

def test_chart_windows_match_reference():
    rows=mixed()
    for unit in ("match","leg"):
        for n in (5,10,20,50,250):
            d=stream_report(iter(rows),unit=unit,n=n,charts=True)
            original=stream_report(iter(rows),unit=unit,n=n)
            assert {k:v for k,v in d.items() if k!="charts"}==original
            chart=d["charts"][-1];c=d["current"]
            assert chart["first9"]==c["prefix"]["9"]["average"]
            for a,b in (("scoring","scoring_average"),("checkout_pct","checkout_pct"),("checkout_visit_pct","checkout_visit_pct"),("bust_rate","bust_rate"),("consistency","consistency"),("darts_per_win","darts_per_win"),("known_darts","known_darts"),("checkout_attempts","checkout_attempts"),("visits","visits")):
                assert chart[a]==c[b],(unit,n,a,chart[a],c[b])
            for threshold in (100,140,180):
                assert chart[f"rate{threshold}"]==c["thresholds"][str(threshold)]["per100"]
            for w in (10,20,50):
                assert chart[f"rolling{w}"]==report(rows,unit=unit,n=w)["current"]["average"]
            assert chart["career"]==report(rows,unit=unit,period="lifetime")["current"]["average"]

def test_chart_weighting_date_range_and_missing_counts():
    a=game(1,[dict(total=120)]*3+[dict(total=101),finish()])
    b=game(2,[dict(total=60)]*7+[dict(total=41),finish()])
    d=stream_report(iter([a,b]),period="custom",lo=2,hi=3,prev_lo=1,n=10,charts=True)
    assert len(d["charts"])==1
    p=d["charts"][0]
    assert p["average"]==round(3*501/25,2)
    assert p["career"]==p["rolling10"]==round(3*1002/38,2)
    assert p["known_darts"]==38
    unknown=game(3,[dict(bust=True),dict(total=0,checkout_attempts=2),finish()],start=40)
    p=stream_report(iter([unknown]),charts=True)["charts"][0]
    assert p["first9"] is None and p["darts_per_win"] is None
    assert p["checkout_pct"]==0 and p["checkout_attempts"]==2
    assert stream_report(iter([]),charts=True)["charts"]==[]

def test_chart_points_bounded_and_optional():
    prototype=game(1,[finish()],start=40)
    def rows():
        for i in range(1500):yield dict(prototype,id=i+1,played_at=i+1)
    d=stream_report(rows(),period="lifetime",charts=True,n=250)
    assert len(d["charts"])==100 and d["trend_total"]==1500
    assert d["charts"][0]["match_id"]==1401
    assert d["charts"][-1]["known_darts"]==250
    assert d["charts"][-1]["career"]==120
    assert "charts" not in stream_report(rows())

def test_chart_api_filters_and_owner(tmp_path):
    with client(tmp_path/"db") as a,client(tmp_path/"db") as b:
        register(a);register(b,"another");h=headers(a)
        for i,(kind,darts) in enumerate([("bar",["D20"]),("metal",["MISS","D20"])]):
            m=new(a,h,start=40,dart_type=kind,key=f"chart-game-{i:08}")
            assert action(a,h,m,player=0,mode="dart",darts=darts).status_code==200
        d=a.get(P+"/api/stats?start=40&charts=true&dart_type=bar").json()
        assert len(d["charts"])==1 and d["charts"][0]["average"]==120
        assert a.get(P+"/api/stats?start=40&charts=true").json()["charts"][-1]["career"]==80
        assert b.get(P+"/api/stats?start=40&charts=true").json()["charts"]==[]
        assert "charts" not in a.get(P+"/api/stats?start=40").json()


def test_improvement_nonoverlap_coverage_and_exact_dart_samples():
    rows=[]
    for i in range(1,81):
        darts=["MISS","D20"] if i<=40 else ["D20"]
        rows.append(dict(game(i,[darts],start=40),dart_type="bar"))
    # Aggregate checkout must contribute to performance, never the board.
    rows.append(dict(game(81,[finish()],start=40),dart_type="bar"))
    rows.append(dict(game(82,[["MISS","MISS","D20"]],start=40),dart_type="metal"))
    d=stream_report(iter(rows),n=10,dart_type="bar",improvement=True)
    b=d["dart_comparison"]
    assert b["current"]["darts"]==100 and b["previous"]["darts"]==20
    assert sum(s["hits"] for s in b["current"]["segments"])==100
    assert {s["segment"]:s["hits"] for s in b["previous"]["segments"]}=={"D20":10,"MISS":10}
    assert {s["segment"]:s["hits"] for s in b["current"]["segments"]}=={"D20":70,"MISS":30}
    m={v["metric"]:v for v in d["improvement"]["metrics"]}
    assert m["average"]["current"]==120 and m["average"]["previous"]==120
    assert m["checkout_pct"]["change"] is None
    assert m["average"]["current_n"]==10
    e=stream_report(iter(rows),period="custom",lo=20,hi=41,prev_lo=1,improvement=True)
    assert e["dart_comparison"]["current"]["darts"]==80
    assert e["dart_comparison"]["previous"]["darts"]==0
    assert stream_report(iter([]),improvement=True)["improvement"]["metrics"][0]["change"] is None
    assert "improvement" not in stream_report(iter(rows))

def test_improvement_api_ownership_equipment_and_correction(tmp_path):
    import sqlite3
    from test_history import post
    with client(tmp_path/"db") as a,client(tmp_path/"db") as b:
        register(a);register(b,"second");h=headers(a)
        r=post(a,h,"detailed",start=100,dart_type="bar",visits=[
            dict(player=0,mode="total",total=60),
            dict(player=0,mode="dart",darts=["MISS","D20"],checkout_attempts=2)])
        assert r.status_code==201,r.text
        m=r.json()
        url=P+"/api/stats?start=100&dart_type=bar&improvement=true"
        d=a.get(url).json()
        assert d["filters"]["rule_version"]==1
        assert d["dart_comparison"]["current"]["darts"]==2
        assert b.get(url).json()["dart_comparison"]["current"]["darts"]==0
        assert a.get(url.replace("dart_type=bar","dart_type=metal")).json()["dart_comparison"]["current"]["darts"]==0
        r=a.post(P+f"/api/history/{m['id']}/correct",headers=h,json=dict(
            key="improvement-correction-01",revision=m["revision"],reason="Correct actual darts",
            visit_id=m["visits"][0]["id"],visit=dict(player=0,mode="dart",darts=["MISS","T20","MISS"])))
        assert r.status_code==200,r.text
        assert a.get(url).json()["dart_comparison"]["current"]["darts"]==5
        with sqlite3.connect(tmp_path/"db") as db:
            db.execute("UPDATE matches SET rule_version=999 WHERE id=?",(m["id"],))
        assert a.get(url).json()["dart_comparison"]["current"]["darts"]==0
