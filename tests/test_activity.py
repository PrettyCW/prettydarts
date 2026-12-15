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
