from fractions import Fraction
import sqlite3
import pytest
from community import division,rank,sample
from test_foundation import client,register,P
from test_live import headers,new,action
from test_history import post
from test_practice import create as practice_create,act as practice_act

C=P+"/api/community"
def uid(c):return c.get(P+"/api/me").json()["id"]
def privacy(c,h,public=True,ranked=True):
    return c.post(C+"/privacy",headers=h,json={"public_profile":public,"leaderboard_opt_in":ranked})
def social(c,h,target,action):
    return c.post(C+"/friends",headers=h,json={"target":target,"action":action})
def nine_legs(c,h,n=50,**kwargs):
    visits=[]
    for _ in range(n):
        visits.extend([{"player":0,"mode":"dart","darts":["T20"]*3},
                       {"player":0,"mode":"dart","darts":["T20"]*3},
                       {"player":0,"mode":"dart","darts":["T20","T19","D12"],"checkout_attempts":1}])
    r=post(c,h,"detailed",legs=n,visits=visits,**kwargs)
    assert r.status_code==201,r.text
    return r.json()

@pytest.mark.parametrize("score,expected",[(29,"Bronze"),(30,"Silver"),(40,"Gold"),(50,"Platinum"),(60,"Diamond"),(70,"Master"),(80,"Grandmaster"),(90,"Elite"),(100,"Legend"),(180,"Legend")])
def test_divisions(score,expected):
    assert division(Fraction(score),50)==expected
    assert division(Fraction(score),49)=="Provisional"

def test_rank_ties():
    rows=rank([{"id":2,"_value":Fraction(1,3)},{"id":1,"_value":Fraction(2,6)},{"id":3,"_value":Fraction(1,4)}],True)
    assert [(r["id"],r["rank"]) for r in rows]==[(1,1),(2,1),(3,3)]
    assert "_value" not in rows[0]

def test_privacy_friend_consent_block_and_reports(tmp_path):
    path=tmp_path/"db"
    with client(path) as a,client(path) as b:
        register(a);register(b,"second");h=headers(a);hb=headers(b);aa=uid(a);bb=uid(b)
        assert a.get(C+"/players").json()["total"]==0
        assert a.get(C+f"/players/{bb}").status_code==404
        assert a.get(C+"/privacy").json()=={"public_profile":False,"leaderboard_opt_in":False}
        assert privacy(a,h,False,True).status_code==422
        assert privacy(a,{},True,True).status_code==403
        assert privacy(b,hb).status_code==200
        assert social(a,h,bb,"request").status_code==409
        assert privacy(a,h,True,False).status_code==200
        assert social(a,h,bb,"request").status_code==200
        assert social(a,h,bb,"accept").status_code==409
        assert b.get(C+"/friends").json()["friends"][0]["incoming"] is True
        assert social(b,hb,aa,"accept").status_code==200
        assert a.get(C+"/friends").json()["friends"][0]["status"]=="accepted"
        assert a.post(C+"/report",headers=h,json={"target":bb,"category":"score","reason":"Review questionable scores"}).status_code==201
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT status FROM reports").fetchone()[0]=="open"
        assert privacy(b,hb,False,False).status_code==200
        assert a.get(C+f"/players/{bb}").status_code==404
        assert a.get(C+"/friends").json()["friends"][0]["public_profile"] is False
        assert social(a,h,bb,"block").status_code==200
        assert privacy(b,hb).status_code==200
        assert a.get(C+f"/players/{bb}").status_code==404
        assert b.get(C+f"/players/{aa}").status_code==404
        assert b.get(C+"/friends").json()["friends"]==[]
        assert social(a,h,bb,"unblock").status_code==200
        assert a.get(C+f"/players/{bb}").status_code==200
        assert a.get(P+"/more").status_code==200
        assert a.get(P+"/static/community.js").status_code==200

def test_leaderboards_source_scope_and_optout(tmp_path):
    with client(tmp_path/"db") as a,client(tmp_path/"db") as b:
        register(a);register(b,"second");h=headers(a);hb=headers(b)
        nine_legs(a,h,50);nine_legs(b,hb,49)
        assert privacy(a,h).status_code==200 and privacy(b,hb).status_code==200
        path=C+"/leaderboard?source=manual_detail&scope=solo&n=50"
        data=a.get(path).json()
        assert data["total"]==1 and data["items"][0]["id"]==uid(a)
        assert data["items"][0]["division"]=="Legend" and data["items"][0]["legs"]==50
        assert data["verification"]=="self_reported"
        assert a.get(path+"&metric=checkout").json()["total"]==0
        assert a.get(C+"/leaderboard?source=live&scope=solo").json()["total"]==0
        assert a.get(C+"/leaderboard?source=manual_detail&scope=competitive").json()["total"]==0
        p=b.get(C+f"/players/{uid(a)}?source=manual_detail&scope=solo").json()
        assert p["stats"]["average"]==167 and "visits" not in p and "names" not in p
        assert privacy(a,h,True,False).status_code==200
        assert b.get(path).json()["total"]==0

