import json
import sqlite3
import time
from test_foundation import client,register,P
from test_live import headers,new,action

def post(c,h,kind,**data):
    return c.post(P+"/api/history/"+kind,json={"key":"historical-key-00001","played_at":1000,**data},headers=h)

def test_summary_no_fabricated_darts_and_exports(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        r=post(c,h,"summary",summary={"points":501,"darts":21,"result":"win"})
        assert r.status_code==201,r.text
        d=r.json()
        assert d["visits"]==[] and d["summary"]["darts"]==21
        assert d["state"] is None and d["rules"]["x01"]["start"]==501
        assert c.get(P+"/api/matches").json()==[]
        assert post(c,h,"summary",summary={"points":501,"darts":21,"result":"win"}).json()["id"]==d["id"]
        assert post(c,h,"summary",summary={"points":502,"darts":21}).status_code==409
        r=c.get(P+f"/api/history/{d['id']}/export/json")
        assert r.json()["schema_version"]==1 and r.json()["match"]["visits"]==[]
        assert "summary" in c.get(P+f"/api/history/{d['id']}/export/csv").text

def test_detailed_and_correction(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        r=post(c,h,"detailed",start=100,visits=[{"player":0,"mode":"total","total":60},{"player":0,"mode":"dart","darts":["D20"]}])
        assert r.status_code==201,r.text
        d=r.json();first=d["visits"][0]["id"]
        payload={"key":"correction-key-00001","revision":d["revision"],"reason":"Recorded wrong segments","visit_id":first,
                 "visit":{"player":0,"mode":"dart","darts":["S20","S20","S20"]}}
        path=P+f"/api/history/{d['id']}/correct"
        r=c.post(path,json=payload,headers=h)
        assert r.status_code==200,r.text
        n=r.json()
        assert n["visits"][0]["id"]==first and n["visits"][0]["result"]["visit"]["darts"]==["S20"]*3
        assert n["corrections"][0]["before"][0]["result"]["visit"]["darts"] is None
        assert c.post(path,json=payload,headers=h).json()["revision"]==n["revision"]
        assert c.post(path,json={**payload,"key":"correction-key-00002"},headers=h).status_code==409
        bad={**payload,"key":"correction-key-00003","revision":n["revision"],"visit":{"player":0,"mode":"total","total":50}}
        assert c.post(path,json=bad,headers=h).status_code==422
        assert c.get(P+f"/api/history/{d['id']}").json()["revision"]==n["revision"]

def test_summary_correction_and_external_dedupe(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        args={"external_source":"manual-import","external_id":"abc","summary":{"points":100,"darts":6}}
        d=post(c,h,"summary",**args).json()
        assert post(c,h,"summary",**args,key="different-key-000001").json()["id"]==d["id"]
        path=P+f"/api/history/{d['id']}/correct"
        r=c.post(path,json={"key":"correction-key-00001","revision":0,"reason":"Actual darts","summary":{"points":100,"darts":9}},headers=h)
        assert r.status_code==200,r.text
        assert r.json()["summary"]["darts"]==9 and r.json()["corrections"][0]["before"]["darts"]==6

def test_pagination_filters_ownership(tmp_path):
    path=tmp_path/"db"
    with client(path) as a,client(path) as b:
        register(a);register(b,"second");h=headers(a)
        first=post(a,h,"summary",summary={"points":60}).json()
        second=post(a,h,"summary",key="historical-key-00002",played_at=2000,start=301,summary={"points":90}).json()
        r=a.get(P+"/api/history?limit=1").json()
        assert r["total"]==2 and r["items"][0]["id"]==second["id"]
        assert a.get(P+"/api/history?limit=1&page=2").json()["items"][0]["id"]==first["id"]
        assert a.get(P+"/api/history?start=301&after=1500&before=2500").json()["total"]==1
        assert a.get(P+"/api/history?q=pretty&source=manual_summary").json()["total"]==2
        assert b.get(P+"/api/history").json()["total"]==0
        assert b.get(P+f"/api/history/{first['id']}").status_code==404
        assert b.get(P+f"/api/history/{first['id']}/export/csv").status_code==404
        assert post(a,{},"summary",summary={"points":1}).status_code==403

def test_invalid_and_live_history(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        assert post(c,h,"summary",summary={"points":61,"darts":1}).status_code==422
        assert post(c,h,"detailed",visits=[{"player":0,"mode":"total","total":60}]).status_code==422
        m=new(c,h,start=40)
        d=action(c,h,m,player=0,mode="dart",darts=["D20"]).json()
        assert d["status"]=="completed"
        r=c.get(P+f"/api/history/{m['id']}").json()
        assert r["source"]=="live" and len(r["visits"])==1
        r=c.get(P+"/history")
        assert r.status_code==303 and r.headers["location"]==P+"/stats?tab=history"
        assert c.get(P+"/static/history.js").status_code==200

def test_csv_formula_safety():
    from history import safe_cell
    assert safe_cell("=1+2")=="'=1+2"
    assert safe_cell(" @evil")=="' @evil"
    assert safe_cell(None)==""
    assert safe_cell("\ttext")=="'\ttext"
    assert safe_cell(42)==42
