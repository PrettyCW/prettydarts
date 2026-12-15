"""Consent-bound shared X01 results; original scoring ledger remains authoritative."""
import json
import time
from collections import deque
from typing import Literal
from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from x01 import RULE_VERSION

MIGRATION=(
 """CREATE TABLE linked_matches(match_id INTEGER PRIMARY KEY REFERENCES matches(id),
 host_id INTEGER NOT NULL REFERENCES accounts(id), guest_id INTEGER NOT NULL REFERENCES accounts(id),
 consent TEXT NOT NULL CHECK(consent IN ('pending','accepted','declined')),
 guest_equipment TEXT NOT NULL DEFAULT 'unspecified' CHECK(guest_equipment IN ('unspecified','bar','metal')),
 host_confirm INTEGER, guest_confirm INTEGER, disputed INTEGER NOT NULL DEFAULT 0 CHECK(disputed IN (0,1)),
 revision INTEGER NOT NULL DEFAULT 0,CHECK(host_id!=guest_id))""",
 "CREATE INDEX linked_host ON linked_matches(host_id,match_id DESC)",
 "CREATE INDEX linked_guest ON linked_matches(guest_id,match_id DESC)",
 """CREATE TABLE linked_events(match_id INTEGER NOT NULL REFERENCES linked_matches(match_id),revision INTEGER NOT NULL,
 actor_id INTEGER NOT NULL REFERENCES accounts(id),action TEXT NOT NULL,match_revision INTEGER NOT NULL,
 created_at INTEGER NOT NULL,PRIMARY KEY(match_id,revision))"""
)
def blocked(c,a,b):
    return c.execute("SELECT 1 FROM blocks WHERE (owner_id=? AND target_id=?) OR (owner_id=? AND target_id=?)",(a,b,b,a)).fetchone() is not None

def state(l,m):
    if l["consent"]!="accepted":return l["consent"]
    if l["disputed"]:return "disputed"
    if m["status"]=="abandoned":return "abandoned"
    if m["status"]!="completed":return "accepted"
    return "confirmed" if l["host_confirm"]==l["guest_confirm"]==m["revision"] else "pending_confirmation"

def event(c,l,actor,action,match_revision):
    rev=l["revision"]+1
    c.execute("UPDATE linked_matches SET revision=? WHERE match_id=?",(rev,l["match_id"]))
    c.execute("INSERT INTO linked_events VALUES(?,?,?,?,?,?)",(l["match_id"],rev,actor,action,match_revision,int(time.time())))

class LinkedAction(BaseModel):
    model_config=ConfigDict(strict=True,extra="forbid")
    revision:int=Field(ge=0)
    match_revision:int=Field(ge=0)
    action:Literal["accept","decline","confirm","dispute"]
    dart_type:Literal["unspecified","bar","metal"]="unspecified"

def projection(c,l,m,uid,opponent=None):
    s=json.loads(m["state_json"])
    slot=0 if uid==l["host_id"] else 1
    other=l["guest_id"] if slot==0 else l["host_id"]
    p=opponent if opponent is not None else c.execute("SELECT id,display_name,username FROM accounts WHERE id=?",(other,)).fetchone()
    return dict(id=m["id"],opponent=dict(p),host=slot==0,slot=slot,status=state(l,m),
                revision=l["revision"],match_revision=m["revision"],winner=s["winner"],
                rules=s["rules"],rule_version=m["rule_version"],legs=s["leg_wins"],sets=s["set_wins"],
                host_confirmed=l["host_confirm"]==m["revision"],guest_confirmed=l["guest_confirm"]==m["revision"],
                dart_type=m["dart_type"] if slot==0 else l["guest_equipment"],
                opponent_dart_type=l["guest_equipment"] if slot==0 else m["dart_type"])

