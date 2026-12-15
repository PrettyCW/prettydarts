"""Account-owned history, historical records, correction ledger and exports."""
import csv
import io
import json
import time
from dataclasses import asdict
from typing import Literal
from fastapi import HTTPException, Request, Query
from fastapi.responses import Response
from pydantic import Field
from live import Model, NewMatch, Score, Action, encode, digest, state_from
from x01 import Rules, MatchRules, RuleError, start_match, play_darts, play_total
from modes import GAMES, replay as replay_mode

import linked

MIGRATION=(
 "ALTER TABLE matches ADD COLUMN source TEXT NOT NULL DEFAULT 'live'",
 "ALTER TABLE matches ADD COLUMN played_at INTEGER",
 "ALTER TABLE matches ADD COLUMN summary_json TEXT",
 "ALTER TABLE matches ADD COLUMN external_source TEXT",
 "ALTER TABLE matches ADD COLUMN external_id TEXT",
 "UPDATE matches SET played_at=created_at WHERE played_at IS NULL",
 "CREATE INDEX match_history ON matches(owner_id,played_at DESC,id DESC)",
 "CREATE UNIQUE INDEX match_external ON matches(owner_id,external_source,external_id)",
 """CREATE TABLE corrections(id INTEGER PRIMARY KEY,match_id INTEGER NOT NULL REFERENCES matches(id),
 actor_id INTEGER NOT NULL REFERENCES accounts(id),revision INTEGER NOT NULL,reason TEXT NOT NULL,
 before_json TEXT NOT NULL,after_json TEXT NOT NULL,created_at INTEGER NOT NULL,UNIQUE(match_id,revision))"""
)

class VisitInput(Model):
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

class Historical(NewMatch):
    played_at:int=Field(ge=0)
    external_source:str|None=Field(default=None,min_length=1,max_length=80)
    external_id:str|None=Field(default=None,min_length=1,max_length=200)

class Detailed(Historical):
    visits:list[VisitInput]=Field(min_length=1,max_length=10000)

class SummaryData(Model):
    points:int|None=Field(default=None,ge=0,le=100000000)
    darts:int|None=Field(default=None,ge=0,le=100000000)
    legs_won:int|None=Field(default=None,ge=0,le=10000)
    legs_lost:int|None=Field(default=None,ge=0,le=10000)
    result:Literal["win","loss","draw","unknown"]="unknown"

class Summary(Historical):
    summary:SummaryData

class Correction(Action):
    reason:str=Field(min_length=1,max_length=500)
    visit_id:int|None=None
    visit:VisitInput|None=None
    summary:SummaryData|None=None

def validate_summary(s):
    if s.points is not None and s.darts is not None and s.points>60*s.darts:
        raise HTTPException(422,"Points cannot exceed 60 per dart")
    if s.darts==0 and s.points not in (None,0):
        raise HTTPException(422,"Zero darts cannot score points")
    if all(v is None for v in (s.points,s.darts,s.legs_won,s.legs_lost)) and s.result=="unknown":
        raise HTTPException(422,"Enter at least one known summary fact")

def turn_for(state,v):
    if v.mode=="dart":
        if v.darts is None or any(x is not None for x in (v.total,v.dart_count,v.finishing_segment,v.opening_double,v.raw_score)) or v.bust or v.checkout:
            raise RuleError("Individual input accepts exact darts and optional attempts only")
        return play_darts(state,v.player,v.darts,checkout_attempts=v.checkout_attempts)
    if v.darts is not None:
        raise RuleError("Aggregate input cannot include observed darts")
    return play_total(state,v.player,v.total,dart_count=v.dart_count,bust=v.bust,checkout=v.checkout,
        finishing_segment=v.finishing_segment,opening_double=v.opening_double,raw_score=v.raw_score,
        checkout_attempts=v.checkout_attempts)

def replay(rules,inputs):
    state=start_match(rules)
    rows=[]
    for i,v in enumerate(inputs):
        try: turn=turn_for(state,v)
        except RuleError as e: raise HTTPException(422,f"Visit {i+1}: {e}")
        result=asdict(turn)
        result.pop("state")
        rows.append(dict(player=v.player,leg=state.completed_legs,set_number=sum(state.set_wins),
                         before=asdict(state),input=v.model_dump(exclude={"player"}),result=result))
        state=turn.state
    return state,rows

