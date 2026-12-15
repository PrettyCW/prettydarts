"""Opt-in social and ranking features. All posted scores are self-reported."""
import json
import time
from fractions import Fraction
from collections import deque
from typing import Literal
from fastapi import HTTPException, Query, Request
from pydantic import Field
from live import Model, encode
from analytics import load, iter_records, stream_report
from x01 import RULE_VERSION
from practice import CATALOG, VERSION as DRILL_VERSION, rank_value

MIGRATION=(
 "ALTER TABLE accounts ADD COLUMN leaderboard_opt_in INTEGER NOT NULL DEFAULT 0 CHECK(leaderboard_opt_in IN (0,1))",
 """CREATE TABLE friendships(lo INTEGER NOT NULL REFERENCES accounts(id),hi INTEGER NOT NULL REFERENCES accounts(id),
 requester INTEGER NOT NULL REFERENCES accounts(id),status TEXT NOT NULL CHECK(status IN ('pending','accepted')),
 created_at INTEGER NOT NULL,PRIMARY KEY(lo,hi),CHECK(lo<hi),CHECK(requester=lo OR requester=hi))""",
 """CREATE TABLE blocks(owner_id INTEGER NOT NULL REFERENCES accounts(id),target_id INTEGER NOT NULL REFERENCES accounts(id),
 created_at INTEGER NOT NULL,PRIMARY KEY(owner_id,target_id),CHECK(owner_id!=target_id))""",
 """CREATE TABLE reports(id INTEGER PRIMARY KEY,reporter_id INTEGER NOT NULL REFERENCES accounts(id),
 target_id INTEGER NOT NULL REFERENCES accounts(id),category TEXT NOT NULL,reason TEXT NOT NULL,
 created_at INTEGER NOT NULL,status TEXT NOT NULL DEFAULT 'open',CHECK(reporter_id!=target_id))""",
 "CREATE INDEX reports_reporter ON reports(reporter_id,created_at)",
 "CREATE INDEX accounts_discovery ON accounts(public_profile,leaderboard_opt_in,id)"
)
SOURCES=("live","manual_detail")
DIVISIONS=("Bronze","Silver","Gold","Platinum","Diamond","Master","Grandmaster","Elite","Legend")
class Privacy(Model):
    public_profile:bool
    leaderboard_opt_in:bool
class Social(Model):
    target:int=Field(ge=1)
    action:Literal["request","accept","remove","block","unblock"]
class Report(Model):
    target:int=Field(ge=1)
    category:Literal["profile","score","conduct"]
    reason:str=Field(min_length=1,max_length=500)

def identity(a):
    return dict(id=a["id"],username=a["username"],display_name=a["display_name"])

def eligible(records,scope):
    return [l for m in records if m["summary"] is None and (len(m["names"])>1)==(scope=="competitive")
            for l in m["legs"] if l["visits"] and all(v["dart_count"] is not None for v in l["visits"])]

def avg(legs):
    d=sum(v["dart_count"] for l in legs for v in l["visits"])
    p=sum(v["credited"] for l in legs for v in l["visits"])
    return Fraction(3*p,d) if d else None

