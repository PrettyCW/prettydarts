"""Versioned non-X01 local match rules and persistence."""
import json
import time
from collections import deque
from typing import Literal
from fastapi import HTTPException, Query, Request
from pydantic import Field
from live import Model, Action, encode, digest
from x01 import SEGMENTS, base, RuleError, achievable_scores, integer

GAMES={"cricket":"Cricket","cutthroat":"Cutthroat Cricket","count_up":"Count Up","clock":"Around the Clock"}
TARGETS=["15","16","17","18","19","20","BULL"]
VERSION=1

class Create(Model):
    dart_type:Literal["unspecified","bar","metal"]="unspecified"
    key:str=Field(min_length=16,max_length=100)
    game:Literal["cricket","cutthroat","count_up","clock"]
    guests:list[str]=Field(default_factory=list,max_length=15)
    starting_player:int=0
    rounds:int|None=Field(default=None,ge=1,le=99)
    ring:Literal["any","S","D","T"]|None=None

class Input(Action):
    player:int
    mode:Literal["dart","total"]
    darts:list[str]|None=Field(default=None,max_length=3)
    total:int|None=None

def rules_for(body,players):
    integer(players,1,16,"players")
    integer(body.starting_player,0,players-1,"starter")
    if body.game=="cutthroat" and players<2:
        raise RuleError("Cutthroat requires at least two players")
    if body.rounds is not None and body.game!="count_up":raise RuleError("Round limit is for Count Up only")
    if body.ring is not None and body.game!="clock":raise RuleError("Ring is for Around the Clock only")
    return dict(game=body.game,players=players,starting_player=body.starting_player,
                rounds=(body.rounds or 10) if body.game=="count_up" else None,
                ring=(body.ring or "any") if body.game=="clock" else None)

def initial(rules):
    p=rules["players"]
    return dict(rules=rules,active=rules["starting_player"],winners=[],done=False,
                players=[dict(score=0,marks=[0]*7,progress=0,darts=0,visits=0,exact_darts=0,
                              raw_points=0,marks_hit=0,marks_effective=0,target_hits=0,penalties_given=0) for _ in range(p)])

def cricket_hit(d):
    if d in ("25","BULL"):return 6,1 if d=="25" else 2
    if d=="MISS":return None,0
    d=base(d)
    n=int(d[1:])
    return (n-15,{"S":1,"D":2,"T":3}[d[0]]) if n>=15 else (None,0)

def clock_hit(d,progress,ring):
    d=base(d)
    return d not in ("MISS","25","BULL") and int(d[1:])==progress+1 and (ring=="any" or d[0]==ring)

def eligible(state):
    g=state["rules"]["game"];ps=state["players"]
    if g in ("cricket","cutthroat"):
        best=(min if g=="cutthroat" else max)(p["score"] for p in ps)
        return [i for i,p in enumerate(ps) if all(x==3 for x in p["marks"]) and p["score"]==best]
    if g=="clock":return [i for i,p in enumerate(ps) if p["progress"]==20]
    if all(p["visits"]>=state["rules"]["rounds"] for p in ps):
        best=max(p["score"] for p in ps)
        return [i for i,p in enumerate(ps) if p["score"]==best]
    return []

