import sqlite3
import pytest
import competitions as co
from seasons import digest
from test_foundation import client,register,login,P
from test_live import headers
from test_community import uid,privacy
from test_linked import detail,change
from test_seasons import db,setup_match

C=P+"/api/community/competitions"
def contract():return {k:"fixture only" for k in co.REQUIRED}
def consent(c,h,cid,action):return c.post(C+"/"+cid+"/consent",headers=h,json={"action":action})

def test_invite_consent_privacy_and_policy_gate(tmp_path):
    path=tmp_path/"db"
    with client(path) as a,client(path) as b,client(path) as third:
        register(a);register(b,"leaguepeer");register(third,"outsider")
        h,hb=headers(a),headers(b);privacy(a,h);privacy(b,hb)
        aa,bb=uid(a),uid(b)
        mid=setup_match(a,b,h,hb,"competition-linked-match")
        with db(path) as c:
            co.define(c,"draft","Draft league","league","pending",contract())
            co.invite(c,"draft",aa);co.invite(c,"draft",bb);co.invite(c,"draft",aa)
            co.fixture(c,"draft","f1","Fixture 1",aa,bb)
            with pytest.raises(ValueError,match="consent"):co.bind_match(c,"draft","f1",mid)
        assert a.get(C).json()["total"]==1
        assert third.get(C).json()["total"]==0
        assert third.get(C+"/draft").status_code==404
        assert consent(a,{},"draft","accept").status_code==403
        assert consent(a,h,"draft","accept").status_code==200
        assert consent(b,hb,"draft","accept").status_code==200
        assert consent(b,hb,"draft","accept").status_code==200
        assert consent(b,hb,"draft","decline").status_code==409
        with db(path) as c:
            co.bind_match(c,"draft","f1",mid);co.bind_match(c,"draft","f1",mid)
            with pytest.raises(ValueError,match="not approved"):co.replay(c,"draft")
        d=a.get(C+"/draft").json()
        assert d["status"]=="policy_pending" and d["standing"] is None and d["fixtures"][0]["confirmed"]
        assert a.get(C+"/draft/standings").json()["items"]==[]
        assert consent(a,h,"draft","show").status_code==409
        assert change(b,hb,detail(b,mid),"dispute").status_code==200
        assert not a.get(C+"/draft").json()["fixtures"][0]["confirmed"]

def test_replay_settlement_and_prerequisite_invalidation(tmp_path,monkeypatch):
    path=tmp_path/"db";conf=contract()
    # Synthetic test policy only; no shipped scoring or placement rules.
    def settle(d,fixtures,members,facts):
        ids={r["fixture_id"] for r in facts}
        selected=[r for r in facts if r["fixture_id"]=="f1" or "f1" in ids]
        return [r["fixture_id"] for r in selected],{members[0]:(len(selected),1),members[1]:(0,2)}
    monkeypatch.setitem(co.APPROVED_POLICIES,"test",co.Policy(digest(conf),lambda d,r:True,settle))
    with client(path) as a,client(path) as b:
        register(a);register(b,"bracketpeer");h,hb=headers(a),headers(b);privacy(a,h);privacy(b,hb)
        aa,bb=uid(a),uid(b)
        first=setup_match(a,b,h,hb,"competition-first-match")
        second=setup_match(a,b,h,hb,"competition-second-match")
        with db(path) as c:
            co.define(c,"test","Fixture tournament","tournament","test",conf)
            co.invite(c,"test",aa);co.invite(c,"test",bb)
        for p,hp in ((a,h),(b,hb)):assert consent(p,hp,"test","accept").status_code==200
        with db(path) as c:
            co.fixture(c,"test","f1","First",aa,bb)
            co.fixture(c,"test","f2","Second",aa,bb,predecessor_a="f1")
            co.bind_match(c,"test","f1",first)
            with pytest.raises(sqlite3.IntegrityError):co.bind_match(c,"test","f2",first)
            co.bind_match(c,"test","f2",second)
            assert co.replay(c,"test")==1 and co.replay(c,"test")==1
            assert c.execute("SELECT count(*) FROM competition_results").fetchone()[0]==2
        assert a.get(C+"/test").json()["standing"]["points"]==2
        assert a.get(C+"/test/standings").json()["items"]==[]
        assert consent(a,h,"test","show").status_code==200
        assert len(b.get(C+"/test/standings").json()["items"])==1
        assert change(b,hb,detail(b,first),"dispute").status_code==200
        assert a.get(C+"/test").json()["standing"] is None
        assert b.get(C+"/test/standings").json()["items"]==[]
        with db(path) as c:
            c.execute("BEGIN IMMEDIATE")
            assert co.replay(c,"test")==2
            assert c.execute("SELECT count(*) FROM competition_results WHERE generation=2").fetchone()[0]==0
        assert a.get(C+"/test").json()["standing"]["points"]==0
    with client(path) as a:
        login(a)
        assert a.get(C+"/test").json()["standing"]["points"]==0

def test_replay_rejects_unconfirmed_and_tampered_contract(tmp_path,monkeypatch):
    path=tmp_path/"db";conf=contract()
    with client(path):pass
    monkeypatch.setitem(co.APPROVED_POLICIES,"fixture",co.Policy(digest(conf),lambda d,r:True,lambda *args:(["fake"],{})))
    with db(path) as c:
        co.define(c,"test","Draft","league","fixture",conf)
        with pytest.raises(ValueError,match="Unconfirmed"):co.replay(c,"test")
        assert c.execute("SELECT count(*) FROM competition_runs").fetchone()[0]==0
        c.execute("UPDATE competitions SET policy_json='{}'")
        with pytest.raises(ValueError,match="not approved"):co.replay(c,"test")
