"""Release regressions: real simultaneous API mutations and WAL-safe restore."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
import json
import sqlite3
import time
import pytest
from fastapi.testclient import TestClient
from app import create_app, SESSION
from test_foundation import client,register,P,login
from test_live import headers,new,action
from backup_db import copy_database
from live import encode
from dataclasses import asdict
from x01 import Rules,MatchRules,start_match,play_darts

def test_concurrent_duplicate_and_conflicting_revisions(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c);m=new(c,h)
        barrier=Barrier(8)
        def submit(i):
            barrier.wait(timeout=10)
            return action(c,h,m,player=0,mode="total",total=60 if i<4 else 100,key="identical-key-00001" if i<4 else f"conflict-key-{i:06}")
        with ThreadPoolExecutor(8) as pool:rs=list(pool.map(submit,range(8)))
        assert all(r.status_code in (200,409) for r in rs)
        assert any(r.status_code==200 for r in rs)
        final=c.get(P+f"/api/matches/{m['id']}").json()
        assert final["revision"]==1 and len(final["recent"])==1
        assert final["state"]["states"][0]["remaining"] in (441,401)
        assert len({r.json()["recent"][0]["id"] for r in rs if r.status_code==200})==1
        print("QA same-match 8 parallel requests: exactly one committed visit",flush=True)

def test_16_parallel_authenticated_players(tmp_path):
    path=tmp_path/"db"
    with client(path) as c:
        users=[]
        for i in range(16):
            with client(path) as u:
                assert register(u,f"player{i:02}").status_code==303
                users.append((u.cookies.get(SESSION),headers(u)))
        barrier=Barrier(len(users))
        def run(i):
            token,h=users[i]
            u=TestClient(c.app,base_url="https://testserver",follow_redirects=False,cookies={SESSION:token})
            try:
                barrier.wait(timeout=20)
                m=new(u,h,start=40)
                result=action(u,h,m,player=0,mode="dart",darts=["D20"])
                assert result.status_code==200,result.text
                assert result.json()["status"]=="completed"
                return m["id"],u.get(P+"/api/stats?start=40").json()["current"]["average"]
            finally:u.close()
        start=time.perf_counter()
        with ThreadPoolExecutor(16) as pool:results=list(pool.map(run,range(16)))
        assert len({m for m,_ in results})==16
        assert all(a==120 for _,a in results)
        print(f"QA 16 authenticated players: create/score/stats, {time.perf_counter()-start:.2f}s elapsed",flush=True)

def test_wal_backup_restore_with_match_practice_and_session(tmp_path):
    path=tmp_path/"db";saved=tmp_path/"backup.sqlite3";restored=tmp_path/"restored.sqlite3"
    with client(path) as c:
        assert register(c).status_code==303;h=headers(c)
        m=new(c,h,start=40)
        assert action(c,h,m,player=0,mode="dart",darts=["D20"]).status_code==200
        from test_practice import create,act
        p=create(c,h);assert act(c,h,p,segment="T20").status_code==200
        token=c.cookies.get(SESSION)
        # Hold a connection open, retaining committed WAL content.
        with sqlite3.connect(path) as db:
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.execute("UPDATE accounts SET display_name='Backup proof'")
            db.commit()
            assert copy_database(path,saved)==10
            assert copy_database(saved,restored)==10
            with pytest.raises(ValueError):copy_database(path,saved)
            db.execute("UPDATE accounts SET display_name='Changed after backup'")
    with client(restored) as c:
        c.cookies.set(SESSION,token,path=P)
        assert c.get(P+"/api/me").json()["display_name"]=="Backup proof"
        assert c.get(P+f"/api/matches/{m['id']}").json()["status"]=="completed"
        assert c.get(P+f"/api/practice/attempts/{p['id']}").json()["metrics"]["hits"]==1
        assert c.get(P+"/api/stats?start=40").json()["current"]["average"]==120
        assert c.get(P+f"/api/history/{m['id']}/export/json").json()["match"]["visits"][0]["result"]["visit"]["darts"]==["D20"]
    print("QA WAL backup and restore: account, session, match, practice, stats and export verified",flush=True)

def test_1000_match_history_and_weighted_statistics(tmp_path):
    path=tmp_path/"db"
    rules=MatchRules(Rules(501))
    s=start_match(rules);events=[]
    for darts in [["T20"]*3,["T20"]*3,["T20","T19","D12"]]:
        turn=play_darts(s,0,darts)
        result=asdict(turn);result.pop("state")
        events.append((encode(asdict(s)),encode(dict(mode="dart",darts=darts)),encode(result)))
        s=turn.state
    with client(path) as c:
        register(c)
        owner=c.get(P+"/api/me").json()["id"]
        with sqlite3.connect(path) as db:
            for i in range(1000):
                m=db.execute("""INSERT INTO matches(owner_id,game_mode,created_at,updated_at,played_at,status,state_json,names_json,revision)
                    VALUES(?,'501',?,?,?,'completed',?,'["Pretty"]',3)""",(owner,i,i,i,encode(asdict(s)))).lastrowid
                db.executemany("""INSERT INTO visits(match_id,revision,player,leg,set_number,before_json,input_json,result_json,created_at)
                    VALUES(?,?,0,0,0,?,?,?,?)""",[(m,j,*v,i) for j,v in enumerate(events,1)])
        start=time.perf_counter()
        r=c.get(P+"/api/stats?period=lifetime")
        elapsed=time.perf_counter()-start
        assert r.status_code==200,r.text
        d=r.json()
        assert d["current"]["matches"]==1000 and d["current"]["known_darts"]==9000
        assert d["current"]["average"]==167 and d["current"]["thresholds"]["180"]["count"]==2000
        assert c.get(P+"/api/history?page=40").json()["total"]==1000
        assert c.get(P+"/api/stats?n=50").json()["current"]["matches"]==50
        print(f"QA 1000 matches / 3000 visits / 9000 darts: lifetime stats {elapsed:.3f}s",flush=True)

def test_release_security_headers_and_cross_site(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        m=new(c,h)
        r=c.get(P+"/more")
        assert r.headers["Cache-Control"]=="no-store"
        assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
        assert r.headers["X-Content-Type-Options"]=="nosniff"
        assert action(c,{**h,"sec-fetch-site":"cross-site"},m,player=0,mode="total",total=60).status_code==403
        assert c.get(P+f"/api/matches/{m['id']}").json()["revision"]==0