def install(site,db,require,csrf_check):
    def own(c,uid,mid):
        l=c.execute("SELECT * FROM linked_matches WHERE match_id=? AND (host_id=? OR guest_id=?)",(mid,uid,uid)).fetchone()
        if not l or blocked(c,l["host_id"],l["guest_id"]):raise HTTPException(404,"Linked match not found")
        return l,c.execute("SELECT * FROM matches WHERE id=?",(mid,)).fetchone()

    @site.get("/api/community/linked")
    def listing(request:Request,page:int=Query(1,ge=1,le=100000)):
        uid=require(request)["id"]
        with db() as c:
            c.execute("BEGIN")
            where="""(host_id=? OR guest_id=?) AND NOT EXISTS(SELECT 1 FROM blocks
                     WHERE (owner_id=host_id AND target_id=guest_id) OR (owner_id=guest_id AND target_id=host_id))"""
            total=c.execute("SELECT count(*) FROM linked_matches WHERE "+where,(uid,uid)).fetchone()[0]
            items=[]
            for r in c.execute("""SELECT l.*,m.id,m.state_json,m.status,m.revision match_revision,
                m.rule_version,m.dart_type,a.id opponent_id,a.display_name,a.username
                FROM (SELECT * FROM linked_matches WHERE """+where+""" ORDER BY match_id DESC LIMIT 25 OFFSET ?) l
                JOIN matches m ON m.id=l.match_id JOIN accounts a ON a.id=CASE WHEN l.host_id=? THEN l.guest_id ELSE l.host_id END
                ORDER BY l.match_id DESC""",(uid,uid,(page-1)*25,uid)):
                m=dict(id=r["id"],state_json=r["state_json"],status=r["status"],revision=r["match_revision"],rule_version=r["rule_version"],dart_type=r["dart_type"])
                items.append(projection(c,r,m,uid,dict(id=r["opponent_id"],display_name=r["display_name"],username=r["username"])))
            return dict(items=items,total=total,page=page)

    @site.get("/api/community/linked/{mid}")
    def detail(request:Request,mid:int,page:int=Query(1,ge=1,le=100000)):
        uid=require(request)["id"]
        with db() as c:
            c.execute("BEGIN");l,m=own(c,uid,mid)
            d=projection(c,l,m,uid);visits=[];total=0
            if l["consent"]=="accepted":
                total=c.execute("SELECT count(*) FROM visits WHERE match_id=? AND undone_at IS NULL",(mid,)).fetchone()[0]
                for v in c.execute("SELECT id,player,leg,result_json FROM visits WHERE match_id=? AND undone_at IS NULL ORDER BY id LIMIT 100 OFFSET ?",(mid,(page-1)*100)):
                    visits.append(dict(id=v["id"],player=v["player"],leg=v["leg"],**json.loads(v["result_json"])["visit"]))
            return dict(**d,visits=visits,page=page,total_visits=total)

    @site.post("/api/community/linked/{mid}")
    def act(request:Request,mid:int,body:LinkedAction):
        a=require(request);uid=a["id"];csrf_check(request,request.headers.get("x-csrf-token",""),a)
        with db() as c:
            c.execute("BEGIN IMMEDIATE");l,m=own(c,uid,mid)
            if l["revision"]!=body.revision or m["revision"]!=body.match_revision:raise HTTPException(409,"Result changed; reload")
            if body.action in ("accept","decline"):
                if uid!=l["guest_id"] or l["consent"]!="pending" or m["status"]!="active" or m["revision"]!=0:raise HTTPException(409,"No pending invitation")
                if body.action=="accept":
                    if c.execute("SELECT count(*) FROM accounts WHERE id IN (?,?) AND public_profile=1",(l["host_id"],l["guest_id"])).fetchone()[0]!=2:raise HTTPException(409,"Invitation no longer available")
                    c.execute("UPDATE linked_matches SET consent='accepted',guest_equipment=? WHERE match_id=?",(body.dart_type,mid))
                else:
                    c.execute("UPDATE linked_matches SET consent='declined' WHERE match_id=?",(mid,))
                    c.execute("UPDATE matches SET status='abandoned',updated_at=? WHERE id=?",(int(time.time()),mid))
            else:
                if l["consent"]!="accepted" or m["status"]!="completed":raise HTTPException(409,"No completed result")
                if body.action=="dispute":
                    if l["disputed"]:return projection(c,l,m,uid)
                    c.execute("UPDATE linked_matches SET disputed=1,host_confirm=NULL,guest_confirm=NULL WHERE match_id=?",(mid,))
                else:
                    if l["disputed"]:raise HTTPException(409,"Disputed result requires a corrected revision")
                    field="host_confirm" if uid==l["host_id"] else "guest_confirm"
                    if l[field]==m["revision"]:return projection(c,l,m,uid)
                    c.execute("UPDATE linked_matches SET "+field+"=? WHERE match_id=?",(m["revision"],mid))
            event(c,l,uid,body.action,m["revision"])
            return projection(c,*own(c,uid,mid),uid)

    @site.get("/api/community/head-to-head/{target}")
    def head_to_head(request:Request,target:int,start:int=Query(501,ge=2,le=10001),
                     in_rule:Literal["straight","double"]="straight",out_rule:Literal["straight","double","master"]="double",
                     dart_type:Literal["all","bar","metal","unspecified"]="all",n:int=20):
        uid=require(request)["id"]
        if target==uid or n not in (10,20,50):raise HTTPException(422,"Invalid comparison")
        with db() as c:
            c.execute("BEGIN")
            if blocked(c,uid,target):raise HTTPException(404,"Player not found")
            recent=deque(maxlen=n);wins=losses=0
            for l in c.execute("""SELECT l.*,m.state_json,m.dart_type,m.rule_version
                FROM linked_matches l JOIN matches m ON m.id=l.match_id
                WHERE ((host_id=? AND guest_id=?) OR (host_id=? AND guest_id=?))
                AND consent='accepted' AND disputed=0 AND m.status='completed'
                AND host_confirm=m.revision AND guest_confirm=m.revision AND m.rule_version=? AND m.game_mode=?
                ORDER BY coalesce(m.played_at,m.created_at),m.id""",(uid,target,target,uid,RULE_VERSION,str(start))):
                s=json.loads(l["state_json"]);r=s["rules"]["x01"];slot=0 if l["host_id"]==uid else 1
                kind=l["dart_type"] if slot==0 else l["guest_equipment"]
                if (r["in_rule"],r["out_rule"])!=(in_rule,out_rule) or dart_type!="all" and kind!=dart_type:continue
                won=s["winner"]==slot;wins+=won;losses+=not won
                recent.append(dict(id=l["match_id"],won=won,legs_for=s["leg_wins"][slot],legs_against=s["leg_wins"][1-slot],rules=s["rules"],dart_type=kind))
            return dict(total=wins+losses,wins=wins,losses=losses,recent=list(reversed(recent)),
                        recent_wins=sum(r["won"] for r in recent),recent_losses=sum(not r["won"] for r in recent),
                        filters=dict(start=start,in_rule=in_rule,out_rule=out_rule,dart_type=dart_type,rule_version=RULE_VERSION),
                        verification="mutually_confirmed_self_reported")
