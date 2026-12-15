"""Season/rating foundation. No approved competitive policy is registered."""
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Callable
from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict
from x01 import RULE_VERSION

MIGRATION=(
 """CREATE TABLE competitive_seasons(id TEXT PRIMARY KEY,name TEXT NOT NULL,
 starts_at INTEGER NOT NULL,ends_at INTEGER NOT NULL,policy_id TEXT NOT NULL,
 policy_json TEXT NOT NULL,policy_digest TEXT NOT NULL,generation INTEGER NOT NULL DEFAULT 0,
 dirty INTEGER NOT NULL DEFAULT 1 CHECK(dirty IN (0,1)),CHECK(starts_at<ends_at))""",
 """CREATE TABLE season_candidates(season_id TEXT NOT NULL REFERENCES competitive_seasons(id),
 match_id INTEGER NOT NULL REFERENCES linked_matches(match_id),PRIMARY KEY(season_id,match_id))""",
 "CREATE INDEX season_candidate_match ON season_candidates(match_id,season_id)",
 """CREATE TABLE rating_runs(season_id TEXT NOT NULL REFERENCES competitive_seasons(id),
 generation INTEGER NOT NULL,source_digest TEXT NOT NULL,policy_digest TEXT NOT NULL,
 created_at INTEGER NOT NULL,PRIMARY KEY(season_id,generation))""",
 """CREATE TABLE rating_settlements(season_id TEXT NOT NULL,generation INTEGER NOT NULL,
 sequence INTEGER NOT NULL,match_id INTEGER NOT NULL REFERENCES matches(id),match_revision INTEGER NOT NULL,
 host_id INTEGER NOT NULL REFERENCES accounts(id),guest_id INTEGER NOT NULL REFERENCES accounts(id),
 host_before INTEGER NOT NULL,guest_before INTEGER NOT NULL,host_after INTEGER NOT NULL,guest_after INTEGER NOT NULL,
 PRIMARY KEY(season_id,generation,sequence),UNIQUE(season_id,generation,match_id),
 FOREIGN KEY(season_id,generation) REFERENCES rating_runs(season_id,generation))""",
 """CREATE TABLE season_standings(season_id TEXT NOT NULL,generation INTEGER NOT NULL,
 account_id INTEGER NOT NULL REFERENCES accounts(id),rating INTEGER NOT NULL,
 matches INTEGER NOT NULL,wins INTEGER NOT NULL,PRIMARY KEY(season_id,generation,account_id),
 FOREIGN KEY(season_id,generation) REFERENCES rating_runs(season_id,generation))""",
 """CREATE TABLE season_visibility(season_id TEXT NOT NULL REFERENCES competitive_seasons(id),
 account_id INTEGER NOT NULL REFERENCES accounts(id),opt_in INTEGER NOT NULL CHECK(opt_in IN (0,1)),
 PRIMARY KEY(season_id,account_id))""",
 """CREATE TRIGGER season_dirty_link AFTER UPDATE ON linked_matches BEGIN
 UPDATE competitive_seasons SET dirty=1 WHERE id IN
 (SELECT season_id FROM season_candidates WHERE match_id=NEW.match_id); END""",
 """CREATE TRIGGER season_dirty_match AFTER UPDATE OF revision,status,rule_version,state_json ON matches BEGIN
 UPDATE competitive_seasons SET dirty=1 WHERE id IN
 (SELECT season_id FROM season_candidates WHERE match_id=NEW.id); END""",
 """CREATE TRIGGER season_dirty_add AFTER INSERT ON season_candidates BEGIN
 UPDATE competitive_seasons SET dirty=1 WHERE id=NEW.season_id; END""",
 """CREATE TRIGGER season_dirty_remove AFTER DELETE ON season_candidates BEGIN
 UPDATE competitive_seasons SET dirty=1 WHERE id=OLD.season_id; END"""
)

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)

def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()

# A future reviewed policy must supply eligibility (including dates, formats and
# enrollment), deterministic order, initialization/reset and rating transition.
# No user input, environment variable or stored JSON can enable a policy.
@dataclass(frozen=True)
class Policy:
    contract_digest:str
    eligible:Callable
    order:Callable
    initial:Callable
    transition:Callable

APPROVED_POLICIES={}  # Intentionally empty pending explicit owner decisions.
REQUIRED=("eligibility","season_assignment","ordering","initial_rating","transition","reset")

def define_season(c,season_id,name,starts_at,ends_at,policy_id,contract):
    """Trusted internal preparation only; no player-facing creation endpoint."""
    if not season_id or not name or not policy_id or type(starts_at) is not int or type(ends_at) is not int or starts_at>=ends_at:
        raise ValueError("Explicit season identity and dates required")
    if not isinstance(contract,dict) or set(contract)!=set(REQUIRED) or any(contract[k] is None for k in REQUIRED):
        raise ValueError("Complete explicit policy contract required")
    c.execute("""INSERT INTO competitive_seasons(id,name,starts_at,ends_at,policy_id,policy_json,policy_digest)
                 VALUES(?,?,?,?,?,?,?)""",(season_id,name,starts_at,ends_at,policy_id,canonical(contract),digest(contract)))

