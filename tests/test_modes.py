import csv
import io
import pytest
from modes import Create, rules_for, initial, apply, aggregate
from x01 import RuleError
from test_foundation import client, register, login, P
from test_live import headers, new

def state(game, players=2, **opts):
    return initial(rules_for(Create(key="create-key-00000001",game=game,**opts),players))

def play(s,darts):
    return apply(s,s["active"],"dart",darts)[0]

@pytest.mark.parametrize("g",["cricket","cutthroat"])
def test_marks_and_surplus(g):
    s=state(g,3)
    s=play(s,["D20","T20","S19"])
    assert s["players"][0]["marks"][5]==3
    assert s["players"][0]["marks"][4]==1
    assert [p["score"] for p in s["players"]]==([40,0,0] if g=="cricket" else [0,40,40])
    assert s["players"][0]["marks_effective"]==6
    s=play(s,["T20","MISS","MISS"])
    s=play(s,["T20","MISS","MISS"])
    before=[p["score"] for p in s["players"]]
    s=play(s,["T20","25","BULL"])
    assert [p["score"] for p in s["players"]]==before
    assert s["players"][0]["marks"][6]==3

@pytest.mark.parametrize("g",["cricket","cutthroat"])
def test_cricket_finish(g):
    s=state(g)
    for turn in [["T15","T16","T17"],["MISS"]*3,["T18","T19","T20"],["MISS"]*3]:
        s=play(s,turn)
    with pytest.raises(RuleError):play(s,["BULL","BULL","MISS"])
    s=play(s,["BULL","BULL"])
    assert s["done"] and s["winners"]==[0]
    assert s["players"][0]["darts"]==8
    assert aggregate([s])["marks_per_round"]==8.25
    assert aggregate([s])["marks_per_dart"]==2.75
    assert aggregate([s])["raw_marks_per_dart"]==2.75
    assert aggregate([s])["marks_per_dart"]*3==aggregate([s])["marks_per_round"]
    with pytest.raises(RuleError):play(s,["MISS"]*3)

def test_closed_but_behind_must_keep_playing():
    s=state("cricket")
    s=play(s,["T15","T16","T17"])
    s=play(s,["T20","T20","T20"])
    s=play(s,["T18","T19","T20"])
    s=play(s,["MISS"]*3)
    s=play(s,["BULL","25","MISS"])
    assert not s["done"] and s["players"][0]["marks"]==[3]*7
    s=play(s,["MISS"]*3)
    s=play(s,["T19","T19","T19"])
    assert s["winners"]==[0]

def test_cutthroat_only_open_players_receive():
    s=state("cutthroat",3)
    s=play(s,["T20","MISS","MISS"])
    s=play(s,["T20","MISS","MISS"])
    s=play(s,["T20","T20","MISS"])
    assert [p["score"] for p in s["players"]]==[0,0,0]
    s=play(s,["T19","MISS","MISS"])
    s=play(s,["T19","T19","MISS"])
    assert [p["score"] for p in s["players"]]==[0,0,57]

def test_countup_equal_turns_and_tie():
    s=state("count_up",2,rounds=1,starting_player=1)
    s,result=apply(s,1,"total",total=60)
    assert not s["done"] and result["visit"]["darts"] is None
    s=play(s,["S20"]*3)
    assert s["winners"]==[0,1] and s["done"]
    d=aggregate([s])
    assert d["draws"]==1 and d["wins"]==0 and d["average"]==60
    with pytest.raises(RuleError):apply(state("count_up"),0,"total",total=179)

@pytest.mark.parametrize("ring",["any","S","D","T"])
def test_clock_progress(ring):
    s=state("clock",1,ring=ring)
    prefix="D" if ring=="any" else ring
    s=play(s,["MISS",prefix+"1",prefix+"1"])
    assert s["players"][0]["progress"]==1
    for n in range(2,20,3):s=play(s,[prefix+str(x) for x in range(n,n+3)])
    assert s["players"][0]["progress"]==19
    s=play(s,[prefix+"20"])
    assert s["done"] and s["winners"]==[0]
    assert aggregate([s])["best_clock_darts"]==22