def metadata(row):
    return dict(id=row["id"],dart_type=row["dart_type"],game_mode=row["game_mode"],status=row["status"],source=row["source"],
        played_at=row["played_at"] if row["played_at"] is not None else row["created_at"],
        created_at=row["created_at"],revision=row["revision"],rule_version=row["rule_version"],
        names=json.loads(row["names_json"] or "[]"),external_source=row["external_source"],external_id=row["external_id"])

def visit_record(v):
    return dict(id=v["id"],revision=v["revision"],player=v["player"],leg=v["leg"],set_number=v["set_number"],
        created_at=v["created_at"],undone_at=v["undone_at"],input=json.loads(v["input_json"]),
        result=json.loads(v["result_json"]),before=json.loads(v["before_json"]))

def history_record(c,row):
    result=metadata(row)
    stored=json.loads(row["state_json"]) if row["state_json"] else None
    result["rules"]=stored["rules"] if stored else None
    result["summary"]=json.loads(row["summary_json"]) if row["summary_json"] else None
    result["state"]=None if result["summary"] is not None else stored
    result["visits"]=[visit_record(v) for v in c.execute("SELECT * FROM visits WHERE match_id=? ORDER BY id",(row["id"],))]
    result["corrections"]=[dict(id=x["id"],revision=x["revision"],reason=x["reason"],created_at=x["created_at"],
        before=json.loads(x["before_json"]),after=json.loads(x["after_json"])) for x in c.execute("SELECT * FROM corrections WHERE match_id=? ORDER BY revision",(row["id"],))]
    return result

def safe_cell(v):
    if v is None:return ""
    if isinstance(v,str) and (v.startswith(("\t","\r","\n")) or v.lstrip().startswith(("=","+","-","@"))):return "'"+v
    return v

def csv_export(records):
    buf=io.StringIO(newline="")
    w=csv.writer(buf)
    w.writerow(["schema_version","match_id","source","played_at_utc","status","starting_score","in_rule","out_rule","player","leg","visit_id","mode","raw","credited","dart_count","darts","bust","checkout","checkout_attempts","summary_result","legs_won","legs_lost","mode_score_changes","mode_targets","mode_target_hits","dart_type"])
    for m in records:
        rules=(m["rules"] or {}).get("x01",{})
        prefix=[1,m["id"],m["source"],m["played_at"],m["status"],m["game_mode"],rules.get("in_rule"),rules.get("out_rule")]
        if m["summary"] is not None:
            s=m["summary"]
            w.writerow([safe_cell(x) for x in prefix+[m["names"][0],None,None,"summary",None,s["points"],s["darts"],None,None,None,None,s["result"],s["legs_won"],s["legs_lost"],None,None,None,m["dart_type"]]])
        elif not any(v["undone_at"] is None for v in m["visits"]):
            w.writerow([safe_cell(x) for x in prefix+[None]*17+[m["dart_type"]]])
        else:
            for v in m["visits"]:
                if v["undone_at"] is not None:continue
                d=v["result"]["visit"]
                w.writerow([safe_cell(x) for x in prefix+[m["names"][v["player"]],v["leg"]+1,v["id"],d["source"],d["raw_score"],d["credited"],d["dart_count"],
                    " ".join(d["darts"]) if d["darts"] is not None else None,d["bust"],d["checkout"],d["checkout_attempts"],None,None,None,encode(d["score_changes"]) if "score_changes" in d else None,encode(d["targets"]) if d.get("targets") is not None else None,encode(d["target_hits"]) if d.get("target_hits") is not None else None,m["dart_type"]]])
    return buf.getvalue()