def approved(s):
    p=APPROVED_POLICIES.get(s["policy_id"])
    if p is None or p.contract_digest!=s["policy_digest"] or digest(json.loads(s["policy_json"]))!=s["policy_digest"]:return None
    return p

def add_candidate(c,season_id,match_id):
    """Explicit internal enrollment; no implicit assignment from dates or guests."""
    c.execute("INSERT OR IGNORE INTO season_candidates VALUES(?,?)",(season_id,match_id))

def confirmed(c,season_id,uid=None):
    return c.execute("""SELECT m.id,m.revision,m.created_at,m.played_at,m.updated_at,m.rule_version,
                m.game_mode,m.state_json,m.dart_type,l.host_id,l.guest_id,l.guest_equipment
                FROM season_candidates sc JOIN linked_matches l ON l.match_id=sc.match_id
                JOIN matches m ON m.id=l.match_id
                WHERE sc.season_id=? AND (? IS NULL OR l.host_id=? OR l.guest_id=?)
                AND l.consent='accepted' AND l.disputed=0 AND m.status='completed'
                AND l.host_confirm=m.revision AND l.guest_confirm=m.revision AND m.rule_version=?
                ORDER BY m.id""",(season_id,uid,uid,uid,RULE_VERSION))

def integer(value):
    if type(value) is not int or not -(2**63)<=value<2**63:raise ValueError("Policy returned invalid rating units")
    return value

def replay(c,season_id):
    """Caller must hold a trusted write transaction. No route invokes this."""
    if not c.in_transaction:raise RuntimeError("Write transaction required")
    s=c.execute("SELECT * FROM competitive_seasons WHERE id=?",(season_id,)).fetchone()
    if s is None:raise ValueError("Unknown season")
    p=approved(s)
    if p is None:raise ValueError("Competitive policy not approved")
    facts=[dict(r) for r in confirmed(c,season_id)]
    facts=[r for r in facts if p.eligible(dict(s),r)]
    facts.sort(key=lambda r:(p.order(dict(s),r),r["id"]))
    source=digest(facts)
    last=c.execute("SELECT * FROM rating_runs WHERE season_id=? AND generation=?",(season_id,s["generation"])).fetchone()
    if last and last["source_digest"]==source and last["policy_digest"]==s["policy_digest"]:
        c.execute("UPDATE competitive_seasons SET dirty=0 WHERE id=?",(season_id,))
        return s["generation"]
    generation=s["generation"]+1
    ratings={};counts={};wins={};settlements=[]
    for i,r in enumerate(facts,1):
        a,b=r["host_id"],r["guest_id"];winner=json.loads(r["state_json"])["winner"]
        if winner not in (0,1):raise ValueError("Invalid confirmed result")
        for uid in (a,b):
            if uid not in ratings:
                ratings[uid]=integer(p.initial(dict(s),uid));counts[uid]=wins[uid]=0
        before_a,before_b=ratings[a],ratings[b]
        after_a,after_b=p.transition(dict(s),r,before_a,before_b,winner)
        ratings[a],ratings[b]=integer(after_a),integer(after_b)
        counts[a]+=1;counts[b]+=1;wins[a]+=int(winner==0);wins[b]+=int(winner==1)
        settlements.append((season_id,generation,i,r["id"],r["revision"],a,b,before_a,before_b,ratings[a],ratings[b]))
    c.execute("INSERT INTO rating_runs VALUES(?,?,?,?,?)",(season_id,generation,source,s["policy_digest"],int(time.time())))
    c.executemany("INSERT INTO rating_settlements VALUES(?,?,?,?,?,?,?,?,?,?,?)",settlements)
    c.executemany("INSERT INTO season_standings VALUES(?,?,?,?,?,?)",
        [(season_id,generation,uid,ratings[uid],counts[uid],wins[uid]) for uid in sorted(ratings)])
    c.execute("UPDATE competitive_seasons SET generation=?,dirty=0 WHERE id=?",(generation,season_id))
    return generation

def availability(s):
    if not approved(s):return "policy_pending"
    if s["dirty"] or not s["generation"]:return "replay_required"
    return "available"

class Visibility(BaseModel):
    model_config=ConfigDict(strict=True,extra="forbid")
    opt_in:bool