def test_achievements_revoke_after_correction(tmp_path):
    with client(tmp_path/"db") as a:
        register(a);h=headers(a)
        visits=[]
        for i,darts in enumerate([["T20"]*3,["T20"]*3,["T20","T19","D12"]]):
            visits.append({"player":0,"mode":"total","total":180 if i==0 else 0})
            visits.append({"player":1,"mode":"dart","darts":darts})
        r=post(a,h,"detailed",guests=["Guest"],visits=visits)
        assert r.status_code==201,r.text
        d=r.json()
        def achieved():return {x["id"]:x["unlocked"] for x in a.get(C+"/achievements").json()}
        assert achieved()["first_180"] and not achieved()["nine_dart"]
        v=d["visits"][0]
        r=a.post(P+f"/api/history/{d['id']}/correct",headers=h,json={"key":"correction-key-00001","revision":d["revision"],"reason":"Wrong visit score","visit_id":v["id"],"visit":{"player":0,"mode":"total","total":60}})
        assert r.status_code==200,r.text
        assert not achieved()["first_180"]
        assert not achieved()["avg_50"]

def test_practice_config_and_privacy(tmp_path):
    with client(tmp_path/"db") as a,client(tmp_path/"db") as b:
        register(a);register(b,"second");h=headers(a);hb=headers(b)
        p=practice_create(a,h)
        r=practice_act(a,h,p,segment="T20")
        assert r.status_code==200,r.text
        assert privacy(a,h).status_code==200
        path=C+f"/practice?attempt={p['id']}"
        d=a.get(path).json()
        assert d["total"]==1 and d["items"][0]["value"]==1 and d["config"]["targets"]==["T20"]
        assert b.get(path).status_code==404
        assert a.get(C+"/practice?drill=P03").json()["total"]==0
        assert privacy(a,h,False,False).status_code==200
        assert a.get(path).json()["total"]==0


def test_profile_progression_privacy_coverage_and_rule_scope(tmp_path):
    path=tmp_path/"db"
    with client(path) as a,client(path) as b:
        register(a);register(b,"second");h=headers(a);hb=headers(b)
        # Two nine-dart legs recorded by one owner, another equipment type and a different rule.
        m=nine_legs(a,h,2)
        with sqlite3.connect(path) as db:
            db.execute("UPDATE matches SET dart_type='bar' WHERE id=?",(m["id"],))
        other=nine_legs(a,h,1,key="profile-history-metal-01")
        with sqlite3.connect(path) as db:
            db.execute("UPDATE matches SET dart_type='metal' WHERE id=?",(other["id"],))
        assert privacy(a,h,True,False).status_code==200
        q=C+f"/players/{uid(a)}?source=manual_detail&scope=solo&dart_type=bar&n=10"
        p=b.get(q).json();d=p["progression"]
        assert d["career"]["legs"]==2 and d["career"]["average"]==167
        assert d["career"]["known_darts"]==18 and d["career"]["exact_darts"]==18
        assert d["current"]["legs"]==2 and d["previous"]["legs"]==0
        assert len(d["trend"])==2 and d["trend"][-1]["rolling"]==167
        assert d["records"]["best_leg_average"]==167 and d["records"]["fewest_winning_leg_darts"]==9
        assert all(set(t)=={"index","played_at","individual","rolling"} and t["played_at"]%86400==0 for t in d["trend"])
        assert p["comparison_progression"]["career"]["legs"]==0 and p["head_to_head"] is None
        assert b.get(q.replace("dart_type=bar","dart_type=metal")).json()["progression"]["career"]["legs"]==1
        assert b.get(q.replace("scope=solo","scope=competitive")).json()["progression"]["career"]["legs"]==0
        with sqlite3.connect(path) as db:
            db.execute("UPDATE matches SET rule_version=999 WHERE id=?",(m["id"],))
        assert b.get(q).json()["progression"]["career"]["legs"]==0
        assert b.get(q.replace("n=10","n=7")).status_code==422
        assert privacy(a,h,False,False).status_code==200
        assert b.get(q).status_code==404


def test_profile_two_real_accounts_not_inferred_head_to_head(tmp_path):
    with client(tmp_path/"db") as a,client(tmp_path/"db") as b:
        register(a);register(b,"second");h=headers(a);hb=headers(b)
        nine_legs(a,h,1)
        # Same starting rules, different number of darts, independent account.
        r=post(b,hb,"detailed",visits=[
            {"player":0,"mode":"dart","darts":["T20"]*3},
            {"player":0,"mode":"dart","darts":["T20"]*3},
            {"player":0,"mode":"dart","darts":["MISS","MISS","MISS"]},
            {"player":0,"mode":"dart","darts":["T20","T19","D12"]}])
        assert r.status_code==201,r.text
        assert privacy(a,h,True,False).status_code==200
        q=C+f"/players/{uid(a)}?scope=solo&source=manual_detail&n=10"
        p=b.get(q).json()
        assert p["progression"]["career"]["average"]==167
        assert p["comparison_progression"]["career"]["average"]==125.25
        assert p["progression"]["career"]["known_darts"]==9
        assert p["comparison_progression"]["career"]["known_darts"]==12
        assert p["head_to_head"] is None
        assert a.get(C+f"/players/{uid(b)}").status_code==404
        assert social(b,hb,uid(a),"block").status_code==200
        assert b.get(q).status_code==404


def test_invite_target_minimal_authorized_identity(tmp_path):
    with client(tmp_path/"db") as a,client(tmp_path/"db") as b:
        register(a);register(b,"invitepeer");h,hb=headers(a),headers(b)
        path=C+f"/invite-target/{uid(b)}"
        assert a.get(path).status_code==409
        privacy(a,h,True,False)
        assert a.get(path).status_code==404
        privacy(b,hb,True,False)
        assert a.get(path).json()==dict(id=uid(b),username="invitepeer",display_name="invitepeer")
        assert a.get(C+f"/invite-target/{uid(a)}").status_code==409
        assert social(b,hb,uid(a),"block").status_code==200
        assert a.get(path).status_code==404
