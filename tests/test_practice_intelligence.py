from analytics import stream_report
from activity import practice_progress,PracticeTotals
from test_analytics import game
from test_foundation import client,register,P
from test_live import headers,new,action
from test_activity import count_up_practice

def test_match_recommendations_observed_and_isolated():
    rows=[dict(game(i,[["D20"]],start=40),dart_type="bar") for i in range(1,6)]
    rows += [dict(game(i,[["MISS","D20"]],start=40),dart_type="bar") for i in range(6,11)]
    rows += [dict(game(11,[["D20"]],start=40),dart_type="metal")]
    report=stream_report(iter(rows),n=5,dart_type="bar",insights=True)
    d={r["category"]:r for r in report["practice_insights"]}
    assert d["Scoring"]["value"]==60 and d["Scoring"]["previous"]==120
    assert d["Scoring"]["sample"]==10 and d["Scoring"]["previous_sample"]==5
    assert d["Finishing"]["metric"]=="checkout_visit_pct"
    assert d["Doubles"]["value"] is None and d["Doubles"]["sample"]==0
    assert stream_report(iter([]),insights=True)["practice_insights"]==[]
    assert "practice_insights" not in stream_report(iter(rows))

def test_practice_goal_metric_coverage():
    empty=PracticeTotals().result()
    d=practice_progress(empty,empty,"target_pct")
    assert d["current"] is None and d["current_n"]==0 and d["change"] is None
    a=dict(empty,darts_per_session=20,sessions=2);b=dict(empty,darts_per_session=30,sessions=3)
    d=practice_progress(a,b,"darts_per_session")
    assert d["direction"]=="min" and d["change"]==-10 and d["current_n"]==2
    a=dict(empty,average=60,darts=30);b=dict(empty,average=50,darts=90)
    d=practice_progress(a,b,"average")
    assert d["current_n"]==30 and d["previous_n"]==90 and d["change"]==10

def test_intelligence_api_and_practice_scope(tmp_path):
    import sqlite3
    path=tmp_path/"db"
    with client(path) as c,client(path) as other:
        register(c);register(other,"othercoach");h=headers(c)
        m=new(c,h,start=40,dart_type="bar")
        assert action(c,h,m,player=0,mode="dart",darts=["D20"]).status_code==200
        url=P+"/api/stats?start=40&dart_type=bar&insights=true"
        assert c.get(url).json()["practice_insights"]
        assert other.get(url).json()["practice_insights"]==[]
        assert c.get(url.replace("dart_type=bar","dart_type=metal")).json()["practice_insights"]==[]
        with sqlite3.connect(path) as db:
            db.execute("UPDATE matches SET rule_version=999 WHERE id=?",(m["id"],))
        assert c.get(url).json()["practice_insights"]==[]
        p=count_up_practice(c,h,"practice-goal-create")
        d=c.get(P+"/api/practice-stats?drill=P02&dart_type=bar").json()
        assert d["progress"]["current"]==60 and d["progress"]["current_n"]==30
        assert d["progress"]["previous"] is None
        assert c.get(P+"/api/practice-stats?drill=P02&dart_type=metal").json()["progress"]["current"] is None
        assert other.get(P+f"/api/practice-stats?attempt={p['id']}").status_code==404
