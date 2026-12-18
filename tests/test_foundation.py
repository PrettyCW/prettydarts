import re
import sqlite3
import time
from contextlib import contextmanager
from fastapi.testclient import TestClient
from app import create_app, SESSION

P = "/prettydarts"
PASSWORD = "twelve-character-password"

@contextmanager
def client(path, prefix=P, secure=True):
    with TestClient(create_app(path, prefix, secure), base_url="https://testserver", follow_redirects=False) as c:
        yield c

def csrf(c, path):
    r = c.get(path)
    assert r.status_code == 200
    return re.search(r'name="csrf" value="([^"]+)"', r.text)[1]

def register(c, name="pretty", prefix=P):
    return c.post(prefix+"/register", data={"username":name,"display_name":name,
        "password":PASSWORD,"csrf":csrf(c,prefix+"/register")})

def login(c, name="pretty", password=PASSWORD):
    return c.post(P+"/login", data={"username":name,"password":password,"csrf":csrf(c,P+"/login")})

def test_routes(tmp_path):
    with client(tmp_path/"db") as c:
        assert c.get("/health").json()["schema"] == 10
        assert c.get(P+"/health").status_code == 200
        assert c.get(P).headers["location"] == P+"/"
        assert P+"/static/site.css" in c.get(P+"/").text
        assert c.get(P+"/static/site.css").status_code == 200
        assert c.get(P+"/play").headers["location"] == P+"/login"
        assert c.get(P+"/api/me").status_code == 401

def test_register_and_persist(tmp_path):
    path = tmp_path/"db"
    with client(path) as c:
        r = register(c)
        assert r.status_code == 303
        header = next(h for h in r.headers.get_list("set-cookie") if h.startswith(SESSION+"="))
        assert all(x in header for x in ["HttpOnly","Secure","Path=/prettydarts","SameSite=lax"])
        assert c.get(P+"/api/me").json()["public_profile"] == 0
        raw = c.cookies.get(SESSION)
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT password_hash FROM accounts").fetchone()[0].startswith("$argon2id$")
            assert db.execute("SELECT token_hash FROM sessions").fetchone()[0] != raw
    with client(path) as c:
        assert login(c).status_code == 303
        assert c.get(P+"/api/me").json()["username"] == "pretty"

def test_auth_and_csrf(tmp_path):
    with client(tmp_path/"db") as c:
        assert c.post(P+"/register",data={"username":"pretty","display_name":"Pretty","password":PASSWORD,"csrf":"fake"}).status_code == 403
        assert register(c).status_code == 303
        assert c.post(P+"/logout",data={"csrf":"wrong"}).status_code == 403
        token = csrf(c,P+"/settings")
        assert c.post(P+"/logout",data={"csrf":token},headers={"sec-fetch-site":"cross-site"}).status_code == 403
        assert c.post(P+"/logout",data={"csrf":token}).status_code == 303
        assert c.get(P+"/api/me").status_code == 401
        assert login(c,password="incorrect").status_code == 401
        assert login(c).status_code == 303

def test_unique_and_ownership(tmp_path):
    path = tmp_path/"db"
    with client(path) as a, client(path) as b:
        assert register(a,"pretty").status_code == 303
        assert register(b,"PRETTY").status_code == 409
        assert register(b,"second").status_code == 303
        owner = a.get(P+"/api/me").json()["id"]
        with sqlite3.connect(path) as db:
            match_id = db.execute("INSERT INTO matches(owner_id,game_mode,created_at) VALUES(?,?,?)",(owner,"501",int(time.time()))).lastrowid
        assert a.get(P+f"/api/matches/{match_id}").status_code == 200
        assert b.get(P+f"/api/matches/{match_id}").status_code == 404

def test_settings_and_expiration(tmp_path):
    path = tmp_path/"db"
    with client(path) as c:
        assert register(c).status_code == 303
        token = csrf(c,P+"/settings")
        data = {"display_name":"<Pretty>","timezone":"America/Chicago","scoring_mode":"total","csrf":token}
        assert c.post(P+"/settings",data={**data,"timezone":"Bad/Zone"}).status_code == 422
        assert c.post(P+"/settings",data=data).status_code == 303
        assert c.get(P+"/api/me").json()["scoring_mode"] == "total"
        assert "&lt;Pretty&gt;" in c.get(P+"/").text
        with sqlite3.connect(path) as db:
            db.execute("UPDATE sessions SET expires_at=0")
        assert c.get(P+"/api/me").status_code == 401

def test_throttle(tmp_path):
    with client(tmp_path/"db") as c:
        for _ in range(8):
            assert login(c,password="bad").status_code == 401
        assert login(c,password="bad").status_code == 429

