import json
import sqlite3
from fractions import Fraction
from datetime import datetime,timezone
import pytest
from modes import ModeTotals,stream_game_stats
from community import RankingPage,rank
from test_foundation import client,register,P
from test_live import headers
from test_community import uid,privacy
from prod_backup import backup_attempt,retry_delay,next_day_delay,prune_verified,snapshot
from test_prod_backup import Store

def test_mode_stream_weighted_windows():
    def rows():
        for i in range(1000):
            score=30 if i<995 else 60
            s=dict(rules=dict(game="count_up",players=1,rounds=1),winners=[0],
                   players=[dict(darts=3,visits=1,exact_darts=0,score=score)])
            yield {"state_json":json.dumps(s)}
        yield {"state_json":json.dumps(dict(rules=dict(game="count_up",rounds=2)))}
    d=stream_game_stats(rows(),"count_up",1,"any",5)
    assert d["lifetime"]["matches"]==1000 and d["lifetime"]["average"]==30.15
    assert d["current"]["average"]==60 and d["previous"]["average"]==30
    assert d["lifetime"]["best_score"]==60
    assert ModeTotals().result()["points"]==0

@pytest.mark.parametrize("reverse",[True,False])
def test_exact_sql_rank_pages(reverse):
    with sqlite3.connect(":memory:") as c:
        c.row_factory=sqlite3.Row
        values=[dict(id=i,_value=Fraction(i%5,3)) for i in range(1,74)]
        expected=rank([dict(r) for r in values],reverse)
        page=RankingPage(c)
        for r in values:page.add(dict(r))
        for n in (1,2,3,4):
            got,total=page.result(n,reverse)
            assert total==73 and got==expected[(n-1)*25:n*25]

def test_discovery_casefold_page_and_index(tmp_path):
    path=tmp_path/"db"
    with client(path) as a:
        register(a);h=headers(a);privacy(a,h)
        with sqlite3.connect(path) as c:
            for i in range(60):
                c.execute("INSERT INTO accounts(username,display_name,password_hash,created_at,public_profile) VALUES(?,?,?,?,1)",(f"p{i}","Straße","unused",0))
            c.execute("INSERT INTO blocks VALUES(?,?,0)",(uid(a),2))
            plan=c.execute("EXPLAIN QUERY PLAN SELECT state_json FROM matches WHERE owner_id=1 AND game_mode='count_up' AND status='completed' AND rule_version=1 ORDER BY coalesce(played_at,created_at),id").fetchall()
            assert any("mode_career_order" in str(r) for r in plan)
        d=a.get(P+"/api/community/players?q=STRASSE&page=2").json()
        assert d["total"]==59 and len(d["items"])==25 and all(r["id"]!=2 for r in d["items"])
        assert len(a.get(P+"/api/community/players?q=STRASSE&page=3").json()["items"])==9

def test_backup_retry_health_and_verified_retention(tmp_path,monkeypatch):
    path=tmp_path/"db";marker=tmp_path/"status.json"
    class Broken(Store):
        def get_object(self,**kw):
            raise OSError("test failure")
    monkeypatch.setenv("PRETTYDARTS_BACKUP_STATUS",str(marker))
    with client(path) as a:
        ok,last=backup_attempt(Broken(),"backup",path,marker,123)
        assert not ok and last==123 and a.get("/health").json()["backup"]["status"]=="degraded"
        store=Store();ok,last=backup_attempt(store,"backup",path,marker,last)
        assert ok and last>123 and a.get("/health").json()["backup"]["status"]=="verified"
        first=next(k for k in store.objects if k.endswith(".sqlite3"))
        store.objects["prettydarts/daily/legacy.sqlite3"]=b"legacy"
        store.objects["prettydarts/daily/unverified.sqlite3"]=b"bad"
        second=snapshot(store,"backup",path,"2026-12-15")
        prune_verified(store,"backup",second,keep=1)
        assert first not in store.objects and second in store.objects
        assert "prettydarts/daily/legacy.sqlite3" in store.objects and "prettydarts/daily/unverified.sqlite3" in store.objects
    assert [retry_delay(i) for i in (1,2,3,10)]==[300,600,1200,3600]
    assert next_day_delay(datetime(2026,12,15,23,59,tzinfo=timezone.utc))==60


def test_startup_backup_readiness_is_distinct_from_liveness(tmp_path,monkeypatch):
    marker=tmp_path/"status.json";ready=tmp_path/"ready"
    monkeypatch.setenv("PRETTYDARTS_BACKUP_STATUS",str(marker))
    monkeypatch.setenv("PRETTYDARTS_STARTUP_READY",str(ready))
    from prod_backup import status_write
    status_write(marker,"starting",None)
    with client(tmp_path/"db") as a:
        assert a.get("/health/live").status_code==200
        assert a.get("/health").status_code==503
        assert a.get(P+"/health").status_code==503
        assert a.get(P+"/register").status_code==503
        status_write(marker,"degraded",123)
        assert a.get("/health").status_code==503
        status_write(marker,"verified",124)
        ready.touch()
        assert a.get("/health").status_code==200
        assert a.get(P+"/register").status_code==200
        status_write(marker,"degraded",124)
        assert a.get("/health").status_code==200
        assert a.get("/health").json()["backup"]["status"]=="degraded"
