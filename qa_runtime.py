"""Private disposable Railway runtime probe, NOT a production entry point."""
import http.client
import json
import os
import re
import secrets
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlencode
from backup_db import copy_database

def main():
    if os.environ.get("RAILWAY_PROJECT_ID")!="c965038f-ee7f-414c-b02a-a4eb94a006f1" or os.environ.get("RAILWAY_ENVIRONMENT_ID")!="a5584d3f-bc73-4d03-8053-1183e9424d64":
        raise RuntimeError("Runtime probe is restricted to disposable PrettyDarts QA")
    db=Path(os.environ.get("PRETTYDARTS_DB","/data/prettydarts.sqlite3"))
    if not db.resolve().is_relative_to(Path("/data")):
        raise RuntimeError("Expected mounted QA database")
    port=int(os.environ.get("PORT","8080"));prefix="/prettydarts"
    marker=db.parent/".prettydarts-qa-proof.json"
    proc=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--host","0.0.0.0","--port",str(port)])
    def stop(signum,frame):
        proc.terminate()
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    jar=SimpleCookie()
    def request(method,path,body=None,csrf=None):
        headers={}
        if jar:headers["Cookie"]="; ".join(k+"="+v.value for k,v in jar.items())
        if isinstance(body,dict):body=json.dumps(body);headers["Content-Type"]="application/json"
        elif body is not None:headers["Content-Type"]="application/x-www-form-urlencoded"
        if csrf:headers["X-CSRF-Token"]=csrf
        c=http.client.HTTPConnection("127.0.0.1",port,timeout=10)
        try:
            c.request(method,path,body,headers);r=c.getresponse()
            for k,v in r.getheaders():
                if k.lower()=="set-cookie":jar.load(v)
            return r.status,r.read(),dict(r.getheaders())
        finally:c.close()
    def proof(path,data):
        with closing(sqlite3.connect(path)) as c:
            row=c.execute("SELECT owner_id,status,revision,state_json FROM matches WHERE id=?",(data["match"],)).fetchone()
            if row is None or row[:3]!=(data["owner"],"active",1) or json.loads(row[3])["states"][0]["remaining"]!=441:
                raise RuntimeError("QA persisted match proof mismatch")
            if c.execute("SELECT count(*) FROM visits WHERE match_id=? AND undone_at IS NULL",(data["match"],)).fetchone()[0]!=1:
                raise RuntimeError("QA persisted visit proof mismatch")
    try:
        for _ in range(100):
            if proc.poll() is not None:raise RuntimeError("QA HTTP process exited")
            try:
                status,raw,_=request("GET","/health")
                if status==200 and json.loads(raw)["schema"]==10:break
            except OSError:time.sleep(.2)
        else:raise RuntimeError("QA HTTP health unavailable")
        assert request("GET",prefix+"/health")[0]==200
        assert request("GET",prefix+"/static/play.js")[0]==200
        assert request("GET",prefix+"/play")[0]==303
        print("QA_RUNTIME: actual container HTTP health, prefixed assets and auth redirect verified",flush=True)
        if marker.exists():
            data=json.loads(marker.read_text())
            proof(db,data)
            print("QA_RUNTIME: persisted account-owned match and visit survived redeployment",flush=True)
        else:
            status,raw,_=request("GET",prefix+"/register");assert status==200
            token=re.search(rb'name="csrf" value="([^"]+)"',raw)[1].decode()
            form=urlencode(dict(username="qa_"+secrets.token_hex(8),display_name="Disposable QA proof",password=secrets.token_urlsafe(32),csrf=token))
            assert request("POST",prefix+"/register",form)[0]==303
            status,raw,_=request("GET",prefix+"/api/me");assert status==200;owner=json.loads(raw)["id"]
            status,raw,_=request("GET",prefix+"/settings");assert status==200
            csrf=re.search(rb'name="csrf" value="([^"]+)"',raw)[1].decode()
            status,raw,_=request("POST",prefix+"/api/matches",dict(key=secrets.token_hex(16)),csrf)
            assert status==201;mid=json.loads(raw)["id"]
            status,raw,_=request("POST",prefix+f"/api/matches/{mid}/visits",dict(key=secrets.token_hex(16),revision=0,player=0,mode="total",total=60),csrf)
            assert status==200
            data=dict(owner=owner,match=mid);proof(db,data)
            with marker.open("x") as f:json.dump(data,f)
            marker.chmod(0o600)
            print("QA_RUNTIME: created synthetic private account and recorded persistent match proof",flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            backup=Path(tmp)/"backup.sqlite3";restored=Path(tmp)/"restored.sqlite3"
            copy_database(db,backup);copy_database(backup,restored);proof(restored,data)
        print("QA_RUNTIME: actual mounted SQLite database backed up, restored to isolated file, integrity and match proof verified",flush=True)
        return proc.wait()
    finally:
        if proc.poll() is None:
            proc.terminate();proc.wait(timeout=15)

if __name__=="__main__":sys.exit(main())
