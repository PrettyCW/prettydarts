import csv
import io
import sqlite3
from test_foundation import client,register,login,P
from test_live import headers,new,action
from test_history import post
from test_practice import create,act

def test_equipment_x01_history_stats_and_export(tmp_path):
    path=tmp_path/"db"
    with client(path) as c:
        register(c);h=headers(c)
        for i,(kind,darts) in enumerate([("bar",["MISS","D20"]),("metal",["D20"]),("unspecified",["MISS","MISS","D20"])]):
            m=new(c,h,start=40,key=f"equipment-match-{i:05}",dart_type=kind)
            assert m["dart_type"]==kind
            r=action(c,h,m,player=0,mode="dart",darts=darts)
            assert r.status_code==200,r.text
            assert r.json()["dart_type"]==kind
            assert c.get(P+f"/api/matches/{m['id']}").json()["dart_type"]==kind
            export=c.get(P+f"/api/history/{m['id']}/export/csv")
            assert list(csv.DictReader(io.StringIO(export.text)))[0]["dart_type"]==kind
        for kind,avg in [("bar",60),("metal",120),("unspecified",40)]:
            d=c.get(P+"/api/stats?start=40&dart_type="+kind).json()
            assert d["current"]["matches"]==1 and d["current"]["average"]==avg
            assert c.get(P+"/api/history?dart_type="+kind).json()["total"]==1
        assert c.get(P+"/api/stats?start=40").json()["current"]["matches"]==3
        assert c.get(P+"/api/stats?dart_type=wood").status_code==422
        assert c.post(P+"/api/matches",headers=h,json={"key":"invalid-equipment-key","dart_type":"wood"}).status_code==422
        d=post(c,h,"summary",dart_type="bar",summary={"points":501,"darts":21,"result":"win"}).json()
        assert d["dart_type"]=="bar"
        assert c.get(P+"/api/stats?dart_type=bar").json()["summary_only"]["matches"]==1

def test_equipment_practice_records_and_other_modes(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        a=create(c,h,dart_type="bar",key="equipment-practice-bar")
        b=create(c,h,dart_type="metal",key="equipment-practice-metal")
        assert act(c,h,a,segment="MISS").json()["dart_type"]=="bar"
        assert act(c,h,b,segment="T20").json()["dart_type"]=="metal"
        assert c.get(P+f"/api/practice/attempts/{a['id']}/records").json()["best"]["record_value"]==0
        assert c.get(P+f"/api/practice/attempts/{b['id']}/records").json()["best"]["record_value"]==1
        assert c.get(P+"/api/practice/attempts?dart_type=metal").json()["total"]==1
        m=c.post(P+"/api/games",headers=h,json={"key":"equipment-mode-key","game":"count_up","rounds":1,"dart_type":"metal"}).json()
        assert m["dart_type"]=="metal"
        r=c.post(P+f"/api/games/{m['id']}/visits",headers=h,json={"key":"equipment-visit-key","revision":0,"player":0,"mode":"total","total":60})
        assert r.status_code==200,r.text
        assert c.get(P+"/api/game-stats?game=count_up&rounds=1&dart_type=metal").json()["current"]["average"]==60
        assert c.get(P+"/api/game-stats?game=count_up&rounds=1&dart_type=bar").json()["current"]["matches"]==0

def test_equipment_legacy_migration_and_retry(tmp_path):
    path=tmp_path/"db"
    with client(path) as c:
        register(c);h=headers(c);m=new(c,h)
        assert m["dart_type"]=="unspecified"
    # Reconstruct the previous schema without equipment columns, retaining old hash and ledger.
    downgrade_to_six(path)
    with sqlite3.connect(path) as db:
        db.execute("DROP INDEX match_equipment")
        db.execute("DROP INDEX practice_equipment")
        db.execute("ALTER TABLE matches DROP COLUMN dart_type")
        db.execute("ALTER TABLE practice_attempts DROP COLUMN dart_type")
        db.execute("PRAGMA user_version=5")
    with client(path) as c:
        login(c);h=headers(c)
        assert c.get("/health").json()["schema"]==10
        assert new(c,h)["id"]==m["id"]
        assert c.get(P+f"/api/matches/{m['id']}").json()["dart_type"]=="unspecified"
        assert c.post(P+"/api/matches",headers=h,json={"key":"create-key-00000001","dart_type":"metal"}).status_code==409

def downgrade_to_six(path):
    """Synthetic v0.2 schema on disposable fixture only."""
    with sqlite3.connect(path) as db:
        for index in ("mode_career_order","ranked_match_scope","ranked_practice_scope","linked_pair_scope","competition_member_account","competition_fixture_a","competition_fixture_b","rating_history_host","rating_history_guest","season_standing_rank","competition_standing_rank","public_account_order"):
            db.execute("DROP INDEX "+index)
        db.execute("DROP TRIGGER competition_dirty_match")
        db.execute("DROP TRIGGER competition_dirty_link")
        for table in ("competition_standings","competition_results","competition_runs","competition_fixtures","competition_members","competitions"):
            db.execute("DROP TABLE "+table)
        for table in ("season_visibility","season_standings","rating_settlements","rating_runs","season_candidates","competitive_seasons"):
            db.execute("DROP TABLE "+table)
        db.execute("DROP TRIGGER season_dirty_match")
        db.execute("DROP TRIGGER season_dirty_link")
        db.execute("DROP TABLE linked_events")
        db.execute("DROP TABLE linked_matches")
        db.execute("PRAGMA user_version=6")

def test_v02_snapshot_upgrade_preserves_equipment_session_and_ledger(tmp_path):
    from backup_db import copy_database
    from app import SESSION
    from test_practice import create,act
    path=tmp_path/"source";snapshot=tmp_path/"snapshot";upgraded=tmp_path/"upgrade"
    with client(path) as c:
        register(c);h=headers(c)
        m=new(c,h,start=40,dart_type="metal")
        assert action(c,h,m,player=0,mode="dart",darts=["D20"]).status_code==200
        p=create(c,h,dart_type="bar")
        assert act(c,h,p,segment="T20").status_code==200
        token=c.cookies.get(SESSION)
    downgrade_to_six(path)
    assert copy_database(path,snapshot)==6
    assert copy_database(snapshot,upgraded)==6
    with client(upgraded) as c:
        c.cookies.set(SESSION,token,path=P)
        assert c.get("/health").json()["schema"]==10
        assert c.get(P+f"/api/matches/{m['id']}").json()["dart_type"]=="metal"
        assert c.get(P+f"/api/practice/attempts/{p['id']}").json()["dart_type"]=="bar"
        assert c.get(P+"/api/stats?start=40&dart_type=metal").json()["current"]["average"]==120
        assert c.get(P+"/api/stats?start=40&dart_type=bar").json()["current"]["matches"]==0
    with sqlite3.connect(upgraded) as c:
        assert c.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        assert c.execute("PRAGMA foreign_key_check").fetchall()==[]
        assert c.execute("SELECT count(*) FROM linked_matches").fetchone()[0]==0
        assert c.execute("SELECT count(*) FROM competitive_seasons").fetchone()[0]==0
        assert c.execute("SELECT count(*) FROM competitions").fetchone()[0]==0
    with sqlite3.connect(snapshot) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0]==6