def division(value,n):
    if n<50 or value is None:return "Provisional"
    return DIVISIONS[min(8,max(0,int(value//10)-2))]

def sample(records,scope,n=50):
    legs=eligible(records,scope)[-n:]
    a=avg(legs)
    # Checkout intent is only known when explicitly recorded; do not infer misses.
    visits=[v for l in legs for v in l["visits"]]
    known=[v for v in visits if v["checkout_attempts"] is not None]
    attempts=sum(v["checkout_attempts"] for v in known)
    finishes=sum(v["checkout"] for v in known)
    return dict(legs=len(legs),average=round(float(a),2) if a is not None else None,
                division=division(avg(legs[-50:]),min(50,len(legs))),ranked=len(legs)>=50,
                attempts=attempts,checkout_pct=round(100*finishes/attempts,2) if attempts else None),a,finishes

def achievements(c,owner):
    # Career counts across completed detailed games. Practice and summary-only excluded.
    matches=c.execute("SELECT count(*) FROM matches WHERE owner_id=? AND status='completed' AND source IN ('live','manual_detail')",(owner,)).fetchone()[0]
    darts=c.execute("""SELECT COALESCE(SUM(json_extract(v.result_json,'$.visit.dart_count')),0) FROM visits v JOIN matches m ON m.id=v.match_id
        WHERE m.owner_id=? AND m.status='completed' AND m.source IN ('live','manual_detail') AND v.player=0 AND v.undone_at IS NULL""",(owner,)).fetchone()[0]
    n180=n100=0;nine=checkout170=False
    avgs=[]
    for source in SOURCES:
        samples={"solo":deque(maxlen=50),"competitive":deque(maxlen=50)}
        for m in iter_records(c,owner,501,"straight","double",source,""):
            if m["summary"] is not None:continue
            sample=samples["competitive" if len(m["names"])>1 else "solo"]
            for l in m["legs"]:
                v=l["visits"]
                if v and all(x["dart_count"] is not None for x in v):
                    count=sum(x["dart_count"] for x in v);points=sum(x["credited"] for x in v)
                    sample.append((points,count))
                    nine=nine or (l["winner"]==0 and count==9)
                for x in v:
                    n180+=x["credited"]==180;n100+=x["credited"]>=100
                    checkout170=checkout170 or (x["checkout"] and x["before"]["remaining"]==170)
        for sample in samples.values():
            if len(sample)==50:
                d=sum(x[1] for x in sample)
                if d:avgs.append(Fraction(3*sum(x[0] for x in sample),d))
    entries=[("first_180","First 180",n180,1),("hundred_180","100 maximums",n180,100),
             ("nine_dart","Nine-dart 501",int(nine),1),("checkout_170","170 checkout",int(checkout170),1),
             ("thousand_tons","1,000 100+ visits",n100,1000),("career_matches","100 career matches",matches,100),
             ("career_darts","100,000 known darts",darts,100000)]
    best=max(avgs,default=Fraction(0))
    entries.extend((f"avg_{n}",f"{n} average over 50 legs",round(float(best),2),n) for n in range(50,101,10))
    return [dict(id=k,name=name,progress=progress,goal=goal,unlocked=(best>=goal if k.startswith("avg_") else progress>=goal))
            for k,name,progress,goal in entries]

def profile_report(c,owner,source,scope,dart_type,n):
    """Share only aggregate facts; no guest names, match IDs or raw observations."""
    def records():
        for m in iter_records(c,owner,501,"straight","double",source,"",dart_type=dart_type,rule_version=RULE_VERSION):
            if m["summary"] is None and (len(m["names"])>1)==(scope=="competitive"):
                yield m
    report=stream_report(records(),period="last",unit="leg",n=n)
    fields=("legs","visits","known_visits","known_darts","exact_darts","average",
            "checkout_pct","checkout_attempts","attempt_known_visits","checkout_count",
            "winning_legs","darts_per_win","leg_win_pct","competitive_legs","leg_wins")
    def compact(t):
        return {k:t[k] for k in fields}
    # Coarsen dates to UTC days and strip record identifiers. The plotted sample is
    # chronological per account, not evidence of shared match participation.
    trend=[dict(index=i+1,played_at=t["played_at"]//86400*86400,
                individual=t["average"],rolling=t["rolling"])
           for i,t in enumerate(report["trend"])]
    return dict(current=compact(report["current"]),previous=compact(report["previous"]),
                career=compact(report["lifetime"]),career_matches=report["lifetime"]["matches"],
                change=report["average_change"],trend=trend,
                records={k:v["value"] for k,v in report["records"].items()},
                window=n,rule_version=RULE_VERSION)

def rank(rows,reverse):
    rows.sort(key=lambda r:(-r["_value"] if reverse else r["_value"],r["id"]))
    last=None;position=0
    for i,r in enumerate(rows,1):
        value=r.pop("_value")
        if value!=last:position=i;last=value
        r["rank"]=position
    return rows

class RankingPage:
    """Exact global ranks via connection-local SQLite sort, bounded Python page."""
    def __init__(self,c):
        self.c=c
        c.create_collation("EXACT_RATIO",lambda a,b:(Fraction(a)>Fraction(b))-(Fraction(a)<Fraction(b)))
        c.execute("CREATE TEMP TABLE ranking_page(id INTEGER PRIMARY KEY,value TEXT NOT NULL,payload TEXT NOT NULL)")
    def add(self,row):
        value=row.pop("_value")
        self.c.execute("INSERT INTO ranking_page VALUES(?,?,?)",(row["id"],str(value),encode(row)))
    def result(self,page,reverse):
        order="DESC" if reverse else "ASC"
        total=self.c.execute("SELECT count(*) FROM ranking_page").fetchone()[0]
        items=[]
        for r in self.c.execute(f"""SELECT payload,rank() OVER (ORDER BY value COLLATE EXACT_RATIO {order}) position
                  FROM ranking_page ORDER BY value COLLATE EXACT_RATIO {order},id LIMIT 25 OFFSET ?""",((page-1)*25,)):
            items.append(dict(**json.loads(r["payload"]),rank=r["position"]))
        return items,total

def install(site,db,require,csrf_check):
    def check(request):
        a=require(request);csrf_check(request,request.headers.get("x-csrf-token",""),a);return a
    def blocked(c,a,b):
        return c.execute("SELECT 1 FROM blocks WHERE (owner_id=? AND target_id=?) OR (owner_id=? AND target_id=?)",(a,b,b,a)).fetchone() is not None
    def visible(c,a,b):
        row=c.execute("SELECT id,username,display_name,public_profile,leaderboard_opt_in FROM accounts WHERE id=?",(b,)).fetchone()
        if not row or a!=b and (not row["public_profile"] or blocked(c,a,b)):raise HTTPException(404,"Player not found")
        return row
    def visibility_sql(ranked=False):
        return """public_profile=1 """+("AND leaderboard_opt_in=1 " if ranked else "")+"""
          AND NOT EXISTS(SELECT 1 FROM blocks WHERE (owner_id=? AND target_id=accounts.id) OR (target_id=? AND owner_id=accounts.id))"""
    def candidates(c,a,extra,args):
        return c.execute("SELECT id,username,display_name FROM accounts WHERE "+visibility_sql(True)+extra+" ORDER BY id",(a,a,*args))

    @site.get("/api/community/privacy")
    def privacy(request:Request):
        a=require(request)
        return dict(public_profile=bool(a["public_profile"]),leaderboard_opt_in=bool(a["leaderboard_opt_in"]))
    @site.post("/api/community/privacy")
    def change_privacy(request:Request,body:Privacy):
        a=check(request)
        if body.leaderboard_opt_in and not body.public_profile:raise HTTPException(422,"Leaderboard participation requires a public profile")
        with db() as c:
            c.execute("UPDATE accounts SET public_profile=?,leaderboard_opt_in=? WHERE id=?",(body.public_profile,body.leaderboard_opt_in,a["id"]))
            if not body.public_profile:
                c.execute("DELETE FROM friendships WHERE status='pending' AND (lo=? OR hi=?)",(a["id"],a["id"]))
        return body.model_dump()

    @site.get("/api/community/players")
    def players(request:Request,q:str=Query("",max_length=50),page:int=Query(1,ge=1,le=100000)):
        a=require(request)
        with db() as c:
            c.execute("BEGIN")
            c.create_function("casefold",1,lambda s:s.casefold(),deterministic=True)
            where=visibility_sql()+" AND (instr(casefold(username),?)>0 OR instr(casefold(display_name),?)>0)"
            args=(a["id"],a["id"],q.casefold(),q.casefold())
            total=c.execute("SELECT count(*) FROM accounts WHERE "+where,args).fetchone()[0]
            rows=[identity(r) for r in c.execute("SELECT id,username,display_name FROM accounts WHERE "+where+" ORDER BY id LIMIT 25 OFFSET ?",args+((page-1)*25,))]
        return dict(items=rows,total=total,page=page)

    @site.get("/api/community/invite-target/{target}")
    def invite_target(request:Request,target:int):
        a=require(request)
        with db() as c:
            c.execute("BEGIN")
            if target==a["id"] or not c.execute("SELECT public_profile FROM accounts WHERE id=?",(a["id"],)).fetchone()[0]:
                raise HTTPException(409,"Enable your public profile before inviting another account")
            return identity(visible(c,a["id"],target))

    @site.get("/api/community/players/{target}")
    def profile(request:Request,target:int,source:Literal["live","manual_detail"]="live",scope:Literal["solo","competitive"]="competitive",
                dart_type:Literal["all","unspecified","bar","metal"]="all",n:int=50):
        if n not in (10,20,50):raise HTTPException(422,"Invalid profile window")
        a=require(request)
        with db() as c:
            c.execute("BEGIN");r=visible(c,a["id"],target)
            def division_sample(owner):
                records=list(iter_records(c,owner,501,"straight","double",source,"",
                    recent_eligible=50,scope=scope,dart_type=dart_type,rule_version=RULE_VERSION))
                return sample(list(reversed(records)),scope)[0]
            stats=division_sample(target)
            progression=profile_report(c,target,source,scope,dart_type,n)
            own_stats=own_progression=None
            if target!=a["id"]:
                own_stats=division_sample(a["id"])
                own_progression=profile_report(c,a["id"],source,scope,dart_type,n)
            return dict(**identity(r),source=source,scope=scope,dart_type=dart_type,
                        stats=stats,comparison=own_stats,progression=progression,
                        comparison_progression=own_progression,
                        head_to_head=None,head_to_head_reason="Use private Linked matches for mutually confirmed account-based head-to-head; historical guest names are not linked.",
                        verification="self_reported",
                        achievements=[x for x in achievements(c,target) if x["unlocked"]])
    @site.get("/api/community/achievements")
    def own_achievements(request:Request):
        a=require(request)
        with db() as c:
            c.execute("BEGIN");return achievements(c,a["id"])

    @site.get("/api/community/friends")
    def friends(request:Request):
        a=require(request);uid=a["id"]
        with db() as c:
            rows=c.execute("""SELECT a.id,a.username,a.display_name,a.public_profile,f.status,f.requester
                FROM friendships f JOIN accounts a ON a.id=CASE WHEN f.lo=? THEN f.hi ELSE f.lo END
                WHERE f.lo=? OR f.hi=? ORDER BY a.username""",(uid,uid,uid)).fetchall()
            blocks=c.execute("SELECT a.id,a.username,a.display_name FROM blocks b JOIN accounts a ON a.id=b.target_id WHERE b.owner_id=? ORDER BY a.username",(uid,)).fetchall()
            return dict(friends=[dict(**identity(r),public_profile=bool(r["public_profile"]),status=r["status"],incoming=r["requester"]!=uid) for r in rows],blocked=[identity(r) for r in blocks])

    @site.post("/api/community/friends")
    def social(request:Request,body:Social):
        a=check(request);uid=a["id"];target=body.target
        if uid==target:raise HTTPException(422,"Cannot act on yourself")
        lo,hi=sorted((uid,target));now=int(time.time())
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM friendships WHERE lo=? AND hi=?",(lo,hi)).fetchone()
            if body.action=="request":
                visible(c,uid,target)
                if not c.execute("SELECT public_profile FROM accounts WHERE id=?",(uid,)).fetchone()[0]:
                    raise HTTPException(409,"Enable your public profile to send a friend request")
                if row:return dict(status=row["status"])
                if c.execute("SELECT count(*) FROM friendships WHERE requester=? AND status='pending'",(uid,)).fetchone()[0]>=50:
                    raise HTTPException(429,"Too many pending requests")
                c.execute("INSERT INTO friendships VALUES(?,?,?,'pending',?)",(lo,hi,uid,now))
            elif body.action=="accept":
                if not row or row["requester"]==uid:raise HTTPException(409,"No incoming request")
                visible(c,uid,target)
                if not c.execute("SELECT public_profile FROM accounts WHERE id=?",(uid,)).fetchone()[0]:raise HTTPException(409,"Profile is private")
                c.execute("UPDATE friendships SET status='accepted' WHERE lo=? AND hi=?",(lo,hi))
            elif body.action=="remove":
                c.execute("DELETE FROM friendships WHERE lo=? AND hi=?",(lo,hi))
            elif body.action=="block":
                if not row and not c.execute("SELECT 1 FROM blocks WHERE owner_id=? AND target_id=?",(uid,target)).fetchone():visible(c,uid,target)
                c.execute("DELETE FROM friendships WHERE lo=? AND hi=?",(lo,hi))
                c.execute("INSERT OR IGNORE INTO blocks VALUES(?,?,?)",(uid,target,now))
            else:
                c.execute("DELETE FROM blocks WHERE owner_id=? AND target_id=?",(uid,target))
        return dict(status="ok")

    @site.post("/api/community/report",status_code=201)
    def report(request:Request,body:Report):
        a=check(request);uid=a["id"];reason=body.reason.strip()
        if not reason or body.target==uid:raise HTTPException(422,"Valid report required")
        with db() as c:
            c.execute("BEGIN IMMEDIATE");visible(c,uid,body.target)
            now=int(time.time())
            if c.execute("SELECT count(*) FROM reports WHERE reporter_id=? AND created_at>?",(uid,now-86400)).fetchone()[0]>=5:
                raise HTTPException(429,"Daily report limit reached")
            c.execute("INSERT INTO reports(reporter_id,target_id,category,reason,created_at) VALUES(?,?,?,?,?)",(uid,body.target,body.category,reason,now))
        return dict(status="submitted")

    @site.get("/api/community/leaderboard")
    def leaderboard(request:Request,source:Literal["live","manual_detail"]="live",scope:Literal["solo","competitive"]="competitive",
                    n:int=50,metric:Literal["average","checkout"]="average",page:int=Query(1,ge=1,le=100000)):
        a=require(request)
        if n not in (50,100,250):raise HTTPException(422,"Ranked windows require 50, 100 or 250 legs")
        with db() as c:
            c.execute("PRAGMA temp_store=FILE");c.execute("BEGIN")
            ranked=RankingPage(c)
            for r in candidates(c,a["id"]," AND EXISTS(SELECT 1 FROM matches WHERE owner_id=accounts.id AND game_mode='501' AND status='completed' AND source=? AND rule_version=?)",(source,RULE_VERSION)):
                records=list(iter_records(c,r["id"],501,"straight","double",source,"",recent_eligible=n,scope=scope,rule_version=RULE_VERSION))
                s,value,hits=sample(reversed(records),scope,n)
                if not s["ranked"]:continue
                if metric=="checkout":
                    if s["attempts"]<100:continue
                    value=Fraction(hits,s["attempts"])
                ranked.add(dict(**identity(r),**s,_value=value))
            rows,total=ranked.result(page,True)
        return dict(items=rows,total=total,page=page,source=source,scope=scope,n=n,metric=metric,verification="self_reported")

    @site.get("/api/community/practice")
    def practice_board(request:Request,drill:str="P03",attempt:int|None=None,dart_type:Literal["all","unspecified","bar","metal"]="all",page:int=Query(1,ge=1,le=100000)):
        a=require(request)
        with db() as c:
            c.execute("PRAGMA temp_store=FILE");c.execute("BEGIN")
            ranked=RankingPage(c)
            if attempt is not None:
                r=c.execute("SELECT drill,config_json,version,dart_type FROM practice_attempts WHERE owner_id=? AND id=?",(a["id"],attempt)).fetchone()
                if not r:raise HTTPException(404,"Practice attempt not found")
                drill,config,version=r["drill"],r["config_json"],r["version"]
                dart_type=r["dart_type"]
            else:
                from practice import Create,configuration
                if drill not in CATALOG or drill=="CUSTOM":raise HTTPException(422,"Choose a standard drill or your saved configuration")
                config=encode(configuration(Create(key="default-config-key",drill=drill)));version=DRILL_VERSION
            if version!=DRILL_VERSION or drill not in CATALOG:raise HTTPException(422,"Unsupported practice version")
            conf=json.loads(config);direction="max";label=""
            for r in candidates(c,a["id"],""" AND EXISTS(SELECT 1 FROM practice_attempts WHERE owner_id=accounts.id
                  AND drill=? AND version=? AND config_json=? AND status='completed' AND (?='all' OR dart_type=?))""",(drill,version,config,dart_type,dart_type)):
                best=None;count=0
                for p in c.execute("""SELECT state_json FROM practice_attempts WHERE owner_id=? AND drill=? AND version=?
                   AND config_json=? AND (?='all' OR dart_type=?) AND status='completed'""",(r["id"],drill,version,config,dart_type,dart_type)):
                    s=json.loads(p["state_json"])
                    value,direction,label=rank_value(drill,conf,s)
                    count+=1
                    if best is None or (value<best if direction=="min" else value>best):best=value
                if best is not None:ranked.add(dict(**identity(r),value=best,attempts=count,_value=best))
            rows,total=ranked.result(page,direction=="max")
        return dict(items=rows,total=total,page=page,drill=drill,dart_type=dart_type,config=conf,version=version,label=label,direction=direction,verification="self_reported")
