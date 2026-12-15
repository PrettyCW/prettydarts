"""Production-only backup supervisor. One verified off-volume snapshot per UTC day."""
import hashlib
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen
from backup_db import copy_database, verify

def snapshot(client,bucket,db,day):
    # Unique candidate is never promoted until download and SQLite integrity agree.
    with tempfile.TemporaryDirectory() as tmp:
        local=Path(tmp)/"snapshot.sqlite3"; restored=Path(tmp)/"restored.sqlite3"
        schema=copy_database(db,local)
        with local.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
        key=f"prettydarts/daily/{day}-{digest[:16]}.sqlite3"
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
        # Keep the latest 14 verified daily snapshots (or deployment snapshots).
        paginator=client.get_paginator("list_objects_v2")
        entries=[o for page in paginator.paginate(Bucket=bucket,Prefix="prettydarts/daily/") for o in page.get("Contents",[]) if o["Key"].endswith(".sqlite3")]
        entries.sort(key=lambda o:o["LastModified"],reverse=True)
        for entry in entries[14:]:
            if entry["Key"]!=key:client.delete_object(Bucket=bucket,Key=entry["Key"])
        return key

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
    proc=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--host","0.0.0.0","--port",str(port)])
    def stop(*_):
        if proc.poll() is None:proc.terminate()
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    try:
        for _ in range(100):
            if proc.poll() is not None:raise RuntimeError("Server exited")
            try:
                with urlopen(f"http://127.0.0.1:{port}/health",timeout=1) as r:
                    if r.status==200:break
            except OSError:time.sleep(.2)
        else:raise RuntimeError("Server not ready")
        # Do not continue production startup if its first durable backup fails.
        snapshot(client,bucket,db,datetime.now(timezone.utc).date().isoformat())
        while True:
            try:return proc.wait(timeout=86400)
            except subprocess.TimeoutExpired:pass
            try:snapshot(client,bucket,db,datetime.now(timezone.utc).date().isoformat())
            except Exception as e:print("PROD_BACKUP: daily backup failed ("+type(e).__name__+"); will retry next cycle",file=sys.stderr,flush=True)
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=15)

if __name__=="__main__":sys.exit(main())