def test_invalid_game_input():
    with pytest.raises(RuleError):state("cutthroat",1)
    with pytest.raises(RuleError):state("clock",2,rounds=2)
    with pytest.raises(RuleError):apply(state("cricket"),0,"total",total=60)
    with pytest.raises(RuleError):apply(state("clock"),1,"dart",["S1"]*3)
    with pytest.raises(RuleError):play(state("clock"),["S1"])

def create(c,h,**kw):
    r=c.post(P+"/api/games",headers=h,json={"key":"game-create-key-0001","game":"count_up","rounds":1,**kw})
    assert r.status_code==201,r.text
    return r.json()

def act(c,h,m,path="visits",key="game-action-key-0001",**kw):
    return c.post(P+f"/api/games/{m['id']}/{path}",headers=h,json={"key":key,"revision":m["revision"],**kw})

def test_live_history_correction_and_stats(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c);m=create(c,h)
        assert create(c,h)["id"]==m["id"]
        r=act(c,h,m,player=0,mode="total",total=60);assert r.status_code==200,r.text
        done=r.json();assert done["status"]=="completed"
        assert act(c,h,m,player=0,mode="total",total=60).json()["revision"]==1
        assert act(c,h,m,player=0,mode="total",total=61).status_code==409
        assert c.get(P+"/api/matches").json()==[]
        assert c.get(P+f"/api/matches/{m['id']}").status_code==404
        assert c.get(P+"/api/stats").json()["current"]["matches"]==0
        assert c.get(P+"/api/game-stats?game=count_up&rounds=1").json()["current"]["average"]==60
        detail=c.get(P+f"/api/history/{m['id']}").json()
        assert detail["game_mode"]=="count_up" and detail["visits"][0]["result"]["visit"]["darts"] is None
        assert c.get(P+"/api/history?game=count_up").json()["total"]==1
        assert c.get(P+"/api/history?game=cricket").json()["total"]==0
        rows=list(csv.reader(io.StringIO(c.get(P+f"/api/history/{m['id']}/export/csv").text)))
        assert len(rows)==2 and len(rows[0])==len(rows[1])
        assert "mode_score_changes" in rows[0]
        r=c.post(P+f"/api/history/{m['id']}/correct",headers=h,json={"key":"game-correct-key-001","revision":1,"reason":"Actually hit two trebles and a single","visit_id":detail["visits"][0]["id"],"visit":{"player":0,"mode":"dart","darts":["T20","T20","S20"]}})
        assert r.status_code==200,r.text
        assert len(r.json()["corrections"])==1
        assert c.get(P+"/api/game-stats?game=count_up&rounds=1").json()["current"]["average"]==140
        assert c.get(P+"/games").status_code==200
        assert c.get(P+"/static/games.js").status_code==200

def test_game_undo_resume_and_owner(tmp_path):
    path=tmp_path/"db"
    with client(path) as a,client(path) as b:
        register(a);register(b,"second");h=headers(a);m=create(a,h,rounds=2,guests=["Guest"])
        assert b.get(P+f"/api/games/{m['id']}").status_code==404
        assert act(b,headers(b),m,player=0,mode="total",total=60).status_code==404
        assert act(a,{},m,player=0,mode="total",total=60).status_code==403
        n=act(a,h,m,player=0,mode="total",total=60).json()
        assert n["state"]["active"]==1
        u=act(a,h,n,"undo",key="game-action-key-0002").json()
        assert u["state"]["active"]==0 and u["state"]["players"][0]["score"]==0
        assert u["recent"]==[]
    with client(path) as c:
        login(c);h=headers(c);u=c.get(P+f"/api/games/{m['id']}").json()
        assert u["revision"]==2
        r=act(c,h,u,"abandon",key="game-action-key-0003")
        assert r.status_code==200 and r.json()["status"]=="abandoned"
        assert c.get(P+"/api/game-stats?game=count_up&rounds=2").json()["current"]["matches"]==0