def apply(state,player,mode,darts=None,total=None):
    r=state["rules"];g=r["game"]
    if state["done"]:raise RuleError("Match already completed")
    integer(player,0,r["players"]-1,"player")
    if player!=state["active"]:raise RuleError("Not this player's turn")
    s=json.loads(encode(state));p=s["players"][player]
    before=json.loads(encode(p));before_scores=[x["score"] for x in s["players"]]
    targets=[];hits=[];raw=0
    if mode=="total":
        if g!="count_up" or darts is not None or type(total) is not int or total not in achievable_scores(3):
            raise RuleError("Only Count Up accepts a legal three-dart visit total")
        count=3;raw=total;p["score"]+=total
    elif mode=="dart":
        if total is not None or darts is None or not 1<=len(darts)<=3 or any(d not in SEGMENTS for d in darts):
            raise RuleError("Enter one to three valid darts")
        count=len(darts)
        for d in darts:
            if s["done"]:raise RuleError("Cannot throw after the game is won")
            raw+=SEGMENTS[d];p["exact_darts"]+=1
            if g=="count_up":p["score"]+=SEGMENTS[d]
            elif g=="clock":
                targets.append(r["ring"]+str(p["progress"]+1))
                h=clock_hit(d,p["progress"],r["ring"]);hits.append(h)
                if h:p["progress"]+=1;p["target_hits"]+=1
            else:
                idx,marks=cricket_hit(d)
                if marks:
                    p["marks_hit"]+=marks
                    close=min(3-p["marks"][idx],marks)
                    p["marks"][idx]+=close
                    extra=marks-close
                    opponents=[q for i,q in enumerate(s["players"]) if i!=player and q["marks"][idx]<3]
                    value=25 if idx==6 else int(TARGETS[idx])
                    p["marks_effective"]+=close+(extra if opponents else 0)
                    if extra and opponents:
                        if g=="cricket":p["score"]+=extra*value
                        else:
                            for q in opponents:q["score"]+=extra*value
                            p["penalties_given"]+=extra*value*len(opponents)
            if g!="count_up":
                s["winners"]=eligible(s);s["done"]=bool(s["winners"])
        if count!=3 and not s["done"]:raise RuleError("A normal visit requires three darts")
    else:raise RuleError("Invalid input mode")
    p["darts"]+=count;p["raw_points"]+=raw;p["visits"]+=1
    if g=="count_up":
        s["winners"]=eligible(s);s["done"]=bool(s["winners"])
    if not s["done"]:s["active"]=(player+1)%r["players"]
    obs=dict(source=mode,darts=darts if mode=="dart" else None,dart_count=count,raw_score=raw,
             credited=raw if g=="count_up" else None,bust=None,checkout=None,checkout_attempts=None,
             before=before,after=json.loads(encode(p)),score_changes=[x["score"]-v for x,v in zip(s["players"],before_scores)],
             targets=targets or None,target_hits=hits or None,game=g)
    return s,dict(player=player,visit=obs,winners=s["winners"])

def replay(rules,inputs):
    state=initial(rules);rows=[]
    for i,v in enumerate(inputs):
        try:
            if any(getattr(v,k) is not None for k in ("dart_count","finishing_segment","opening_double","raw_score","checkout_attempts")) or v.bust or v.checkout:
                raise RuleError("X01-only details cannot be applied to this mode")
            after,result=apply(state,v.player,v.mode,v.darts,v.total)
        except RuleError as e:raise HTTPException(422,f"Visit {i+1}: {e}")
        rows.append(dict(player=v.player,leg=0,set_number=0,before=state,input=v.model_dump(exclude={"player"}),result=result))
        state=after
    return state,rows

def ratio(n,d,m=1):
    return round(n*m/d,2) if d else None

class ModeTotals:
    """Sufficient integer facts; no full career-state collection."""
    def __init__(self):
        self.g=None;self.count=self.comp=self.wins=self.draws=0
        self.darts=self.visits=self.exact=self.points=self.effective=self.raw=self.penalties=self.hits=0
        self.best_score=self.best_clock=None
    def add(self,s):
        self.g=s["rules"]["game"];p=s["players"][0];self.count+=1
        if s["rules"]["players"]>1:
            self.comp+=1;self.wins+=int(s["winners"]==[0]);self.draws+=int(0 in s["winners"] and len(s["winners"])>1)
        self.darts+=p["darts"];self.visits+=p["visits"];self.exact+=p["exact_darts"]
        if self.g!="clock":self.points+=p["score"]
        if self.g=="count_up":self.best_score=p["score"] if self.best_score is None else max(self.best_score,p["score"])
        if self.g in ("cricket","cutthroat"):self.effective+=p["marks_effective"];self.raw+=p["marks_hit"]
        if self.g=="cutthroat":self.penalties+=p["penalties_given"]
        if self.g=="clock":
            self.hits+=p["target_hits"]
            if 0 in s["winners"]:self.best_clock=p["darts"] if self.best_clock is None else min(self.best_clock,p["darts"])
    def result(self):
        g=self.g
        return dict(matches=self.count,competitive_matches=self.comp,wins=self.wins,draws=self.draws,losses=self.comp-self.wins-self.draws,
            win_pct=ratio(self.wins,self.comp,100),darts=self.darts,visits=self.visits,exact_darts=self.exact,
            average=ratio(self.points,self.darts,3) if g=="count_up" else None,best_score=self.best_score,
            marks_per_round=ratio(self.effective,self.darts,3) if g in ("cricket","cutthroat") else None,
            raw_marks_per_round=ratio(self.raw,self.darts,3) if g in ("cricket","cutthroat") else None,
            marks_per_dart=ratio(self.effective,self.darts,1) if g in ("cricket","cutthroat") else None,
            raw_marks_per_dart=ratio(self.raw,self.darts,1) if g in ("cricket","cutthroat") else None,
            points=self.points if g!="clock" else None,penalties_given=self.penalties if g=="cutthroat" else None,
            target_pct=ratio(self.hits,self.darts,100) if g=="clock" else None,best_clock_darts=self.best_clock)

