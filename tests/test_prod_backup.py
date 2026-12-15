import io
import sqlite3
from datetime import datetime,timezone
from prod_backup import snapshot
from test_foundation import client

class Store:
    def __init__(self):self.objects={}
    def put_object(self,**kw):self.objects[kw["Key"]]=kw["Body"].read()
    def get_object(self,**kw):return {"Body":io.BytesIO(self.objects[kw["Key"]])}
    def get_paginator(self,name):return self
    def paginate(self,**kw):return [{"Contents":[{"Key":k,"LastModified":datetime.now(timezone.utc)} for k in self.objects]}]
    def delete_object(self,**kw):del self.objects[kw["Key"]]

def test_off_volume_snapshot_round_trip(tmp_path):
    db=tmp_path/"app.sqlite3"
    with client(db):pass
    store=Store()
    key=snapshot(store,"backup",db,"2026-12-14")
    restored=tmp_path/"restore.sqlite3";restored.write_bytes(store.objects[key])
    with sqlite3.connect(restored) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0]==10
        assert c.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
