"""Persistent X01 scoring API; all score mutations are server validated."""
import json
import hashlib
import time
from dataclasses import asdict
from typing import Literal
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from x01 import Rules, MatchRules, MatchState, LegState, RuleError, checkout_routes, play_darts, play_total, start_match

import linked

MIGRATION=(
 "ALTER TABLE matches ADD COLUMN state_json TEXT",
 "ALTER TABLE matches ADD COLUMN names_json TEXT",
 "ALTER TABLE matches ADD COLUMN status TEXT NOT NULL DEFAULT 'legacy'",
 "ALTER TABLE matches ADD COLUMN revision INTEGER NOT NULL DEFAULT 0",
 "ALTER TABLE matches ADD COLUMN updated_at INTEGER",
 "ALTER TABLE matches ADD COLUMN create_key TEXT",
 "ALTER TABLE matches ADD COLUMN create_hash TEXT",
 "CREATE UNIQUE INDEX match_create_key ON matches(owner_id,create_key)",
 """CREATE TABLE visits(id INTEGER PRIMARY KEY,match_id INTEGER NOT NULL REFERENCES matches(id),
 revision INTEGER NOT NULL,player INTEGER NOT NULL,leg INTEGER NOT NULL,set_number INTEGER NOT NULL,
 before_json TEXT NOT NULL,input_json TEXT NOT NULL,result_json TEXT NOT NULL,created_at INTEGER NOT NULL,
 undone_at INTEGER,UNIQUE(match_id,revision))""",
 "CREATE INDEX visit_active ON visits(match_id,undone_at,id)",
 """CREATE TABLE match_actions(match_id INTEGER NOT NULL REFERENCES matches(id),action_key TEXT NOT NULL,
 request_hash TEXT NOT NULL,revision INTEGER NOT NULL,draft_json TEXT,PRIMARY KEY(match_id,action_key))"""
)
def encode(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"))

def digest(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()

class Model(BaseModel):
    model_config=ConfigDict(strict=True,extra="forbid")

class NewMatch(Model):
    dart_type:Literal["unspecified","bar","metal"]="unspecified"
    key:str=Field(min_length=16,max_length=100)
    start:int=501
    in_rule:Literal["straight","double"]="straight"
    out_rule:Literal["straight","double","master"]="double"
    guests:list[str]=Field(default_factory=list,max_length=15)
    legs:int=1
    legs_format:Literal["first_to","best_of"]="first_to"
    sets:int|None=None
    sets_format:Literal["first_to","best_of"]="first_to"
    starting_player:int=0

class LinkedNewMatch(NewMatch):
    opponent_id:int|None=Field(default=None,ge=1)

class Action(Model):
    key:str=Field(min_length=16,max_length=100)
    revision:int=Field(ge=0)

class Score(Action):
    player:int
    mode:Literal["dart","total"]
    darts:list[str]|None=Field(default=None,max_length=3)
    total:int|None=None
    dart_count:int|None=None
    bust:bool=False
    checkout:bool=False
    finishing_segment:str|None=None
    opening_double:str|None=None
    raw_score:int|None=None
    checkout_attempts:int|None=None

def state_from(raw):
    d=json.loads(raw)
    rules=d.pop("rules")
    d["rules"]=MatchRules(x01=Rules(**rules.pop("x01")),**rules)
    d["states"]=tuple(LegState(**s) for s in d["states"])
    for k in ("leg_wins","set_leg_wins","set_wins"):d[k]=tuple(d[k])
    return MatchState(**d)

def install(site,db,require,csrf_check):
    def own(c,a,mid):
        row=c.execute("SELECT * FROM matches WHERE owner_id=? AND id=?",(a,mid)).fetchone()
        if row is None:raise HTTPException(404,"Match not found")
        return row

    def check(request):
        a=require(request)
        csrf_check(request,request.headers.get("x-csrf-token",""),a)
        return a

    def snapshot(c,row,compact=False):
        if not row["game_mode"].isdigit():raise HTTPException(404,"X01 match not found")
        if not row["state_json"]:return {"id":row["id"],"status":row["status"]}
        if row["source"]=="manual_summary":raise HTTPException(409,"Summary is available in History")
        state=state_from(row["state_json"])
        names=json.loads(row["names_json"])
        totals=[dict(points=0,darts=0,unknown_visits=0,leg_points=0,leg_darts=0,leg_unknown=0) for _ in names]
        recent=[]
        leg=state.completed_legs-(state.winner is not None)
        # Aggregate authoritative ledger in SQLite instead of decoding every visit.
        for v in c.execute("""SELECT player,
            SUM(CASE WHEN count IS NOT NULL THEN credited ELSE 0 END) points,
            SUM(COALESCE(count,0)) darts,SUM(count IS NULL) unknown_visits,
            SUM(CASE WHEN leg=? AND count IS NOT NULL THEN credited ELSE 0 END) leg_points,
            SUM(CASE WHEN leg=? THEN COALESCE(count,0) ELSE 0 END) leg_darts,
            SUM(leg=? AND count IS NULL) leg_unknown
            FROM (SELECT player,leg,json_extract(result_json,'$.visit.dart_count') count,
                  json_extract(result_json,'$.visit.credited') credited FROM visits
                  WHERE match_id=? AND undone_at IS NULL) GROUP BY player""",(leg,leg,leg,row["id"])):
            totals[v["player"]].update({k:v[k] for k in totals[v["player"]]})
        for v in c.execute("""SELECT id,player,leg,result_json FROM
              (SELECT id,player,leg,result_json FROM visits WHERE match_id=? AND undone_at IS NULL ORDER BY id DESC LIMIT 12) ORDER BY id""",(row["id"],)):
            recent.append(dict(id=v["id"],player=v["player"],leg=v["leg"],**json.loads(v["result_json"])["visit"]))
        if compact:
            recent=[{k:v[k] for k in ("id","player","leg","darts","dart_count","credited","bust","after")} for v in recent]
        for t in totals:
            t["average"]=round(3*t["points"]/t["darts"],2) if t["darts"] else None
            t["leg_average"]=round(3*t["leg_points"]/t["leg_darts"],2) if t["leg_darts"] else None
        routes=checkout_routes(state.rules.x01,state.states[state.active],limit=3) if row["status"]=="active" else ()
        link=c.execute("SELECT * FROM linked_matches WHERE match_id=?",(row["id"],)).fetchone()
        return dict(linked=linked.state(link,row) if link else None,id=row["id"],dart_type=row["dart_type"],status=row["status"],revision=row["revision"],names=names,
                    state=asdict(state),stats=totals,recent=recent,checkout_routes=routes,rule_version=row["rule_version"])

    @site.get("/api/matches")
    def listing(request:Request):
        a=require(request)
        with db() as c:
            rows=c.execute("""SELECT id,game_mode,status,revision,updated_at,names_json,dart_type FROM matches
            WHERE owner_id=? AND source='live' AND game_mode GLOB '[0-9]*' AND status IN ('active','completed','abandoned')
            ORDER BY status='active' DESC,updated_at DESC,id DESC LIMIT 100""",(a["id"],)).fetchall()
            return [dict(id=r["id"],dart_type=r["dart_type"],game_mode=r["game_mode"],status=r["status"],revision=r["revision"],
                         updated_at=r["updated_at"],names=json.loads(r["names_json"])) for r in rows]

    @site.post("/api/matches",status_code=201)
    def create(request:Request,body:LinkedNewMatch):
        a=check(request)
        names=[a["display_name"]]+[n.strip() for n in body.guests]
        if body.opponent_id is not None:
            if body.opponent_id==a["id"] or body.guests:raise HTTPException(422,"Choose one other account, no local guests")
            names.append("Invited player")
        if any(not n or len(n)>50 for n in names):raise HTTPException(422,"Names must contain 1–50 characters")
        try:
            rules=MatchRules(Rules(body.start,body.in_rule,body.out_rule),len(names),body.legs,
                 body.legs_format,body.sets,body.sets_format,body.starting_player)
        except RuleError as e:raise HTTPException(422,str(e))
        h=digest(body.model_dump(exclude=({"dart_type"} if body.dart_type=="unspecified" else set())|({"opponent_id"} if body.opponent_id is None else set())))
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM matches WHERE owner_id=? AND create_key=?",(a["id"],body.key)).fetchone()
            if row:
                if row["create_hash"]!=h:raise HTTPException(409,"Creation key reused")
                return snapshot(c,row,request.headers.get('x-prettydarts-compact')=='1')
            if body.opponent_id is not None:
                opponent=c.execute("SELECT display_name,public_profile FROM accounts WHERE id=?",(body.opponent_id,)).fetchone()
                if not opponent or not opponent["public_profile"] or not a["public_profile"] or linked.blocked(c,a["id"],body.opponent_id):raise HTTPException(404,"Available public player not found")
                if c.execute("SELECT count(*) FROM linked_matches WHERE host_id=? AND consent='pending'",(a["id"],)).fetchone()[0]>=50:raise HTTPException(429,"Too many pending invitations")
                names[1]=opponent["display_name"]
            now=int(time.time())
            mid=c.execute("""INSERT INTO matches(owner_id,game_mode,created_at,state_json,names_json,status,updated_at,create_key,create_hash,dart_type)
                VALUES(?,?,?,?,?,'active',?,?,?,?)""",(a["id"],str(body.start),now,encode(asdict(start_match(rules))),encode(names),now,body.key,h,body.dart_type)).lastrowid
            if body.opponent_id is not None:
                c.execute("INSERT INTO linked_matches(match_id,host_id,guest_id,consent) VALUES(?,?,?,'pending')",(mid,a["id"],body.opponent_id))
                c.execute("INSERT INTO linked_events VALUES(?,0,?,'invite',0,?)",(mid,a["id"],now))
            return snapshot(c,own(c,a["id"],mid),request.headers.get("x-prettydarts-compact")=="1")

    @site.get("/api/matches/{mid}")
    def get(request:Request,mid:int):
        a=require(request)
        with db() as c:return snapshot(c,own(c,a["id"],mid),request.headers.get("x-prettydarts-compact")=="1")

    def mutate(request,mid,body,kind):
        a=check(request)
        h=digest(dict(kind=kind,body=body.model_dump()))
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            row=own(c,a["id"],mid)
            prior=c.execute("SELECT * FROM match_actions WHERE match_id=? AND action_key=?",(mid,body.key)).fetchone()
            if prior:
                if prior["request_hash"]!=h:raise HTTPException(409,"Action key reused")
                response=snapshot(c,row,request.headers.get('x-prettydarts-compact')=='1')
                if prior["draft_json"] and prior["revision"]==row["revision"]:response["reopened"]=json.loads(prior["draft_json"])
                return response
            if row["revision"]!=body.revision:raise HTTPException(409,"Match changed; reload")
            if not row["game_mode"].isdigit():raise HTTPException(404,"X01 match not found")
            if row["source"]!="live" or row["status"]!="active":raise HTTPException(409,"Match is not active")
            link=c.execute("SELECT * FROM linked_matches WHERE match_id=?",(mid,)).fetchone()
            if link and kind!="abandon" and (link["consent"]!="accepted" or linked.blocked(c,link["host_id"],link["guest_id"])):raise HTTPException(409,"Invitation not accepted or connection blocked")
            if link and kind=="abandon" and link["consent"]=="pending":
                c.execute("UPDATE linked_matches SET consent='declined' WHERE match_id=?",(mid,))
                linked.event(c,link,a["id"],"cancel",row["revision"]+1)
            state=state_from(row["state_json"])
            rev=row["revision"]+1
            now=int(time.time())
            status="active"
            draft=None
            if kind=="score":
                payload=body.model_dump(exclude={"key","revision","player"})
                try:
                    if body.mode=="dart":
                        if body.darts is None or any(x is not None for x in (body.total,body.dart_count,body.finishing_segment,body.opening_double,body.raw_score)) or body.bust or body.checkout:
                            raise RuleError("Individual entry accepts darts and optional attempts only")
                        turn=play_darts(state,body.player,body.darts,checkout_attempts=body.checkout_attempts)
                    else:
                        if body.darts is not None:raise RuleError("Total entry cannot include observed segments")
                        turn=play_total(state,body.player,body.total,dart_count=body.dart_count,bust=body.bust,checkout=body.checkout,
                            finishing_segment=body.finishing_segment,opening_double=body.opening_double,raw_score=body.raw_score,
                            checkout_attempts=body.checkout_attempts)
                except RuleError as e:raise HTTPException(422,str(e))
                result=asdict(turn)
                result.pop("state")
                c.execute("""INSERT INTO visits(match_id,revision,player,leg,set_number,before_json,input_json,result_json,created_at)
                    VALUES(?,?,?,?,?,?,?,?,?)""",(mid,rev,body.player,state.completed_legs,sum(state.set_wins),row["state_json"],encode(payload),encode(result),now))
                state=turn.state
                if state.winner is not None:status="completed"
            elif kind=="undo":
                last=c.execute("SELECT * FROM visits WHERE match_id=? AND undone_at IS NULL ORDER BY id DESC LIMIT 1",(mid,)).fetchone()
                if last is None:raise HTTPException(409,"No visit to undo")
                state=state_from(last["before_json"])
                draft=json.loads(last["input_json"])
                c.execute("UPDATE visits SET undone_at=? WHERE id=?",(now,last["id"]))
            else:status="abandoned"
            c.execute("UPDATE matches SET state_json=?,revision=?,status=?,updated_at=? WHERE id=?",(encode(asdict(state)),rev,status,now,mid))
            c.execute("INSERT INTO match_actions VALUES(?,?,?,?,?)",(mid,body.key,h,rev,encode(draft) if draft else None))
            response=snapshot(c,own(c,a["id"],mid),request.headers.get("x-prettydarts-compact")=="1")
            if draft is not None:response["reopened"]=draft
            return response

    @site.post("/api/matches/{mid}/visits")
    def score(request:Request,mid:int,body:Score):return mutate(request,mid,body,"score")

    @site.post("/api/matches/{mid}/undo")
    def undo(request:Request,mid:int,body:Action):return mutate(request,mid,body,"undo")

    @site.post("/api/matches/{mid}/abandon")
    def abandon(request:Request,mid:int,body:Action):return mutate(request,mid,body,"abandon")