def install(site,db,require,csrf_check):
    def get_season(c,sid):
        s=c.execute("SELECT * FROM competitive_seasons WHERE id=?",(sid,)).fetchone()
        if s is None:raise HTTPException(404,"Season not found")
        return s

    @site.get("/api/community/seasons")
    def listing(request:Request,page:int=Query(1,ge=1,le=100000)):
        require(request)
        with db() as c:
            c.execute("BEGIN")
            total=c.execute("SELECT count(*) FROM competitive_seasons").fetchone()[0]
            items=[dict(id=s["id"],name=s["name"],starts_at=s["starts_at"],ends_at=s["ends_at"],status=availability(s))
                   for s in c.execute("SELECT * FROM competitive_seasons ORDER BY starts_at DESC,id LIMIT 25 OFFSET ?",((page-1)*25,))]
            return dict(items=items,total=total,page=page,rating_policy="approved" if APPROVED_POLICIES else "pending_owner_approval")

    @site.get("/api/community/seasons/{sid}")
    def personal(request:Request,sid:str,page:int=Query(1,ge=1,le=100000)):
        uid=require(request)["id"]
        with db() as c:
            c.execute("BEGIN");s=get_season(c,sid)
            recent=[];wins=losses=0
            # Candidate history is not a rated result or public standings.
            for r in confirmed(c,sid,uid):
                if c.execute("""SELECT 1 FROM blocks WHERE
                   (owner_id=? AND target_id=?) OR (owner_id=? AND target_id=?)""",
                   (r["host_id"],r["guest_id"],r["guest_id"],r["host_id"])).fetchone():continue
                slot=0 if r["host_id"]==uid else 1
                won=json.loads(r["state_json"])["winner"]==slot;wins+=int(won);losses+=int(not won)
                recent.append(dict(match_id=r["id"],revision=r["revision"],won=won))
                if len(recent)>25:recent.pop(0)
            status=availability(s);rating=None;history=[]
            if status=="available":
                row=c.execute("SELECT rating,matches,wins FROM season_standings WHERE season_id=? AND generation=? AND account_id=?",(sid,s["generation"],uid)).fetchone()
                rating=dict(row) if row else None
                for r in c.execute("""SELECT sequence,match_id,host_id,host_before,guest_before,host_after,guest_after
                    FROM rating_settlements WHERE season_id=? AND generation=? AND (host_id=? OR guest_id=?)
                    ORDER BY sequence DESC LIMIT 25 OFFSET ?""",(sid,s["generation"],uid,uid,(page-1)*25)):
                    # Personal rating history never exposes another participant's rating.
                    host=r["host_id"]==uid
                    history.append(dict(sequence=r["sequence"],before=r["host_before"] if host else r["guest_before"],after=r["host_after"] if host else r["guest_after"]))
            v=c.execute("SELECT opt_in FROM season_visibility WHERE season_id=? AND account_id=?",(sid,uid)).fetchone()
            return dict(id=sid,name=s["name"],status=status,candidate_count=wins+losses,candidate_wins=wins,
                        candidate_losses=losses,recent=list(reversed(recent)),rating=rating,history=history,opt_in=bool(v and v[0]))

    @site.post("/api/community/seasons/{sid}/visibility")
    def visibility(request:Request,sid:str,body:Visibility):
        a=require(request);csrf_check(request,request.headers.get("x-csrf-token",""),a)
        with db() as c:
            c.execute("BEGIN IMMEDIATE");s=get_season(c,sid)
            if body.opt_in and (availability(s)!="available" or not c.execute("SELECT public_profile FROM accounts WHERE id=?",(a["id"],)).fetchone()[0]):
                raise HTTPException(409,"Approved ratings and public profile required")
            c.execute("""INSERT INTO season_visibility VALUES(?,?,?) ON CONFLICT(season_id,account_id)
                         DO UPDATE SET opt_in=excluded.opt_in""",(sid,a["id"],int(body.opt_in)))
            return dict(opt_in=body.opt_in)

    @site.get("/api/community/seasons/{sid}/standings")
    def standings(request:Request,sid:str,page:int=Query(1,ge=1,le=100000)):
        uid=require(request)["id"]
        with db() as c:
            c.execute("BEGIN");s=get_season(c,sid);status=availability(s)
            if status!="available":return dict(status=status,items=[],total=0,page=page)
            where=""" ss.season_id=? AND ss.generation=? AND a.public_profile=1 AND v.opt_in=1
                AND NOT EXISTS(SELECT 1 FROM blocks WHERE (owner_id=? AND target_id=a.id) OR (target_id=? AND owner_id=a.id))"""
            join=""" FROM season_standings ss JOIN accounts a ON a.id=ss.account_id
                     JOIN season_visibility v ON v.season_id=ss.season_id AND v.account_id=ss.account_id WHERE """
            args=(sid,s["generation"],uid,uid)
            total=c.execute("SELECT count(*)"+join+where,args).fetchone()[0]
            items=[dict(r) for r in c.execute("SELECT a.id,a.display_name,ss.rating,ss.matches,ss.wins"+join+where+
                 " ORDER BY ss.rating DESC,a.id LIMIT 25 OFFSET ?",args+((page-1)*25,))]
            return dict(status=status,items=items,total=total,page=page)
