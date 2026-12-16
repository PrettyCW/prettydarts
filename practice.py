"""Versioned practice rules and owner-scoped persistent drill sessions."""
from collections import Counter, deque
from dataclasses import asdict
from functools import lru_cache
import hashlib
import json
import secrets
import statistics
import time
from typing import Literal
from fastapi import HTTPException, Query, Request
from pydantic import Field
from live import Model, Action, encode, digest
from x01 import BOARD, base, Rules, LegState, RuleError, SEGMENTS, DOUBLES, achievable_scores, checkout_routes, score_darts

VERSION=1
D=[f"D{i}" for i in range(1,21)]+["BULL"]
S=[f"S{i}" for i in range(1,21)]
T=[f"T{i}" for i in range(1,21)]
CATALOG={
 "P01":("100 Darts","Scoring","100 throws; total points","points",100),
 "P02":("Count Up","Scoring","10 visits / 30 darts","points",30),
 "P03":("Triple 20","Triples","100 darts at T20","fixed",100),
 "P04":("Triple 19","Triples","100 darts at T19","fixed",100),
 "P05":("Triple 18","Triples","100 darts at T18","fixed",100),
 "P06":("Power Scoring","Scoring","20 visits; 100+, 140+, 180","points",60),
 "P07":("Bob's 27","Doubles","27 starting points; 3 darts per double; elimination below zero","bob",None),
 "P08":("Around the Doubles","Doubles","D1–D20 then bull; hit to advance","around",None),
 "P09":("100 Doubles","Doubles","100 darts; selected or cycling double","fixed",100),
 "P10":("Favorite Double","Doubles","30 darts at chosen double","fixed",30),
 "P11":("Random Doubles","Doubles","20 seeded visits; one double per visit","random",60),
 "P12":("Checkout 170","Finishing","Double-out 170; repeatable; no dart limit","checkout",None),
 "P13":("Checkout 121","Finishing","House variant: 20 attempts, 9 darts each; +/-1 on result","checkout",None),
 "P14":("Random Checkouts","Finishing","20 seeded legal starts 2–170; three darts per attempt","checkout",None),
 "P15":("Low Checkouts","Finishing","20 seeded legal starts 2–40","checkout",None),
 "P16":("Medium Checkouts","Finishing","20 seeded legal starts 41–80","checkout",None),
 "P17":("High Checkouts","Finishing","20 seeded legal starts 81–170","checkout",None),
 "P18":("Around the Clock","Accuracy","1–20; hit to advance; selectable ring","around",None),
 "P19":("Random Singles","Accuracy","60 seeded single targets","random",60),
 "P20":("Random Triples","Triples","60 seeded triple targets","random",60),
 "P21":("Bull Challenge","Accuracy","60 darts; outer and inner bull rates","bull",60),
 "P22":("20–19–18 Switching","Switching","T20/T19/T18 repeated for 30 visits","fixed",90),
 "P23":("Random Targets","Switching","60 seeded board targets","random",60),
 "P24":("500 Darts","Endurance","500 exact darts; rolling 50-dart consistency","points",500),
 "P25":("Solo 501","Simulation","Solo straight-in, double-out 501","checkout",None),
 "CUSTOM":("Custom targets","Accuracy","Target sequence, repetitions, dart limit and scoring rule","custom",None)
}
DEFERRED=[("P26","Computer 501"),("P27","Match Pressure"),("P28","JDC Challenge")]
MIGRATION=(
 """CREATE TABLE practice_attempts(id INTEGER PRIMARY KEY,owner_id INTEGER NOT NULL REFERENCES accounts(id),
 drill TEXT NOT NULL,version INTEGER NOT NULL,config_json TEXT NOT NULL,seed TEXT NOT NULL,state_json TEXT NOT NULL,
 status TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 0,created_at INTEGER NOT NULL,updated_at INTEGER NOT NULL,
 completed_at INTEGER,create_key TEXT NOT NULL,create_hash TEXT NOT NULL,UNIQUE(owner_id,create_key))""",
 "CREATE INDEX practice_history ON practice_attempts(owner_id,drill,version,config_json,id DESC)",
 """CREATE TABLE practice_events(id INTEGER PRIMARY KEY,attempt_id INTEGER NOT NULL REFERENCES practice_attempts(id),
 revision INTEGER NOT NULL,before_json TEXT NOT NULL,observation_json TEXT NOT NULL,created_at INTEGER NOT NULL,
 undone_at INTEGER,UNIQUE(attempt_id,revision))""",
 "CREATE INDEX practice_events_active ON practice_events(attempt_id,undone_at,id)",
 """CREATE TABLE practice_actions(attempt_id INTEGER NOT NULL REFERENCES practice_attempts(id),action_key TEXT NOT NULL,
 request_hash TEXT NOT NULL,PRIMARY KEY(attempt_id,action_key))"""
)

