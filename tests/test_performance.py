"""Performance regressions: bandwidth, batch persistence and bounded work."""
import json
import re
import sqlite3
from test_foundation import client,register,P
from test_live import headers,new,action
from test_practice import create,act

def test_static_version_cache_and_private_data(tmp_path):
    with client(tmp_path/"db") as c:
        register(c)
        page=c.get(P+"/play")
        url=re.search(r'href="([^"]+/static/site.css\?v=[0-9a-f]+)"',page.text)[1]
        asset=c.get(url)
        assert asset.headers["cache-control"]=="public, max-age=31536000, immutable"
        assert "gzip"==asset.headers.get("content-encoding")
        assert "immutable" not in c.get(P+"/static/site.css?v=old").headers["cache-control"]
        assert page.headers["cache-control"]=="no-store"
        assert c.get(P+"/api/me").headers["cache-control"]=="no-store"

def test_batch_atomic_idempotent_and_individual_undo(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        a=create(c,h,targets=["T20","D20","BULL"],repeats=2)
        assert a["batch_targets"]==["T20","D20","BULL"]
        bad=act(c,h,a,"batch",darts=["T20","INVALID","BULL"])
        assert bad.status_code==422
        assert c.get(P+f"/api/practice/attempts/{a['id']}").json()["revision"]==0
        n=act(c,h,a,"batch",darts=["T20","MISS","BULL"]).json()
        assert n["revision"]==3 and n["metrics"]["throws"]==3 and n["metrics"]["hits"]==2
        assert [e["target"] for e in n["events"]]==["T20","D20","BULL"]
        assert act(c,h,a,"batch",darts=["T20","MISS","BULL"]).json()["revision"]==3
        assert act(c,h,a,"batch",darts=["T20"]).status_code==409
        u=act(c,h,n,"undo",key="action-key-00000002").json()
        assert u["revision"]==4 and u["metrics"]["throws"]==2 and u["batch_targets"]==["BULL"]
        assert [e["darts"] for e in u["events"]]==[["T20"],["MISS"]]

def test_500_dart_session_request_and_payload_measurement(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        a=c.post(P+"/api/practice/attempts",headers=h,json={"key":"500-dart-create-0001","drill":"P24"}).json()
        sizes=[];calls=0
        while a["status"]=="active":
            r=act(c,h,a,"batch",key=f"batch-key-{calls:08}",darts=["T20"]*len(a["batch_targets"]))
            assert r.status_code==200,r.text
            sizes.append(int(r.headers.get("content-length") or len(r.content)));calls+=1;a=r.json()
        assert calls==167 and a["metrics"]["throws"]==500 and a["metrics"]["points"]==30000
        assert a["metrics"]["exact_darts"]==500 and a["metrics"]["rolling_50"]==180
        assert "rolling_buffer" not in a["state"]
        assert len(a["events"])<=3
        full=c.get(P+f"/api/practice/attempts/{a['id']}?full=true").json()
        assert len(full["events"])==500
        print(f"QA practice 500 darts: {calls} scoring requests; response bytes (transport Content-Length when present) {sum(sizes)}, max {max(sizes)}",flush=True)

def test_compact_match_payload_matches_full_ledger(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c);a=new(c,h)
        for i in range(12):
            r=action(c,h,a,key=f"visit-key-{i:08}",player=0,mode="dart",darts=["S1","S1","S1"])
            assert r.status_code==200,r.text
            a=r.json()
        path=P+f"/api/matches/{a['id']}"
        full=c.get(path,headers={"Accept-Encoding":"identity"})
        compact=c.get(path,headers={"Accept-Encoding":"identity","X-PrettyDarts-Compact":"1"})
        zipped=c.get(path,headers={"Accept-Encoding":"gzip","X-PrettyDarts-Compact":"1"})
        assert full.json()["stats"]==compact.json()["stats"]
        assert full.json()["state"]==compact.json()["state"]
        assert len(compact.json()["recent"])==12 and len(compact.content)<len(full.content)
        assert zipped.headers["content-encoding"]=="gzip"
        print(f"QA X01 12-visit snapshot bytes: full {len(full.content)}, compact {len(compact.content)}, gzip {zipped.headers.get('content-length','streamed')}",flush=True)
