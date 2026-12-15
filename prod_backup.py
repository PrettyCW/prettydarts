"""Production-only backup supervisor. One verified off-volume snapshot per UTC day."""
import hashlib
import json
import secrets
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.request import urlopen
from backup_db import copy_database, verify

def snapshot(client,bucket,db,day):
    # Unique candidate is never promoted until download and SQLite integrity agree.
    with tempfile.TemporaryDirectory() as tmp:
        local=Path(tmp)/"snapshot.sqlite3"; restored=Path(tmp)/"restored.sqlite3"
        schema=copy_database(db,local)
        with local.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
        key=f"prettydarts/daily/{day}-{digest[:16]}-{secrets.token_hex(4)}.sqlite3"
        with local.open("rb") as f:
            client.put_object(Bucket=bucket,Key=key,Body=f,ContentType="application/vnd.sqlite3",Metadata={"sha256":digest,"schema":str(schema)})
        body=client.get_object(Bucket=bucket,Key=key)["Body"]
        with closing(body),restored.open("wb") as f:
            for chunk in iter(lambda:body.read(1024*1024),b""):f.write(chunk)
        with restored.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=digest:raise RuntimeError("Backup checksum mismatch")
        with closing(sqlite3.connect(restored.as_uri()+"?mode=ro",uri=True)) as c:
            if verify(c)!=schema:raise RuntimeError("Backup schema mismatch")
        print(f"PROD_BACKUP: verified off-volume round trip; {key}; schema {schema}; {local.stat().st_size} bytes",flush=True)
        # Only a round-trip verified object receives a retention marker.
        import io
        marker=key+".verified.json"
        client.put_object(Bucket=bucket,Key=marker,Body=io.BytesIO(json.dumps({"sha256":digest,"schema":schema}).encode()),ContentType="application/json")
        try:prune_verified(client,bucket,key)
        except Exception as e:print("PROD_BACKUP: retention cleanup failed ("+type(e).__name__+")",file=sys.stderr,flush=True)
        return key

def prune_verified(client,bucket,current,keep=14):
    # Older pre-marker backups are preserved; never treat an uploaded candidate as verified.
    paginator=client.get_paginator("list_objects_v2")
    marks=[o for page in paginator.paginate(Bucket=bucket,Prefix="prettydarts/daily/") for o in page.get("Contents",[]) if o["Key"].endswith(".sqlite3.verified.json")]
    marks.sort(key=lambda o:(o["Key"]==current+".verified.json",o["LastModified"],o["Key"]),reverse=True)
    for entry in marks[keep:]:
        marker=entry["Key"];key=marker.removesuffix(".verified.json")
        client.delete_object(Bucket=bucket,Key=marker)
        client.delete_object(Bucket=bucket,Key=key)

def status_write(path,status,last_success):
    # Replace atomically; health only exposes this small nonsecret projection.
    path=Path(path);tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(status=status,last_success=last_success)))
    tmp.replace(path)

def retry_delay(failures):
    return min(3600,300*2**min(max(failures-1,0),4))

def next_day_delay(now):
    tomorrow=(now+timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0)
    return max(1,(tomorrow-now).total_seconds())

def backup_attempt(client,bucket,db,path,last_success,now=None):
    now=now or datetime.now(timezone.utc)
    try:
        snapshot(client,bucket,db,now.date().isoformat())
    except Exception as e:
        status_write(path,"degraded",last_success)
        print("PROD_BACKUP: backup failed ("+type(e).__name__+")",file=sys.stderr,flush=True)
        return False,last_success
    last_success=int(datetime.now(timezone.utc).timestamp())
    status_write(path,"verified",last_success)
    return True,last_success

def main():
    import boto3
    from botocore.config import Config
    if os.environ.get("RAILWAY_PROJECT_ID")!="bc82c2d8-7a88-48c9-9c77-e7f22a6b8c13":
        raise RuntimeError("Production supervisor restricted to PrettyDarts")
    db=Path(os.environ["PRETTYDARTS_DB"])
    bucket=os.environ["BACKUP_BUCKET"]
    client=boto3.client("s3",endpoint_url=os.environ["BACKUP_ENDPOINT"],region_name=os.environ["BACKUP_REGION"],
        aws_access_key_id=os.environ["BACKUP_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["BACKUP_SECRET_ACCESS_KEY"],
        config=Config(s3={"addressing_style":"virtual"},connect_timeout=10,read_timeout=30,retries={"max_attempts":2},request_checksum_calculation="when_required",response_checksum_validation="when_required"))
    port=int(os.environ.get("PORT","8080"))
    marker=db.parent/".prettydarts-backup-status.json"
    last_success=None
    try:last_success=json.loads(marker.read_text()).get("last_success")
    except (OSError,ValueError):pass
    status_write(marker,"starting",last_success)
    # Unique per process: a previous deployment's verified marker cannot open the gate.
    ready=Path(tempfile.gettempdir())/("prettydarts-ready-"+secrets.token_hex(16))
    proc=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--host","0.0.0.0","--port",str(port)],
        env=dict(os.environ,PRETTYDARTS_BACKUP_STATUS=str(marker),PRETTYDARTS_STARTUP_READY=str(ready)))
    def stop(*_):
        if proc.poll() is None:proc.terminate()
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    try:
        for _ in range(100):
            if proc.poll() is not None:raise RuntimeError("Server exited")
            try:
                with urlopen(f"http://127.0.0.1:{port}/health/live",timeout=1) as r:
                    if r.status==200:break
            except OSError:time.sleep(.2)
        else:raise RuntimeError("Server not ready")
        # Startup still requires a newly verified backup; bounded short retries.
        for i in range(3):
            ok,last_success=backup_attempt(client,bucket,db,marker,last_success)
            if ok:break
            if i==2:raise RuntimeError("Startup backup could not be verified")
            try:return proc.wait(timeout=5*(i+1))
            except subprocess.TimeoutExpired:pass
        ready.touch(exist_ok=False)
        failures=0
        while True:
            delay=retry_delay(failures) if failures else next_day_delay(datetime.now(timezone.utc))
            try:return proc.wait(timeout=delay)
            except subprocess.TimeoutExpired:pass
            ok,last_success=backup_attempt(client,bucket,db,marker,last_success)
            failures=0 if ok else failures+1
    finally:
        ready.unlink(missing_ok=True)
        if proc.poll() is None:proc.terminate();proc.wait(timeout=15)

if __name__=="__main__":sys.exit(main())