def install(site,db,require,csrf_check):
    def own(c,a,mid):
        r=c.execute("SELECT * FROM matches WHERE owner_id=? AND id=? AND status!='legacy'",(a,mid)).fetchone()
        if not r:raise HTTPException(404,"Match not found")
        return r
    def check(request):
        a=require(request)
        csrf_check(request,request.headers.get("x-csrf-token",""),a)
        return a
    def criteria(a,q,status,source,start,after,before):
        clauses=["owner_id=?","status!='legacy'"]
        vals=[a]
        for name,value in (("status",status),("source",source),("game_mode",str(start) if start is not None else None)):
            if value is not None:clauses.append(name+"=?");vals.append(value)
        if q:
            clauses.append("instr(lower(names_json),lower(?))>0");vals.append(q)
        if after is not None:clauses.append("coalesce(played_at,created_at)>=?");vals.append(after)
        if before is not None:clauses.append("coalesce(played_at,created_at)<?");vals.append(before)
        return " AND ".join(clauses),vals

    @site.get("/api/history")
    def listing(request:Request,q:str=Query("",max_length=100),status:Literal["active","completed","abandoned"]|None=None,
            source:Literal["live","manual_detail","manual_summary"]|None=None,start:int|None=None,
            after:int|None=None,before:int|None=None,game:Literal["cricket","cutthroat","count_up","clock"]|None=None,dart_type:Literal["unspecified","bar","metal"]|None=None,page:int=Query(1,ge=1,le=1000000),limit:int=Query(25,ge=1,le=100)):
        a=require(request)
        where,vals=criteria(a["id"],q,status,source,start,after,before)
        if game is not None:where+=" AND game_mode=?";vals.append(game)
        if dart_type is not None:where+=" AND dart_type=?";vals.append(dart_type)
        with db() as c:
            c.execute("BEGIN")
            total=c.execute("SELECT count(*) FROM matches WHERE "+where,vals).fetchone()[0]
            rows=c.execute("SELECT * FROM matches WHERE "+where+" ORDER BY coalesce(played_at,created_at) DESC,id DESC LIMIT ? OFFSET ?",[*vals,limit,(page-1)*limit]).fetchall()
            return dict(total=total,page=page,limit=limit,items=[metadata(r) for r in rows])

    @site.get("/api/history/{mid}")
    def detail(request:Request,mid:int):
        a=require(request)
        with db() as c:
            c.execute("BEGIN")
            return history_record(c,own(c,a["id"],mid))

    def submit(request,body,source):
        a=check(request)
        names=[a["display_name"]]+[n.strip() for n in body.guests]
        if any(not n or len(n)>50 for n in names):raise HTTPException(422,"Invalid player name")
        if body.played_at>int(time.time())+60:raise HTTPException(422,"Played date is in the future")
        if (body.external_source is None)!=(body.external_id is None):raise HTTPException(422,"External source and ID must be supplied together")
        try:rules=MatchRules(Rules(body.start,body.in_rule,body.out_rule),len(names),body.legs,body.legs_format,body.sets,body.sets_format,body.starting_player)
        except RuleError as e:raise HTTPException(422,str(e))
        state=start_match(rules);visits=[];summary=None
        if source=="manual_detail":
            state,visits=replay(rules,body.visits)
            if state.winner is None:raise HTTPException(422,"Historical detailed match must be completed")
        else:
            validate_summary(body.summary)
            summary=body.summary.model_dump()
        h=digest({"source":source,"data":body.model_dump(exclude={"key","dart_type"} if body.dart_type=="unspecified" else {"key"})})
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            old=c.execute("SELECT * FROM matches WHERE owner_id=? AND create_key=?",(a["id"],body.key)).fetchone()
            if old is None and body.external_id is not None:
                old=c.execute("SELECT * FROM matches WHERE owner_id=? AND external_source=? AND external_id=?",(a["id"],body.external_source,body.external_id)).fetchone()
            if old is not None:
                if old["create_hash"]!=h:raise HTTPException(409,"Duplicate key or external record with different data")
                return history_record(c,old)
            now=int(time.time())
            mid=c.execute("""INSERT INTO matches(owner_id,game_mode,created_at,state_json,names_json,status,updated_at,
              create_key,create_hash,source,played_at,summary_json,external_source,external_id,revision,dart_type)
              VALUES(?,?,?,?,?,'completed',?,?,?,?,?,?,?,?,?,?)""",
              (a["id"],str(body.start),now,encode(asdict(state)),encode(names),now,body.key,h,source,body.played_at,
               encode(summary) if summary is not None else None,body.external_source,body.external_id,len(visits),body.dart_type)).lastrowid
            for i,v in enumerate(visits,1):
                c.execute("""INSERT INTO visits(match_id,revision,player,leg,set_number,before_json,input_json,result_json,created_at)
                  VALUES(?,?,?,?,?,?,?,?,?)""",(mid,i,v["player"],v["leg"],v["set_number"],encode(v["before"]),encode(v["input"]),encode(v["result"]),now))
            return history_record(c,own(c,a["id"],mid))

    @site.post("/api/history/summary",status_code=201)
    def summary(request:Request,body:Summary):return submit(request,body,"manual_summary")

    @site.post("/api/history/detailed",status_code=201)
    def detailed(request:Request,body:Detailed):return submit(request,body,"manual_detail")

    @site.post("/api/history/{mid}/correct")
    def correct(request:Request,mid:int,body:Correction):
        a=check(request)
        reason=body.reason.strip()
        if not reason:raise HTTPException(422,"Correction reason required")
        h=digest(dict(kind="correction",body=body.model_dump()))
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            row=own(c,a["id"],mid)
            prior=c.execute("SELECT * FROM match_actions WHERE match_id=? AND action_key=?",(mid,body.key)).fetchone()
            if prior:
                if prior["request_hash"]!=h:raise HTTPException(409,"Action key reused")
                return history_record(c,row)
            if row["revision"]!=body.revision:raise HTTPException(409,"Match changed; reload")
            if row["status"]!="completed":raise HTTPException(409,"Use live undo for active matches; completed corrections only")
            link=c.execute("SELECT * FROM linked_matches WHERE match_id=?",(mid,)).fetchone()
            if link and (link["consent"]!="accepted" or linked.blocked(c,link["host_id"],link["guest_id"])):raise HTTPException(409,"Linked correction unavailable")
            rev=row["revision"]+1;now=int(time.time())
            if row["source"]=="manual_summary":
                if body.summary is None or body.visit is not None or body.visit_id is not None:raise HTTPException(422,"Summary correction required")
                validate_summary(body.summary)
                before=json.loads(row["summary_json"]);after=body.summary.model_dump()
                c.execute("UPDATE matches SET summary_json=?,revision=?,updated_at=? WHERE id=?",(encode(after),rev,now,mid))
            else:
                if body.visit is None or body.visit_id is None or body.summary is not None:raise HTTPException(422,"Visit correction required")
                records=c.execute("SELECT * FROM visits WHERE match_id=? AND undone_at IS NULL ORDER BY id",(mid,)).fetchall()
                if not any(v["id"]==body.visit_id for v in records):raise HTTPException(404,"Active visit not found")
                inputs=[body.visit if v["id"]==body.visit_id else VisitInput(player=v["player"],**json.loads(v["input_json"])) for v in records]
                if any(v.player!=r["player"] for v,r in zip(inputs,records)):raise HTTPException(422,"Correction cannot reassign a player")
                if row["game_mode"] in GAMES:
                    state,rows=replay_mode(json.loads(row["state_json"])["rules"],inputs)
                    if not state["done"]:raise HTTPException(422,"Corrected match must still be completed")
                    final_state=state
                else:
                    state,rows=replay(state_from(row["state_json"]).rules,inputs)
                    if state.winner is None:raise HTTPException(422,"Corrected match must still be completed")
                    final_state=asdict(state)
                before=[];after=[]
                for r,v in zip(records,rows):
                    original=visit_record(r)
                    updated=dict(id=r["id"],revision=r["revision"],player=v["player"],leg=v["leg"],set_number=v["set_number"],created_at=r["created_at"],undone_at=None,
                                 input=v["input"],result=v["result"],before=v["before"])
                    # Compare canonical JSON (tuples and lists represent the same observations).
                    if encode(original)!=encode(updated):
                        before.append(original);after.append(updated)
                        c.execute("UPDATE visits SET leg=?,set_number=?,before_json=?,input_json=?,result_json=? WHERE id=?",
                                  (v["leg"],v["set_number"],encode(v["before"]),encode(v["input"]),encode(v["result"]),r["id"]))
                c.execute("UPDATE matches SET state_json=?,revision=?,updated_at=? WHERE id=?",(encode(final_state),rev,now,mid))
            if encode(before)==encode(after):raise HTTPException(422,"No changes")
            c.execute("INSERT INTO corrections(match_id,actor_id,revision,reason,before_json,after_json,created_at) VALUES(?,?,?,?,?,?,?)",
                      (mid,a["id"],rev,reason,encode(before),encode(after),now))
            if link:
                c.execute("UPDATE linked_matches SET host_confirm=NULL,guest_confirm=NULL,disputed=0 WHERE match_id=?",(mid,))
                linked.event(c,link,a["id"],"correction",rev)
            c.execute("INSERT INTO match_actions VALUES(?,?,?,?,NULL)",(mid,body.key,h,rev))
            return history_record(c,own(c,a["id"],mid))

    @site.get("/api/history/{mid}/export/{fmt}")
    def export(request:Request,mid:int,fmt:Literal["json","csv"]):
        a=require(request)
        with db() as c:
            c.execute("BEGIN")
            record=history_record(c,own(c,a["id"],mid))
        content=encode({"schema_version":1,"match":record}) if fmt=="json" else csv_export([record])
        return Response(content,media_type="application/json" if fmt=="json" else "text/csv",
                        headers={"Content-Disposition":f'attachment; filename="prettydarts-match-{mid}.{fmt}"'})
