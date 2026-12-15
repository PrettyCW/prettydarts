import sqlite3
import pytest
import seasons
from test_foundation import client,register,login,P
from test_live import headers,new,action
from test_community import uid,privacy
from test_linked import detail,change

C=P+"/api/community"
def db(path):
    c=sqlite3.connect(path);c.row_factory=sqlite3.Row;c.execute("PRAGMA foreign_keys=ON");return c
def contract():
    return {k:"synthetic fixture only" for k in seasons.REQUIRED}
def setup_match(a,b,h,hb,key):
    m=new(a,h,key=key,start=40,opponent_id=uid(b))
    assert change(b,hb,detail(b,m["id"]),"accept").status_code==200
    assert action(a,h,m,player=0,mode="dart",darts=["D20"]).status_code==200
    assert change(a,h,detail(a,m["id"]),"confirm").status_code==200
    assert change(b,hb,detail(b,m["id"]),"confirm").status_code==200
    return m["id"]

def test_draft_policy_gate_and_private_candidate_history(tmp_path):
    path=tmp_path/"db"
    with client(path) as a,client(path) as b,client(path) as outsider:
        register(a);register(b,"seasonpeer");register(outsider,"outsider")
        h,hb=headers(a),headers(b);privacy(a,h);privacy(b,hb)
        assert a.get(C+"/seasons").json()["items"]==[]
        mid=setup_match(a,b,h,hb,"season-fixture-match-1")
        with db(path) as c:
            seasons.define_season(c,"fixture","Fixture",1,2,"unapproved",contract())
            seasons.add_candidate(c,"fixture",mid)
            with pytest.raises(ValueError,match="not approved"):seasons.replay(c,"fixture")
        d=a.get(C+"/seasons/fixture").json()
        assert d["status"]=="policy_pending" and d["rating"] is None and d["candidate_count"]==1
        assert outsider.get(C+"/seasons/fixture").json()["candidate_count"]==0
        assert a.get(C+"/seasons/fixture/standings").json()["items"]==[]
        assert a.post(C+"/seasons/fixture/visibility",headers=h,json={"opt_in":True}).status_code==409
        assert a.post(C+"/seasons/fixture/visibility",json={"opt_in":False}).status_code==403
        assert change(b,hb,detail(b,mid),"dispute").status_code==200
        assert a.get(C+"/seasons/fixture").json()["candidate_count"]==0

def test_replay_generation_duplicate_and_dispute_invalidation(tmp_path,monkeypatch):
    path=tmp_path/"db";conf=contract()
    # Test-only deterministic transition, never registered in application code.
    policy=seasons.Policy(seasons.digest(conf),lambda s,r:True,lambda s,r:r["id"],
                          lambda s,u:0,lambda s,r,a,b,w:(a+1,b-1) if w==0 else (a-1,b+1))
    monkeypatch.setitem(seasons.APPROVED_POLICIES,"test-only",policy)
    with client(path) as a,client(path) as b,client(path) as outsider:
        register(a);register(b,"ratingpeer");register(outsider,"outsider")
        h,hb=headers(a),headers(b);privacy(a,h);privacy(b,hb)
        first=setup_match(a,b,h,hb,"rating-fixture-match-1")
        second=setup_match(a,b,h,hb,"rating-fixture-match-2")
        with db(path) as c:
            seasons.define_season(c,"test","Fixture",1,2,"test-only",conf)
            for mid in (second,first,first):seasons.add_candidate(c,"test",mid)
            assert seasons.replay(c,"test")==1
            assert seasons.replay(c,"test")==1
            assert c.execute("SELECT count(*) FROM rating_settlements").fetchone()[0]==2
        d=a.get(C+"/seasons/test").json()
        assert d["rating"]["rating"]==2 and [r["after"] for r in d["history"]]==[2,1]
        assert b.get(C+"/seasons/test").json()["rating"]["rating"]==-2
        assert outsider.get(C+"/seasons/test").json()["rating"] is None
        assert a.get(C+"/seasons/test/standings").json()["items"]==[]
        assert a.post(C+"/seasons/test/visibility",headers=h,json={"opt_in":True}).status_code==200
        assert len(b.get(C+"/seasons/test/standings").json()["items"])==1
        assert change(b,hb,detail(b,first),"dispute").status_code==200
        assert a.get(C+"/seasons/test").json()["rating"] is None
        assert b.get(C+"/seasons/test/standings").json()["items"]==[]
        with db(path) as c:
            c.execute("BEGIN IMMEDIATE")
            assert seasons.replay(c,"test")==2
            assert seasons.replay(c,"test")==2
            assert c.execute("SELECT count(*) FROM rating_settlements").fetchone()[0]==3
        assert a.get(C+"/seasons/test").json()["rating"]["rating"]==1
    with client(path) as a:
        login(a)
        assert a.get(C+"/seasons/test").json()["rating"]["rating"]==1

def test_policy_contract_digest_and_rollback(tmp_path,monkeypatch):
    path=tmp_path/"db";conf=contract()
    with client(path):pass
    with db(path) as c:
        with pytest.raises(ValueError):seasons.define_season(c,"bad","Bad",1,2,"x",{})
        seasons.define_season(c,"test","Fixture",1,2,"x",conf)
        with pytest.raises(ValueError,match="not approved"):seasons.replay(c,"test")
        assert c.execute("SELECT count(*) FROM rating_runs").fetchone()[0]==0
    policy=seasons.Policy("wrong digest",lambda s,r:True,lambda s,r:0,lambda s,u:0,lambda *args:(0,0))
    monkeypatch.setitem(seasons.APPROVED_POLICIES,"x",policy)
    with db(path) as c:
        c.execute("BEGIN IMMEDIATE")
        with pytest.raises(ValueError,match="not approved"):seasons.replay(c,"test")
        assert c.execute("SELECT count(*) FROM rating_runs").fetchone()[0]==0