class Create(Model):
    dart_type:Literal["unspecified","bar","metal"]="unspecified"
    key:str=Field(min_length=16,max_length=100)
    drill:str
    target:str|None=None
    ring:Literal["any","S","D","T"]|None=None
    repeats:int|None=Field(default=None,ge=1,le=100)
    targets:list[str]|None=Field(default=None,min_length=1,max_length=100)
    dart_limit:int|None=Field(default=None,ge=1,le=10000)
    scoring:Literal["hits","points"]|None=None

class Throw(Action):
    mode:Literal["dart","total"]="dart"
    segment:str|None=None
    total:int|None=None

class Batch(Action):
    darts:list[str]=Field(min_length=1,max_length=3)

BATCHABLE=frozenset(("P01","P02","P03","P04","P05","P06","P09","P10","P11","P19","P20","P21","P22","P23","P24","CUSTOM"))

def configuration(body):
    p=body.drill
    if p not in CATALOG:raise RuleError("Unknown or deferred drill")
    supplied=body.model_dump(exclude={"key","drill","dart_type"},exclude_none=True)
    allowed={"P09":{"target"},"P10":{"target"},"P12":{"repeats"},"P18":{"ring"},
             "CUSTOM":{"targets","dart_limit","repeats","scoring"}}.get(p,set())
    if set(supplied)-allowed:raise RuleError("Unsupported drill configuration")
    if p in ("P09","P10"):
        target=body.target or ("cycle" if p=="P09" else "D20")
        if target not in D and not (p=="P09" and target=="cycle"):raise RuleError("Choose a valid double")
        return {"target":target}
    if p=="P12":return {"repeats":body.repeats or 1}
    if p=="P18":return {"ring":body.ring or "any"}
    if p=="CUSTOM":
        targets=body.targets
        if not targets or any(t not in BOARD or t=="MISS" for t in targets):raise RuleError("Choose actual board targets")
        repeat=body.repeats or 1
        return {"targets":targets,"repeats":repeat,"dart_limit":body.dart_limit or len(targets)*repeat,"scoring":body.scoring or "hits"}
    return {}

def choose(seed,index,pool):
    h=hashlib.sha256(f"{seed}:{index}".encode()).digest()
    return pool[int.from_bytes(h[:8],"big")%len(pool)]

@lru_cache(maxsize=4)
def checkout_pool(lo,hi):
    return tuple(n for n in range(lo,hi+1) if checkout_routes(Rules(n),LegState(n,True),limit=1))

def checkout_start(p,seed,i,previous=None,won=False):
    if p=="P12":return 170
    if p=="P25":return 501
    if p=="P13":return 121 if previous is None else min(170,max(2,previous+(1 if won else -1)))
    lo,hi={"P14":(2,170),"P15":(2,40),"P16":(41,80),"P17":(81,170)}[p]
    return choose(seed,i,checkout_pool(lo,hi))

def start_state(p,config,seed):
    s=dict(throws=0,raw_points=0,points=0,score=27 if p=="P07" else 0,known_darts=0,
           target_throws=0,hits=0,outer=0,inner=0,index=0,group_hits=0,visit_darts=0,visit_points=0,
           visits=0,thresholds={"100":0,"140":0,"180":0},attempts=0,successes=0,attempt_darts=0,
           finish_darts=0,busts=0,done=False,outcome=None,rolling_buffer=[],rolling_n=0,rolling_sum=0.0,rolling_sq=0.0,
           rolling_50=None,rolling_consistency=None)
    if CATALOG[p][3]=="checkout":
        n=checkout_start(p,seed,0)
        s.update(start=n,left=n,visit_start=n,pending=[],last_start=None,last_success=None)
    return s

