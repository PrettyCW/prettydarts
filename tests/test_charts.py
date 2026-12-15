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
