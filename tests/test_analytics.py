import json
from datetime import date,datetime
from zoneinfo import ZoneInfo
from test_foundation import client,register,P
from test_live import headers,new,action
from test_history import post
from analytics import average,prefix,report,tally,bounds
from x01 import Rules,MatchRules,start_match,play_total,play_darts
from dataclasses import asdict

def game(mid, visits, start=501, players=1, source="live"):
    state=start_match(MatchRules(Rules(start),players=players))
    rows=[]
    for v in visits:
        t=play_darts(state,0,v) if isinstance(v,list) else play_total(state,0,**v)
        rows.append(asdict(t.visit));state=t.state
    assert state.winner==0
    return dict(id=mid,played_at=mid,source=source,summary=None,names=["Pretty"],rules=asdict(state.rules.x01),state=asdict(state),
                legs=[dict(index=0,starter=0,winner=0,visits=rows,set_number=0)])

def finish(total=40):
    return dict(total=total,checkout=True,dart_count=1,finishing_segment="D20")

def test_weighted_and_windows():
    a=game(1,[dict(total=120)]*3+[dict(total=101),finish()])
    b=game(2,[dict(total=60)]*7+[dict(total=41),finish()])
    d=report([a,b],period="lifetime")
    assert d["current"]["average"]==round(3*1002/(13+25),2)
    assert d["current"]["prefix"]["9"]["average"]==90
    assert d["current"]["highest_checkout"]==40

def test_prefix_unknown_boundary_and_bust():
    from x01 import LegState,score_total,score_darts
    r=Rules(40)
    a=asdict(score_total(r,LegState(40,True),bust=True,dart_count=1))
    b=asdict(score_total(r,LegState(40,True),20))
    assert prefix([a,b],3,{}) is None
    c=asdict(score_darts(r,LegState(40,True),["S5","S5","S5"]))
    assert prefix([a,c],3,{})==10
    assert prefix([asdict(score_total(r,LegState(40,True),bust=True)),c],3,{}) is None

def test_unknown_and_checkout_coverage():
    m=game(1,[dict(bust=True),dict(total=0,checkout_attempts=2),finish()],start=40)
    d=report([m],period="lifetime")["current"]
    assert d["average"]==30 and d["known_visits"]==2 and d["visits"]==3
    assert d["checkout_pct"]==0 and d["checkout_visit_pct"]==33.33
    assert d["exact_darts"]==0 and d["darts_per_win"] is None

def test_summary_separation_and_rolling():
    items=[game(i,[finish()],start=40) for i in range(1,13)]
    items.append(dict(id=13,played_at=13,summary=dict(points=501,darts=30,result="win"),source="manual_summary"))
    d=report(items,n=5)
    assert d["current"]["matches"]==5 and d["previous"]["matches"]==5
    assert d["lifetime"]["matches"]==12 and d["summary_only"]["matches"]==1
    assert d["summary_only"]["average"]==50.1 and d["current"]["average"]==120
    assert len(d["trend"])==5 and d["average_change"]==0
    l=report(items,unit="leg",n=5)
    assert l["current"]["legs"]==5 and l["current"]["match_win_pct"] is None

def test_timezone_custom_dst():
    tz=ZoneInfo("America/Chicago")
    lo,hi,prev=bounds("custom",tz,date(2026,3,8),date(2026,3,8))
    assert hi-lo==23*3600 and lo-prev==24*3600

def test_api_empty_and_owner_rules(tmp_path):
    with client(tmp_path/"db") as a,client(tmp_path/"db") as b:
        register(a);register(b,"second");h=headers(a)
        assert a.get(P+"/api/stats").json()["current"]["average"] is None
        m=new(a,h,start=40)
        assert action(a,h,m,player=0,mode="dart",darts=["D20"],checkout_attempts=1).status_code==200
        assert a.get(P+"/api/stats").json()["current"]["matches"]==0
        r=a.get(P+"/api/stats?start=40").json()
        assert r["current"]["average"]==120 and r["current"]["checkout_pct"]==100
        assert r["current"]["segments"][0]["segment"]=="D20"
        assert b.get(P+"/api/stats?start=40").json()["current"]["matches"]==0
        assert a.get(P+"/api/stats?n=7").status_code==422
        assert a.get(P+"/stats").status_code==200
        assert a.get(P+"/static/stats.js").status_code==200

def test_correction_recomputed(tmp_path):
    with client(tmp_path/"db") as a:
        register(a);h=headers(a)
        d=post(a,h,"detailed",start=40,visits=[{"player":0,"mode":"total","total":40,"checkout":True,"dart_count":1,"finishing_segment":"D20"}]).json()
        assert a.get(P+"/api/stats?start=40").json()["current"]["average"]==120
        r=a.post(P+f"/api/history/{d['id']}/correct",headers=h,json={"key":"correction-key-00001","revision":d["revision"],"reason":"Missed first dart","visit_id":d["visits"][0]["id"],"visit":{"player":0,"mode":"dart","darts":["MISS","D20"]}})
        assert r.status_code==200,r.text
        r=a.get(P+"/api/stats?start=40").json()["current"]
        assert r["average"]==60 and r["exact_darts"]==2