def target(p,c,seed,s):
    if s["done"]:return None
    i=s["index"];n=s["throws"]
    if p in ("P03","P04","P05"):return {"P03":"T20","P04":"T19","P05":"T18"}[p]
    if p in ("P07","P08"):return D[i]
    if p=="P09":return D[(n//3)%len(D)] if c["target"]=="cycle" else c["target"]
    if p=="P10":return c["target"]
    if p=="P11":return choose(seed,n//3,D)
    if p=="P18":return ("ANY" if c["ring"]=="any" else c["ring"])+str(i+1)
    if p=="P19":return choose(seed,n,S)
    if p=="P20":return choose(seed,n,T)
    if p=="P21":return "25/BULL"
    if p=="P22":return ("T20","T19","T18")[n%3]
    if p=="P23":return choose(seed,n,S+D+T+["25"])
    if p=="CUSTOM":return c["targets"][n%len(c["targets"])]
    return None

def hit(t,d):
    if t is None:return None
    d=base(d)
    if t=="25/BULL":return d in ("25","BULL")
    if t.startswith("ANY"):return d in (r+t[3:] for r in "SDT")
    return t==d

def limit(p,c):
    if p=="CUSTOM":return min(c["dart_limit"],len(c["targets"])*c["repeats"])
    return CATALOG[p][4]

def finish(s,outcome="complete"):
    s["done"]=True;s["outcome"]=outcome

def record_visit(s):
    s["visits"]+=1
    for n in (100,140,180):
        if s["visit_points"]>=n:s["thresholds"][str(n)]+=1
    s["visit_darts"]=s["visit_points"]=0

def aggregate_count(p,c,s):
    if p not in ("P01","P02","P06"):return None
    return min(3-s["visit_darts"],limit(p,c)-s["throws"]) if not s["done"] else None

def checkout_throw(p,c,seed,s,d):
    s["pending"].append(d)
    s["attempt_darts"]+=1
    n=s["left"]-SEGMENTS[d]
    bust=n<0 or n==1 or (n==0 and d not in DOUBLES)
    won=n==0 and not bust
    s["left"]=s["visit_start"] if bust else n
    if len(s["pending"])==3 or bust or won:
        v=score_darts(Rules(s["start"]),LegState(s["visit_start"],True),s["pending"])
        s["points"]+=v.credited;s["visit_points"]=v.credited
        record_visit(s)
        s["busts"]+=int(v.bust)
        s["pending"]=[];s["visit_start"]=s["left"]
    cap=9 if p=="P13" else 3 if p in ("P14","P15","P16","P17") else None
    ended=won or (cap is not None and (s["attempt_darts"]>=cap or (bust and cap==3)))
    if ended:
        # A nine-throw house challenge can end midway through a visit after an early bust.
        # Preserve the actual credited prefix; do not manufacture a third dart.
        if s["pending"]:
            credited=s["visit_start"]-s["left"]
            s["points"]+=credited;s["visit_points"]=credited
            record_visit(s)
            s["pending"]=[];s["visit_start"]=s["left"]
        s["attempts"]+=1;s["successes"]+=int(won)
        if won:s["finish_darts"]+=s["attempt_darts"]
        s["last_start"]=s["start"];s["last_success"]=won
        s["score"]=s["successes"]
        repeats=c.get("repeats",1) if p in ("P12","P25") else 20
        if s["attempts"]>=repeats:finish(s)
        else:
            n=checkout_start(p,seed,s["attempts"],s["start"],won)
            s.update(start=n,left=n,visit_start=n,pending=[],attempt_darts=0)

def apply(p,c,seed,state,mode,segment=None,total=None):
    if state["done"]:raise RuleError("Drill is already complete")
    s=json.loads(encode(state))
    t=target(p,c,seed,s)
    count=1
    if mode=="total":
        count=aggregate_count(p,c,s)
        if segment is not None or count is None or type(total) is not int or total not in achievable_scores(count):
            raise RuleError("Invalid aggregate score or drill requires individual darts")
        raw=total;d=None;h=None
    else:
        if total is not None or segment not in SEGMENTS:raise RuleError("Choose a valid dart segment")
        d=segment;raw=SEGMENTS[d];h=hit(t,d)
    s["throws"]+=count;s["raw_points"]+=raw;s["known_darts"]+=int(d is not None)
    if t is not None:
        s["target_throws"]+=1;s["hits"]+=int(h)
    kind=CATALOG[p][3]
    if kind=="checkout":
        checkout_throw(p,c,seed,s,d)
    else:
        s["points"]+=raw;s["visit_darts"]+=count;s["visit_points"]+=raw
        if kind=="bob":
            s["group_hits"]+=int(h)
            if s["visit_darts"]==3:
                val=SEGMENTS[t]
                s["score"]+=val*s["group_hits"] if s["group_hits"] else -val
                s["group_hits"]=0;s["index"]+=1
                if s["score"]<0:finish(s,"eliminated")
                elif s["index"]==len(D):finish(s)
        elif kind=="around":
            if h:s["index"]+=1
            s["score"]=s["index"]
            if s["index"]==(21 if p=="P08" else 20):finish(s)
        elif kind=="points":
            s["score"]=s["points"]
        elif kind=="bull":
            s["outer"]+=int(d=="25");s["inner"]+=int(d=="BULL")
            s["score"]=25*s["outer"]+50*s["inner"]
        else:
            s["score"]=s["points"] if kind=="custom" and c["scoring"]=="points" else s["hits"]
        if p=="P24":
            b=s["rolling_buffer"];b.append(raw)
            if len(b)>50:b.pop(0)
            if len(b)==50:
                avg=sum(b)/50*3
                s["rolling_50"]=round(avg,2);s["rolling_n"]+=1;s["rolling_sum"]+=avg;s["rolling_sq"]+=avg*avg
                n=s["rolling_n"]
                s["rolling_consistency"]=round(max(0,s["rolling_sq"]/n-(s["rolling_sum"]/n)**2)**0.5,2)
        maximum=limit(p,c)
        if maximum is not None and s["throws"]>=maximum:finish(s)
        if s["visit_darts"]==3 or s["done"]:record_visit(s)
    observation=dict(mode=mode,darts=[d] if d is not None else None,dart_count=count,raw_points=raw,
                     target=t,target_hit=h,checkout_start=state.get("start"),checkout_before=state.get("left"),
                     checkout_after=s.get("left"),score=s["score"])
    return s,observation

def metrics(p,c,s):
    def ratio(a,b,k=1):return round(a/b*k,2) if b else None
    # checkout drills credit points when the turn ends; count the turn in progress too
    live=s["points"]+(s["visit_start"]-s["left"] if s.get("pending") else 0)
    return dict(throws=s["throws"],points=live,raw_points=s["raw_points"],score=s["score"],
                average=ratio(live,s["throws"],3),target_pct=ratio(s["hits"],s["target_throws"],100),
                target_throws=s["target_throws"],hits=s["hits"],exact_darts=s["known_darts"],
                outer_pct=ratio(s["outer"],s["throws"],100) if p=="P21" else None,
                inner_pct=ratio(s["inner"],s["throws"],100) if p=="P21" else None,
                successes=s["successes"],attempts=s["attempts"],success_pct=ratio(s["successes"],s["attempts"],100),
                darts_per_finish=ratio(s["finish_darts"],s["successes"]),busts=s["busts"],visits=s["visits"],
                thresholds=s["thresholds"],rolling_50=s["rolling_50"],rolling_consistency=s["rolling_consistency"],
                progress=s["index"],outcome=s["outcome"])

def rank_value(p,c,s):
    if p in ("P08","P18","P12","P25"):return s["throws"],"min","Darts to complete"
    if p in ("P13","P14","P15","P16","P17"):return s["successes"],"max","Successful attempts"
    if p=="P07":return s["score"],"max","Bob's score"
    if p=="P21" or CATALOG[p][3]=="points" or p=="CUSTOM" and c["scoring"]=="points":return s["score"],"max","Points"
    return s["hits"],"max","Target hits"

def install(site,db,require,csrf_check):
    def own(c,a,aid):
        row=c.execute("SELECT * FROM practice_attempts WHERE id=? AND owner_id=?",(aid,a)).fetchone()
        if row is None:raise HTTPException(404,"Practice attempt not found")
        return row
    def check(request):
        a=require(request);csrf_check(request,request.headers.get("x-csrf-token",""),a);return a
    def meta(row):
        p=row["drill"];c=json.loads(row["config_json"]);s=json.loads(row["state_json"])
        value,direction,label=rank_value(p,c,s)
        return dict(id=row["id"],dart_type=row["dart_type"],drill=p,name=CATALOG[p][0],version=row["version"],config=c,seed=row["seed"],
                    status=row["status"],revision=row["revision"],created_at=row["created_at"],completed_at=row["completed_at"],
                    duration_seconds=max(0,(row["completed_at"] or row["updated_at"])-row["created_at"]),
                    metrics=metrics(p,c,s),record_value=value,record_direction=direction,record_label=label)
    def snapshot(c,row,full=False,compact=False):
        m=meta(row);p=m["drill"];conf=m["config"];s=json.loads(row["state_json"])
        m["state"]={k:v for k,v in s.items() if k not in ("rolling_buffer","rolling_n","rolling_sum","rolling_sq")};m["target"]=target(p,conf,m["seed"],s);m["limit"]=limit(p,conf)
        size=min(3-s["visit_darts"],m["limit"]-s["throws"]) if p in BATCHABLE and not s["done"] and row["status"]=="active" else 0
        m["batch_targets"]=[target(p,conf,m["seed"],dict(s,throws=s["throws"]+i)) for i in range(size)]
        m["aggregate_count"]=aggregate_count(p,conf,s)
        m["checkout_routes"]=checkout_routes(Rules(s["start"]),LegState(s["left"],True),limit=3,max_darts=3-len(s["pending"])) if "left" in s and not s["done"] else []
        query="SELECT * FROM practice_events WHERE attempt_id=? AND undone_at IS NULL ORDER BY id"
        if not full:query="SELECT * FROM ("+query+(" DESC LIMIT 3" if compact else " DESC LIMIT 12")+") ORDER BY id"
        m["events"]=[dict(id=e["id"],created_at=e["created_at"],**json.loads(e["observation_json"])) for e in c.execute(query,(row["id"],))]
        return m

    @site.get("/api/practice/catalog")
    def catalog(request:Request):
        require(request)
        return dict(drills=[dict(id=p,name=v[0],category=v[1],description=v[2],kind=v[3],limit=v[4],version=VERSION) for p,v in CATALOG.items()],
                    deferred=[dict(id=p,name=n) for p,n in DEFERRED])

    @site.get("/api/practice/attempts")
    def listing(request:Request,drill:str|None=None,status:Literal["active","completed","abandoned"]|None=None,dart_type:Literal["unspecified","bar","metal"]|None=None,page:int=Query(1,ge=1),limit:int=Query(25,ge=1,le=100)):
        a=require(request);where="owner_id=?";args=[a["id"]]
        if drill:where+=" AND drill=?";args.append(drill)
        if status is not None:where+=" AND status=?";args.append(status)
        if dart_type is not None:where+=" AND dart_type=?";args.append(dart_type)
        with db() as c:
            c.execute("BEGIN")
            total=c.execute("SELECT count(*) FROM practice_attempts WHERE "+where,args).fetchone()[0]
            rows=c.execute("SELECT * FROM practice_attempts WHERE "+where+" ORDER BY id DESC LIMIT ? OFFSET ?",[*args,limit,(page-1)*limit]).fetchall()
            return dict(total=total,page=page,limit=limit,items=[meta(r) for r in rows])

    @site.post("/api/practice/attempts",status_code=201)
    def create(request:Request,body:Create):
        a=check(request)
        try:conf=configuration(body)
        except RuleError as e:raise HTTPException(422,str(e))
        h=digest(body.model_dump(exclude={"dart_type"} if body.dart_type=="unspecified" else set()))
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            old=c.execute("SELECT * FROM practice_attempts WHERE owner_id=? AND create_key=?",(a["id"],body.key)).fetchone()
            if old:
                if old["create_hash"]!=h:raise HTTPException(409,"Creation key reused")
                return snapshot(c,old)
            now=int(time.time());seed=secrets.token_hex(16)
            aid=c.execute("""INSERT INTO practice_attempts(owner_id,drill,version,config_json,seed,state_json,status,created_at,updated_at,create_key,create_hash,dart_type)
              VALUES(?,?,?,?,?,?,'active',?,?,?,?,?)""",(a["id"],body.drill,VERSION,encode(conf),seed,encode(start_state(body.drill,conf,seed)),now,now,body.key,h,body.dart_type)).lastrowid
            return snapshot(c,own(c,a["id"],aid))

    @site.get("/api/practice/attempts/{aid}")
    def detail(request:Request,aid:int,full:bool=False):
        a=require(request)
        with db() as c:
            c.execute("BEGIN");return snapshot(c,own(c,a["id"],aid),full)

    @site.get("/api/practice/attempts/{aid}/records")
    def records(request:Request,aid:int):
        a=require(request)
        with db() as c:
            c.execute("BEGIN");row=own(c,a["id"],aid)
            rows=c.execute("""SELECT * FROM practice_attempts WHERE owner_id=? AND drill=? AND version=? AND config_json=? AND dart_type=? AND status='completed' ORDER BY completed_at,id""",
                           (a["id"],row["drill"],row["version"],row["config_json"],row["dart_type"]))
            recent=deque(maxlen=50);best=None;count=0
            for r in rows:
                item=meta(r);count+=1;recent.append(item)
                if best is None or (item["record_value"]<best["record_value"] if item["record_direction"]=="min" else item["record_value"]>best["record_value"]):best=item
            return dict(completed=count,best=best,recent=list(recent))

    def mutate(request,aid,body,kind):
        a=check(request);h=digest(dict(kind=kind,body=body.model_dump()))
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            row=own(c,a["id"],aid)
            old=c.execute("SELECT * FROM practice_actions WHERE attempt_id=? AND action_key=?",(aid,body.key)).fetchone()
            if old:
                if old["request_hash"]!=h:raise HTTPException(409,"Action key reused")
                return snapshot(c,row)
            if row["revision"]!=body.revision:raise HTTPException(409,"Practice changed; reload")
            if row["status"]=="abandoned" or row["status"]=="completed" and kind!="undo":
                raise HTTPException(409,"Practice is not active")
            p=row["drill"];conf=json.loads(row["config_json"]);s=json.loads(row["state_json"]);rev=row["revision"]+1;now=int(time.time());status="active"
            if kind=="throw":
                try:next_s,obs=apply(p,conf,row["seed"],s,body.mode,body.segment,body.total)
                except RuleError as e:raise HTTPException(422,str(e))
                c.execute("INSERT INTO practice_events(attempt_id,revision,before_json,observation_json,created_at) VALUES(?,?,?,?,?)",
                          (aid,rev,encode(s),encode(obs),now))
                s=next_s
                if s["done"]:status="completed"
            elif kind=="batch":
                if p not in BATCHABLE or len(body.darts)>min(3-s["visit_darts"],limit(p,conf)-s["throws"]):
                    raise HTTPException(422,"Batch exceeds the remaining visit or drill")
                for i,d in enumerate(body.darts):
                    try:next_s,obs=apply(p,conf,row["seed"],s,"dart",d)
                    except RuleError as e:raise HTTPException(422,str(e))
                    c.execute("INSERT INTO practice_events(attempt_id,revision,before_json,observation_json,created_at) VALUES(?,?,?,?,?)",
                              (aid,rev+i,encode(s),encode(obs),now))
                    s=next_s
                rev+=len(body.darts)-1
                if s["done"]:status="completed"
            elif kind=="undo":
                last=c.execute("SELECT * FROM practice_events WHERE attempt_id=? AND undone_at IS NULL ORDER BY id DESC LIMIT 1",(aid,)).fetchone()
                if not last:raise HTTPException(409,"No throw to undo")
                s=json.loads(last["before_json"])
                c.execute("UPDATE practice_events SET undone_at=? WHERE id=?",(now,last["id"]))
            else:status="abandoned"
            c.execute("UPDATE practice_attempts SET state_json=?,revision=?,status=?,updated_at=?,completed_at=? WHERE id=?",
                      (encode(s),rev,status,now,now if status=="completed" else None,aid))
            c.execute("INSERT INTO practice_actions VALUES(?,?,?)",(aid,body.key,h))
            return snapshot(c,own(c,a["id"],aid),compact=kind in ("throw","batch"))

    @site.post("/api/practice/attempts/{aid}/throw")
    def throw(request:Request,aid:int,body:Throw):return mutate(request,aid,body,"throw")
    @site.post("/api/practice/attempts/{aid}/batch")
    def batch(request:Request,aid:int,body:Batch):return mutate(request,aid,body,"batch")
    @site.post("/api/practice/attempts/{aid}/undo")
    def undo(request:Request,aid:int,body:Action):return mutate(request,aid,body,"undo")
    @site.post("/api/practice/attempts/{aid}/abandon")
    def abandon(request:Request,aid:int,body:Action):return mutate(request,aid,body,"abandon")