def aggregate(states):
    totals=ModeTotals()
    for s in states:totals.add(s)
    return totals.result()

def stream_game_stats(rows,game,rounds,ring,n):
    lifetime=ModeTotals();recent=deque(maxlen=2*n)
    for row in rows:
        s=json.loads(row["state_json"])
        if game=="count_up" and s["rules"]["rounds"]!=rounds or game=="clock" and s["rules"]["ring"]!=ring:continue
        lifetime.add(s);recent.append(s)
    items=list(recent)
    return dict(current=aggregate(items[-n:]),previous=aggregate(items[-2*n:-n]),lifetime=lifetime.result())

def install(site,db,require,csrf_check):
    def check(request):
        a=require(request);csrf_check(request,request.headers.get("x-csrf-token",""),a);return a
    def own(c,owner,mid):
        row=c.execute("SELECT * FROM matches WHERE owner_id=? AND id=?",(owner,mid)).fetchone()
        if not row or row["game_mode"] not in GAMES:raise HTTPException(404,"Game not found")
        return row
    def snap(c,row):
        s=json.loads(row["state_json"])
        recent=[dict(id=v["id"],player=v["player"],**json.loads(v["result_json"])["visit"]) for v in c.execute("SELECT * FROM (SELECT * FROM visits WHERE match_id=? AND undone_at IS NULL ORDER BY id DESC LIMIT 12) ORDER BY id",(row["id"],))]
        return dict(id=row["id"],dart_type=row["dart_type"],game=row["game_mode"],name=GAMES[row["game_mode"]],names=json.loads(row["names_json"]),status=row["status"],
                    revision=row["revision"],version=row["rule_version"],state=s,recent=recent)
    @site.get("/api/games")
    def listing(request:Request,status:Literal["active","completed","abandoned"]|None=None,page:int=Query(1,ge=1,le=1000000)):
        a=require(request)
        with db() as c:
            args=[a["id"],*GAMES]
            where="owner_id=? AND game_mode IN (?,?,?,?)"
            if status is not None:where+=" AND status=?";args.append(status)
            total=c.execute("SELECT count(*) FROM matches WHERE "+where,args).fetchone()[0]
            rows=c.execute("SELECT * FROM matches WHERE "+where+" ORDER BY status='active' DESC,updated_at DESC,id DESC LIMIT 25 OFFSET ?",[*args,(page-1)*25]).fetchall()
            return dict(total=total,page=page,items=[dict(id=r["id"],dart_type=r["dart_type"],game=r["game_mode"],name=GAMES[r["game_mode"]],names=json.loads(r["names_json"]),status=r["status"]) for r in rows])
    @site.post("/api/games",status_code=201)
    def create(request:Request,body:Create):
        a=check(request);names=[a["display_name"]]+[x.strip() for x in body.guests]
        if any(not n or len(n)>50 for n in names):raise HTTPException(422,"Invalid player name")
        try:r=rules_for(body,len(names))
        except RuleError as e:raise HTTPException(422,str(e))
        h=digest(body.model_dump(exclude={"dart_type"} if body.dart_type=="unspecified" else set()))
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            old=c.execute("SELECT * FROM matches WHERE owner_id=? AND create_key=?",(a["id"],body.key)).fetchone()
            if old:
                if old["create_hash"]!=h or old["game_mode"] not in GAMES:raise HTTPException(409,"Creation key reused")
                return snap(c,old)
            now=int(time.time())
            mid=c.execute("""INSERT INTO matches(owner_id,game_mode,rule_version,created_at,updated_at,played_at,state_json,names_json,status,create_key,create_hash,dart_type)
              VALUES(?,?,?,?,?,?,?,?,'active',?,?,?)""",(a["id"],body.game,VERSION,now,now,now,encode(initial(r)),encode(names),body.key,h,body.dart_type)).lastrowid
            return snap(c,own(c,a["id"],mid))
    @site.get("/api/games/{mid}")
    def get(request:Request,mid:int):
        a=require(request)
        with db() as c:
            c.execute("BEGIN");return snap(c,own(c,a["id"],mid))
    def mutate(request,mid,body,kind):
        a=check(request);h=digest(dict(kind=kind,body=body.model_dump()))
        with db() as c:
            c.execute("BEGIN IMMEDIATE");row=own(c,a["id"],mid)
            old=c.execute("SELECT * FROM match_actions WHERE match_id=? AND action_key=?",(mid,body.key)).fetchone()
            if old:
                if old["request_hash"]!=h:raise HTTPException(409,"Action key reused")
                return snap(c,row)
            if row["revision"]!=body.revision:raise HTTPException(409,"Game changed; reload")
            if row["status"]!="active":raise HTTPException(409,"Game is not active")
            state=json.loads(row["state_json"]);rev=row["revision"]+1;now=int(time.time());status="active"
            if kind=="score":
                try:after,result=apply(state,body.player,body.mode,body.darts,body.total)
                except RuleError as e:raise HTTPException(422,str(e))
                payload=body.model_dump(exclude={"key","revision","player"})
                c.execute("""INSERT INTO visits(match_id,revision,player,leg,set_number,before_json,input_json,result_json,created_at)
                    VALUES(?,?,?,0,0,?,?,?,?)""",(mid,rev,body.player,encode(state),encode(payload),encode(result),now))
                state=after
                if state["done"]:status="completed"
            elif kind=="undo":
                last=c.execute("SELECT * FROM visits WHERE match_id=? AND undone_at IS NULL ORDER BY id DESC LIMIT 1",(mid,)).fetchone()
                if not last:raise HTTPException(409,"No visit to undo")
                state=json.loads(last["before_json"]);c.execute("UPDATE visits SET undone_at=? WHERE id=?",(now,last["id"]))
            else:status="abandoned"
            c.execute("UPDATE matches SET state_json=?,revision=?,status=?,updated_at=? WHERE id=?",(encode(state),rev,status,now,mid))
            c.execute("INSERT INTO match_actions VALUES(?,?,?,?,NULL)",(mid,body.key,h,rev))
            return snap(c,own(c,a["id"],mid))
    @site.post("/api/games/{mid}/visits")
    def score(request:Request,mid:int,body:Input):return mutate(request,mid,body,"score")
    @site.post("/api/games/{mid}/undo")
    def undo(request:Request,mid:int,body:Action):return mutate(request,mid,body,"undo")
    @site.post("/api/games/{mid}/abandon")
    def abandon(request:Request,mid:int,body:Action):return mutate(request,mid,body,"abandon")
    @site.get("/api/game-stats")
    def stats(request:Request,game:Literal["cricket","cutthroat","count_up","clock"]="cricket",
              rounds:int=Query(10,ge=1,le=99),ring:Literal["any","S","D","T"]="any",n:int=20,dart_type:Literal["all","unspecified","bar","metal"]="all"):
        a=require(request)
        if n not in (5,10,20,50,100,250):raise HTTPException(422,"Invalid window")
        with db() as c:
            rows=c.execute("SELECT id,coalesce(played_at,created_at) played_at,state_json FROM matches WHERE owner_id=? AND game_mode=? AND status='completed' AND rule_version=? AND (?='all' OR dart_type=?) ORDER BY coalesce(played_at,created_at),id",(a["id"],game,VERSION,dart_type,dart_type))
            rows=rows.fetchall()
            result=stream_game_stats(rows,game,rounds,ring,n)
            key="target_pct" if game=="clock" else "marks_per_round"
            trend=[]
            for row in rows[-50:] if game!="count_up" else []:
                one=stream_game_stats([row],game,rounds,ring,n)["lifetime"]
                if one["matches"]:trend.append(dict(id=row["id"],played_at=row["played_at"],individual=one[key]))
            for i,p in enumerate(trend):
                seen=[x["individual"] for x in trend[max(0,i-9):i+1] if x["individual"] is not None]
                p["rolling"]=round(sum(seen)/len(seen),2) if seen else None
            result["trend"]=trend
        return dict(game=game,dart_type=dart_type,version=VERSION,rounds=rounds if game=="count_up" else None,ring=ring if game=="clock" else None,**result)