def test_stranger_cannot_lock_out_owner(tmp_path):
    path = tmp_path/"db"
    with client(path) as c:
        assert register(c).status_code == 303
    app = create_app(path, P, True)
    with TestClient(app, base_url="https://testserver", follow_redirects=False, client=("203.0.113.9", 1)) as attacker:
        for _ in range(8):
            assert login(attacker, password="bad").status_code == 401
        assert login(attacker, password="bad").status_code == 429
    with TestClient(app, base_url="https://testserver", follow_redirects=False, client=("198.51.100.4", 1)) as owner:
        assert login(owner).status_code == 303

def test_hsts_only_when_secure(tmp_path):
    with client(tmp_path/"a") as c:
        assert "max-age=" in c.get(P+"/").headers["strict-transport-security"]
    with client(tmp_path/"b", prefix="", secure=False) as c:
        assert "strict-transport-security" not in c.get("/").headers

def test_change_password(tmp_path):
    with client(tmp_path/"db") as c, client(tmp_path/"db") as other:
        assert register(c).status_code == 303
        assert login(other).status_code == 303
        tok = csrf(c, P+"/settings")
        bad = c.post(P+"/settings/password", data={"current_password":"nope","new_password":"new-pass-123","csrf":tok})
        assert bad.status_code == 401
        ok = c.post(P+"/settings/password", data={"current_password":PASSWORD,"new_password":"new-pass-123","csrf":tok})
        assert ok.status_code == 303
        assert c.get(P+"/api/me").status_code == 200
        assert other.get(P+"/api/me").status_code == 401
        with client(tmp_path/"db") as fresh:
            assert login(fresh).status_code == 401
        with client(tmp_path/"db") as fresh:
            assert login(fresh, password="new-pass-123").status_code == 303
        assert c.post(P+"/settings/password", data={"current_password":"new-pass-123","new_password":"x","csrf":"wrong"}).status_code == 403

def test_account_export_is_own_data_only(tmp_path):
    path = tmp_path/"db"
    with client(path) as c, client(path) as d:
        assert register(c, "alice").status_code == 303
        assert register(d, "bobby").status_code == 303
        with sqlite3.connect(path) as db:
            ids = {n: db.execute("SELECT id FROM accounts WHERE username=?", (n,)).fetchone()[0] for n in ("alice", "bobby")}
            db.execute("INSERT INTO matches(owner_id,game_mode,created_at) VALUES(?,?,?)", (ids["alice"], "x01", 1))
            db.execute("INSERT INTO matches(owner_id,game_mode,created_at) VALUES(?,?,?)", (ids["bobby"], "x01", 2))
        r = c.get(P+"/api/account/export")
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        data = r.json()
        assert data["account"]["username"] == "alice" and "password_hash" not in r.text
        assert [m["owner_id"] for m in data["matches"]] == [ids["alice"]]
        csv_text = c.get(P+"/api/account/export?format=csv").text
        assert csv_text.splitlines()[0].startswith("kind,id,game_or_drill") and "match,1,x01" in csv_text
        assert len(csv_text.strip().splitlines()) == 2
    with client(tmp_path/"anon") as anon:
        assert anon.get(P+"/api/account/export").status_code == 401

def test_standalone(tmp_path):
    with client(tmp_path/"db",prefix="",secure=False) as c:
        assert c.get("/").status_code == 200
        assert register(c,prefix="").status_code == 303
        assert c.get("/api/me").status_code == 200


def test_short_password_registration_and_login(tmp_path):
    path=tmp_path/"db"
    with client(path) as c:
        r=c.post(P+"/register",data={"username":"shortpass","display_name":"Short Password","password":"a","csrf":csrf(c,P+"/register")})
        assert r.status_code==303,r.text
        with sqlite3.connect(path) as db:
            hashed=db.execute("SELECT password_hash FROM accounts WHERE username='shortpass'").fetchone()[0]
            assert hashed.startswith("$argon2id$") and hashed!="a"
    with client(path) as c:
        assert login(c,name="shortpass",password="a").status_code==303
        assert c.get(P+"/api/me").json()["username"]=="shortpass"
    with client(path) as c:
        assert login(c,name="shortpass",password="b").status_code==401
        r=c.post(P+"/register",data={"username":"longpass","display_name":"Long Password","password":"x"*129,"csrf":csrf(c,P+"/register")})
        assert r.status_code==422
        r=c.post(P+"/register",data={"username":"empty","display_name":"Empty","password":"","csrf":csrf(c,P+"/register")})
        assert r.status_code==422
