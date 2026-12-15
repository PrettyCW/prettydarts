import sqlite3
from test_foundation import client,register,login,P
from test_live import headers,new,action
from test_practice import act
from test_modes import create as create_game,act as game_act

def count_up_practice(c,h,key,dart_type="bar",total=60):
    r=c.post(P+"/api/practice/attempts",headers=h,json=dict(key=key,drill="P02",dart_type=dart_type))
    assert r.status_code==201,r.text
    a=r.json()
    for i in range(10):
        r=act(c,h,a,key=f"count-up-throw-{i:06}",mode="total",total=total)
        assert r.status_code==200,r.text
        a=r.json()
    assert a["status"]=="completed"
    return a

def test_unified_count_up_history_and_compatible_stats(tmp_path):
    path=tmp_path/"db"
    with client(path) as c:
        register(c);h=headers(c)
        p=count_up_practice(c,h,"count-up-bar-create")
        metal=count_up_practice(c,h,"count-up-metal-create","metal",90)
        m=create_game(c,h,game="count_up",rounds=1,dart_type="bar")
        r=game_act(c,h,m,player=0,mode="total",total=60)
        assert r.status_code==200,r.text
        x=new(c,h,start=40,dart_type="bar")
        assert action(c,h,x,player=0,mode="dart",darts=["D20"]).status_code==200
        d=c.get(P+"/api/activity").json()
        assert d["total"]==4
        assert d["completed_matches"]=={"count_up":1,"x01":1}
        assert d["completed_practice"]=={"P02":2}
        assert {(x["kind"],x["id"]) for x in d["items"]}=={("practice",p["id"]),("practice",metal["id"]),("match",m["id"]),("match",x["id"])}
        d=c.get(P+"/api/activity?category=count_up&dart_type=bar").json()
        assert d["total"]==2
        assert {x["kind"] for x in d["items"]}=={"practice","match"}
        assert next(x for x in d["items"] if x["kind"]=="practice")["record_value"]==600
        assert c.get(P+"/api/activity?category=practice&limit=1&page=2").json()["total"]==2
        r=c.get(P+"/api/practice-stats?drill=P02&dart_type=bar").json()
        assert r["current"]["sessions"]==1 and r["current"]["darts"]==30 and r["current"]["average"]==60 and r["current"]["best"]==600
        r=c.get(P+"/api/practice-stats?drill=P02").json()
        assert r["lifetime"]["sessions"]==2 and r["lifetime"]["average"]==75 and r["lifetime"]["best"]==900
        assert c.get(P+"/api/game-stats?game=count_up&rounds=1").json()["current"]["matches"]==1
        assert c.get(P+"/api/activity?category=practice&status=active").json()["total"]==0
        assert c.get(P+"/api/activity?drill=bad").status_code==422
    with client(path) as c:
        register(c,"another")
        assert c.get(P+"/api/activity").json()["total"]==0
        assert c.get(P+f"/api/practice-stats?drill=P02&attempt={p['id']}").status_code==404
        assert c.get(P+"/api/practice-stats?drill=P02").json()["lifetime"]["sessions"]==0

def test_unified_navigation_preserves_legacy_links(tmp_path):
    with client(tmp_path/"db") as c:
        register(c)
        r=c.get(P+"/history")
        assert r.status_code==303 and r.headers["location"]==P+"/stats?tab=history"
        assert c.get(P+"/games?stats=1").headers["location"]==P+"/stats?game=count_up"
        s=c.get(P+"/stats").text
        assert 'id="stats-hub"' in s and "/static/hub.js" in s
        assert 'href="/prettydarts/history"' not in s


def test_practice_progression_weighted_configs_and_undo(tmp_path):
    path=tmp_path/"db"
    with client(path) as c:
        register(c);h=headers(c)
        # Variable-length around-the-clock: 20 hits in 20 darts vs 20 in 40.
        def clock(key,ring,miss=False,dart_type="bar"):
            a=c.post(P+"/api/practice/attempts",headers=h,json=dict(key=key,drill="P18",ring=ring,dart_type=dart_type)).json()
            i=0
            for n in range(1,21):
                for seg in (["MISS",f"S{n}"] if miss else [f"S{n}"]):
                    if ring=="D":seg=f"D{n}"
                    r=act(c,h,a,key=f"clock-throw-{i:08}",segment=seg)
                    assert r.status_code==200,r.text
                    a=r.json();i+=1
            assert a["status"]=="completed"
            return a
        first=clock("clock-create-first","S")
        second=clock("clock-create-second","S",True)
        other=clock("clock-create-double","D")
        metal=clock("clock-create-metal","S",dart_type="metal")
        q=f"/api/practice-stats?drill=P18&attempt={first['id']}&dart_type=bar&n=10"
        d=c.get(P+q).json()
        assert d["lifetime"]["target_pct"]==66.67
        assert d["lifetime"]["exact_darts"]==60 and d["lifetime"]["target_throws"]==60
        assert d["lifetime"]["best"]==20 and d["lifetime"]["best_session"]["id"]==first["id"]
        assert d["trend"][-1]["rolling"]==30 and d["metric"]=="darts_per_session"
        assert len(d["configurations"])==2
        assert c.get(P+f"/api/practice-stats?attempt={other['id']}&dart_type=bar").json()["lifetime"]["sessions"]==1
        assert c.get(P+f"/api/practice-stats?attempt={metal['id']}&dart_type=metal").json()["lifetime"]["sessions"]==1
        r=c.post(P+f"/api/practice/attempts/{second['id']}/undo",headers=h,json=dict(key="clock-undo-00000001",revision=second["revision"]))
        assert r.status_code==200,r.text
        assert c.get(P+q).json()["lifetime"]["sessions"]==1

def test_practice_progression_aggregate_coverage_and_bounds(tmp_path):
    path=tmp_path/"db"
    with client(path) as c:
        register(c);h=headers(c)
        p=count_up_practice(c,h,"progress-count-up-create")
        d=c.get(P+"/api/practice-stats?drill=P02&career=true").json()
        assert d["lifetime"]["exact_darts"]==0 and d["lifetime"]["darts"]==30
        assert d["lifetime"]["target_pct"] is None and d["lifetime"]["success_pct"] is None
        assert d["trend"][0]["individual"]==60 and d["trend"][0]["exact_darts"]==0
        # Duplicate a completed fixture to check the history bounds without 600 gameplay calls.
        with sqlite3.connect(path) as db:
            for i in range(60):
                db.execute("""INSERT INTO practice_attempts(owner_id,drill,version,config_json,seed,state_json,status,revision,created_at,updated_at,completed_at,create_key,create_hash,dart_type)
                SELECT owner_id,drill,version,config_json,seed,state_json,status,revision,created_at,updated_at,completed_at+?, ?,create_hash,dart_type FROM practice_attempts WHERE id=?""",(i+1,f"bound-{i}",p["id"]))
            db.execute("UPDATE practice_attempts SET version=2 WHERE create_key='bound-59'")
        d=c.get(P+f"/api/practice-stats?attempt={p['id']}&n=10&career=true").json()
        assert d["lifetime"]["sessions"]==60 and len(d["recent"])==50 and len(d["trend"])==50
        assert d["current"]["sessions"]==10 and d["previous"]["sessions"]==10
        assert len(d["configurations"])==2
        assert d["trend"][-1]["sessions"]==10
