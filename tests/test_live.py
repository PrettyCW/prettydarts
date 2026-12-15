import sqlite3
from test_foundation import client, register, login, csrf, P

def headers(c):
    return {"X-CSRF-Token":csrf(c,P+"/settings")}

def new(c,h,**opts):
    r=c.post(P+"/api/matches",json={"key":"create-key-00000001",**opts},headers=h)
    assert r.status_code==201,r.text
    return r.json()

def action(c,h,m,path="visits",key="action-key-00000001",**opts):
    return c.post(P+f"/api/matches/{m['id']}/{path}",json={"revision":m["revision"],"key":key,**opts},headers=h)

def test_mixed_and_resume(tmp_path):
    path=tmp_path/"db"
    with client(path) as c:
        register(c);h=headers(c);m=new(c,h)
        r=action(c,h,m,player=0,mode="dart",darts=["T20","T20","S20"])
        assert r.status_code==200,r.text
        n=r.json()
        assert n["state"]["states"][0]["remaining"]==361
        assert n["recent"][0]["darts"]==["T20","T20","S20"]
        assert n["stats"][0]["average"]==140
        r=action(c,h,n,key="action-key-00000002",player=0,mode="total",total=100)
        assert r.status_code==200,r.text
        assert r.json()["recent"][-1]["darts"] is None
        assert r.json()["stats"][0]["average"]==120
    with client(path) as c:
        login(c);m=c.get(P+f"/api/matches/{m['id']}").json()
        assert m["state"]["states"][0]["remaining"]==261
        assert m["revision"]==2
        assert len(c.get(P+"/api/matches").json())==1

def test_idempotency_and_stale(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c);m=new(c,h)
        assert new(c,h)["id"]==m["id"]
        a=action(c,h,m,player=0,mode="total",total=60)
        assert a.status_code==200,a.text
        b=action(c,h,m,player=0,mode="total",total=60)
        assert b.json()["revision"]==1 and len(b.json()["recent"])==1
        assert action(c,h,m,player=0,mode="total",total=61).status_code==409
        assert action(c,h,m,key="action-key-00000002",player=0,mode="total",total=60).status_code==409

def test_undo_checkout_leg_and_guest(tmp_path):
    path=tmp_path/"db"
    with client(path) as c:
        register(c);h=headers(c);m=new(c,h,start=40,guests=["Guest"],legs=2)
        r=action(c,h,m,player=0,mode="dart",darts=["D20"])
        assert r.status_code==200,r.text
        n=r.json()
        assert n["state"]["leg_wins"]==[1,0] and n["state"]["active"]==1
        u=action(c,h,n,"undo",key="action-key-00000002").json()
        assert u["state"]["leg_wins"]==[0,0] and u["state"]["active"]==0
        assert u["reopened"]["darts"]==["D20"] and u["recent"]==[]
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT COUNT(*) FROM visits WHERE undone_at IS NOT NULL").fetchone()[0]==1
        assert action(c,h,u,key="action-key-00000003",player=1,mode="dart",darts=["D20"]).status_code==422

def test_finish_and_immutable(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c);m=new(c,h,start=40)
        assert action(c,h,m,player=0,mode="total",total=40).status_code==422
        r=action(c,h,m,player=0,mode="total",total=40,checkout=True,dart_count=1,finishing_segment="D20")
        assert r.status_code==200,r.text
        n=r.json()
        assert n["status"]=="completed" and n["state"]["winner"]==0 and n["stats"][0]["average"]==120
        assert action(c,h,n,"undo",key="action-key-00000003").status_code==409

def test_unknown_bust_and_abandon(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c);m=new(c,h,start=40)
        n=action(c,h,m,player=0,mode="total",bust=True).json()
        assert n["stats"][0]["unknown_visits"]==1 and n["stats"][0]["average"] is None
        assert n["recent"][0]["dart_count"] is None
        a=action(c,h,n,"abandon",key="action-key-00000002").json()
        assert a["status"]=="abandoned" and len(a["recent"])==1

def test_ownership_csrf_and_validation(tmp_path):
    path=tmp_path/"db"
    with client(path) as a,client(path) as b:
        register(a);register(b,"second");h=headers(a);m=new(a,h)
        assert action(a,{},m,player=0,mode="total",total=60).status_code==403
        assert b.get(P+f"/api/matches/{m['id']}").status_code==404
        assert action(b,headers(b),m,player=0,mode="total",total=60).status_code==404
        assert action(a,h,m,player=0,mode="total",total=179).status_code==422
        assert action(a,h,m,player=0,mode="total",total=60,darts=["T20"]).status_code==422
        assert action(a,h,m,player=0,mode="dart",darts=["T20","MISS","MISS"],total=60).status_code==422
        assert a.get(P+f"/api/matches/{m['id']}").json()["revision"]==0

def test_play_shell_and_theme(tmp_path):
    with client(tmp_path/"db") as c:
        register(c)
        page=c.get(P+"/play")
        assert page.status_code==200 and P+"/static/play.js" in page.text
        assert "data-csrf=" in page.text and "logo-mark" in page.text
        css=c.get(P+"/static/site.css").text
        assert "--pink:#f3b4c6" in css and "--bg:#0d0b10" in css
        assert c.get(P+"/static/play.js").status_code==200

def test_migration_preserves_existing_accounts(tmp_path):
    from app import SCHEMA
    path=tmp_path/"db"
    with sqlite3.connect(path) as db:
        for sql in SCHEMA: db.execute(sql)
        db.execute("PRAGMA user_version=1")
        db.execute("INSERT INTO accounts(username,password_hash,display_name,created_at) VALUES('legacy','hash','Legacy',0)")
        db.execute("INSERT INTO matches(owner_id,game_mode,created_at) VALUES(1,'501',0)")
    with client(path) as c:
        assert c.get("/health").json()["schema"]==10
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT username FROM accounts").fetchone()[0]=="legacy"
        assert db.execute("SELECT status FROM matches").fetchone()[0]=="legacy"
