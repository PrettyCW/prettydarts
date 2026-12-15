"""Prepared tournaments/leagues; no default competitive format is approved."""
from dataclasses import dataclass
from typing import Callable, Literal
import json
import time
from fastapi import HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict
from seasons import canonical,digest,integer
from linked import blocked
from x01 import RULE_VERSION

MIGRATION=(
 """CREATE TABLE competitions(id TEXT PRIMARY KEY,name TEXT NOT NULL,kind TEXT NOT NULL CHECK(kind IN ('tournament','league')),
 policy_id TEXT NOT NULL,policy_json TEXT NOT NULL,policy_digest TEXT NOT NULL,
 generation INTEGER NOT NULL DEFAULT 0,dirty INTEGER NOT NULL DEFAULT 1 CHECK(dirty IN (0,1)))""",
 """CREATE TABLE competition_members(competition_id TEXT NOT NULL REFERENCES competitions(id),
 account_id INTEGER NOT NULL REFERENCES accounts(id),consent TEXT NOT NULL CHECK(consent IN ('invited','accepted','declined')),
 opt_in INTEGER NOT NULL DEFAULT 0 CHECK(opt_in IN (0,1)),PRIMARY KEY(competition_id,account_id))""",
 """CREATE TABLE competition_fixtures(competition_id TEXT NOT NULL REFERENCES competitions(id),id TEXT NOT NULL,
 label TEXT NOT NULL,slot_a INTEGER,slot_b INTEGER,predecessor_a TEXT,predecessor_b TEXT,
 match_id INTEGER REFERENCES linked_matches(match_id),PRIMARY KEY(competition_id,id),UNIQUE(competition_id,match_id),
 FOREIGN KEY(competition_id,slot_a) REFERENCES competition_members(competition_id,account_id),
 FOREIGN KEY(competition_id,slot_b) REFERENCES competition_members(competition_id,account_id),
 FOREIGN KEY(competition_id,predecessor_a) REFERENCES competition_fixtures(competition_id,id),
 FOREIGN KEY(competition_id,predecessor_b) REFERENCES competition_fixtures(competition_id,id),
 CHECK(slot_a IS NULL OR slot_b IS NULL OR slot_a!=slot_b))""",
 "CREATE INDEX competition_fixture_match ON competition_fixtures(match_id,competition_id)",
 """CREATE TABLE competition_runs(competition_id TEXT NOT NULL REFERENCES competitions(id),generation INTEGER NOT NULL,
 source_digest TEXT NOT NULL,policy_digest TEXT NOT NULL,created_at INTEGER NOT NULL,PRIMARY KEY(competition_id,generation))""",
 """CREATE TABLE competition_results(competition_id TEXT NOT NULL,generation INTEGER NOT NULL,fixture_id TEXT NOT NULL,
 match_id INTEGER NOT NULL REFERENCES matches(id),match_revision INTEGER NOT NULL,winner_id INTEGER NOT NULL REFERENCES accounts(id),
 PRIMARY KEY(competition_id,generation,fixture_id),UNIQUE(competition_id,generation,match_id),
 FOREIGN KEY(competition_id,generation) REFERENCES competition_runs(competition_id,generation),
 FOREIGN KEY(competition_id,fixture_id) REFERENCES competition_fixtures(competition_id,id))""",
 """CREATE TABLE competition_standings(competition_id TEXT NOT NULL,generation INTEGER NOT NULL,
 account_id INTEGER NOT NULL REFERENCES accounts(id),points INTEGER NOT NULL,placement INTEGER NOT NULL CHECK(placement>0),
 PRIMARY KEY(competition_id,generation,account_id),
 FOREIGN KEY(competition_id,generation) REFERENCES competition_runs(competition_id,generation))""",
 """CREATE TRIGGER competition_dirty_match AFTER UPDATE OF revision,status,rule_version,state_json ON matches BEGIN
 UPDATE competitions SET dirty=1 WHERE id IN (SELECT competition_id FROM competition_fixtures WHERE match_id=NEW.id); END""",
 """CREATE TRIGGER competition_dirty_link AFTER UPDATE ON linked_matches BEGIN
 UPDATE competitions SET dirty=1 WHERE id IN (SELECT competition_id FROM competition_fixtures WHERE match_id=NEW.match_id); END""",
 """CREATE TRIGGER competition_dirty_member AFTER UPDATE OF consent ON competition_members BEGIN
 UPDATE competitions SET dirty=1 WHERE id=NEW.competition_id; END""",
 """CREATE TRIGGER competition_dirty_invite AFTER INSERT ON competition_members BEGIN
 UPDATE competitions SET dirty=1 WHERE id=NEW.competition_id; END""",
 """CREATE TRIGGER competition_dirty_fixture AFTER INSERT ON competition_fixtures BEGIN
 UPDATE competitions SET dirty=1 WHERE id=NEW.competition_id; END""",
 """CREATE TRIGGER competition_dirty_binding AFTER UPDATE ON competition_fixtures BEGIN
 UPDATE competitions SET dirty=1 WHERE id=NEW.competition_id; END"""
)
REQUIRED=("eligibility","registration","format","seeding","schedule","advancement","points","tiebreakers","corrections")
@dataclass(frozen=True)
class Policy:
    contract_digest:str
    eligible:Callable
    settle:Callable
    # settle receives definition, prepared fixtures, accepted members, and
    # confirmed observations; returns explicit settled fixture IDs and standings.

APPROVED_POLICIES={}

def define(c,cid,name,kind,policy_id,contract):
    if not cid or not name or kind not in ("tournament","league") or not policy_id:raise ValueError("Explicit competition definition required")
    if not isinstance(contract,dict) or set(contract)!=set(REQUIRED) or any(contract[k] is None for k in REQUIRED):raise ValueError("Complete policy contract required")
    c.execute("""INSERT INTO competitions(id,name,kind,policy_id,policy_json,policy_digest)
        VALUES(?,?,?,?,?,?)""",(cid,name,kind,policy_id,canonical(contract),digest(contract)))

def approved(d):
    p=APPROVED_POLICIES.get(d["policy_id"])
    if p is None or p.contract_digest!=d["policy_digest"] or digest(json.loads(d["policy_json"]))!=d["policy_digest"]:return None
    return p

def availability(d):
    if not approved(d):return "policy_pending"
    return "replay_required" if d["dirty"] or not d["generation"] else "available"

def invite(c,cid,uid):
    c.execute("INSERT OR IGNORE INTO competition_members(competition_id,account_id,consent) VALUES(?,?,'invited')",(cid,uid))

def fixture(c,cid,fid,label,slot_a=None,slot_b=None,predecessor_a=None,predecessor_b=None):
    if not fid or not label or any(x==fid for x in (predecessor_a,predecessor_b)):raise ValueError("Invalid fixture identity")
    # Predecessors must already exist. No automatic winner advancement.
    c.execute("""INSERT INTO competition_fixtures(competition_id,id,label,slot_a,slot_b,predecessor_a,predecessor_b)
        VALUES(?,?,?,?,?,?,?)""",(cid,fid,label,slot_a,slot_b,predecessor_a,predecessor_b))

def bind_match(c,cid,fid,mid):
    f=c.execute("SELECT * FROM competition_fixtures WHERE competition_id=? AND id=?",(cid,fid)).fetchone()
    l=c.execute("SELECT * FROM linked_matches WHERE match_id=?",(mid,)).fetchone()
    if not f or not l or f["slot_a"] is None or f["slot_b"] is None or {f["slot_a"],f["slot_b"]}!={l["host_id"],l["guest_id"]}:raise ValueError("Explicit fixture participants must match linked accounts")
    if f["match_id"]==mid:return
    if f["match_id"] is not None:raise ValueError("Fixture already bound")
    if c.execute("SELECT count(*) FROM competition_members WHERE competition_id=? AND account_id IN (?,?) AND consent='accepted'",(cid,l["host_id"],l["guest_id"])).fetchone()[0]!=2 or l["consent"]!="accepted":raise ValueError("Participant consent required")
    c.execute("UPDATE competition_fixtures SET match_id=? WHERE competition_id=? AND id=?",(mid,cid,fid))

def observations(c,cid):
    return [dict(r) for r in c.execute("""SELECT f.id fixture_id,m.id match_id,m.revision match_revision,m.state_json,
        m.rule_version,m.game_mode,m.dart_type,m.created_at,m.updated_at,m.played_at,l.host_id,l.guest_id,l.guest_equipment
        FROM competition_fixtures f JOIN linked_matches l ON l.match_id=f.match_id JOIN matches m ON m.id=l.match_id
        JOIN competition_members a ON a.competition_id=f.competition_id AND a.account_id=l.host_id
        JOIN competition_members b ON b.competition_id=f.competition_id AND b.account_id=l.guest_id
        WHERE f.competition_id=? AND a.consent='accepted' AND b.consent='accepted' AND l.consent='accepted'
        AND l.disputed=0 AND m.status='completed' AND l.host_confirm=m.revision AND l.guest_confirm=m.revision
        AND m.rule_version=? AND ((f.slot_a=l.host_id AND f.slot_b=l.guest_id) OR (f.slot_b=l.host_id AND f.slot_a=l.guest_id))
        ORDER BY f.id""",(cid,RULE_VERSION))]

def replay(c,cid):
    if not c.in_transaction:raise RuntimeError("Trusted write transaction required")
    d=c.execute("SELECT * FROM competitions WHERE id=?",(cid,)).fetchone()
    if d is None or approved(d) is None:raise ValueError("Competition policy not approved")
    p=approved(d)
    fixtures=[dict(r) for r in c.execute("SELECT * FROM competition_fixtures WHERE competition_id=? ORDER BY id",(cid,))]
    members=[r[0] for r in c.execute("SELECT account_id FROM competition_members WHERE competition_id=? AND consent='accepted' ORDER BY account_id",(cid,))]
    facts=[r for r in observations(c,cid) if p.eligible(dict(d),r)]
    source=digest([fixtures,members,facts])
    last=c.execute("SELECT * FROM competition_runs WHERE competition_id=? AND generation=?",(cid,d["generation"])).fetchone()
    if last and last["source_digest"]==source and last["policy_digest"]==d["policy_digest"]:
        c.execute("UPDATE competitions SET dirty=0 WHERE id=?",(cid,));return d["generation"]
    settled,standings=p.settle(dict(d),fixtures,members,facts)
    fact_by_id={r["fixture_id"]:r for r in facts}
    settled=list(settled)
    if len(set(settled))!=len(settled) or not set(settled)<=set(fact_by_id):raise ValueError("Unconfirmed or duplicate fixture settlement")
    # No implicit progression: dependent fixtures cannot settle without predecessors.
    by_id={f["id"]:f for f in fixtures}
    for fid in settled:
        if any(x is not None and x not in settled for x in (by_id[fid]["predecessor_a"],by_id[fid]["predecessor_b"])):raise ValueError("Unsettled prerequisite fixture")
    if not isinstance(standings,dict) or not set(standings)<=set(members):raise ValueError("Unknown standing participant")
    generation=d["generation"]+1;receipts=[];rows=[]
    for fid in sorted(settled):
        r=fact_by_id[fid];winner=json.loads(r["state_json"])["winner"]
        if winner not in (0,1):raise ValueError("Missing winner")
        receipts.append((cid,generation,fid,r["match_id"],r["match_revision"],r["host_id"] if winner==0 else r["guest_id"]))
    for uid,(points,placement) in sorted(standings.items()):
        if integer(placement)<=0:raise ValueError("Invalid placement")
        rows.append((cid,generation,uid,integer(points),placement))
    c.execute("INSERT INTO competition_runs VALUES(?,?,?,?,?)",(cid,generation,source,d["policy_digest"],int(time.time())))
    c.executemany("INSERT INTO competition_results VALUES(?,?,?,?,?,?)",receipts)
    c.executemany("INSERT INTO competition_standings VALUES(?,?,?,?,?)",rows)
    c.execute("UPDATE competitions SET generation=?,dirty=0 WHERE id=?",(generation,cid))
    return generation

class Consent(BaseModel):
    model_config=ConfigDict(strict=True,extra="forbid")
    action:Literal["accept","decline","show","hide"]

def install(site,db,require,csrf_check):
    def own(c,cid,uid):
        d=c.execute("""SELECT d.*,m.consent,m.opt_in FROM competitions d JOIN competition_members m
          ON m.competition_id=d.id WHERE d.id=? AND m.account_id=?""",(cid,uid)).fetchone()
        if not d:raise HTTPException(404,"Competition not found")
        return d
    @site.get("/api/community/competitions")
    def listing(request:Request,page:int=Query(1,ge=1,le=100000)):
        uid=require(request)["id"]
        with db() as c:
            c.execute("BEGIN")
            total=c.execute("SELECT count(*) FROM competition_members WHERE account_id=?",(uid,)).fetchone()[0]
            items=[dict(id=r["id"],name=r["name"],kind=r["kind"],consent=r["consent"],status=availability(r))
                   for r in c.execute("""SELECT d.*,m.consent FROM competitions d JOIN competition_members m ON m.competition_id=d.id
                   WHERE m.account_id=? ORDER BY d.id LIMIT 25 OFFSET ?""",(uid,(page-1)*25))]
            return dict(items=items,total=total,page=page,policy="approved" if APPROVED_POLICIES else "pending_owner_approval")
    @site.get("/api/community/competitions/{cid}")
    def detail(request:Request,cid:str,page:int=Query(1,ge=1,le=100000)):
        uid=require(request)["id"]
        with db() as c:
            c.execute("BEGIN");d=own(c,cid,uid);status=availability(d)
            fixtures=[];standing=None
            if d["consent"]=="accepted":
                # Only the participant's own fixtures; no private opponent roster.
                for r in c.execute("""SELECT f.id,f.label,f.match_id,f.slot_a,f.slot_b,
                     f.predecessor_a,f.predecessor_b,m.status,l.consent,l.disputed,l.host_confirm,l.guest_confirm,m.revision
                     FROM competition_fixtures f LEFT JOIN linked_matches l ON l.match_id=f.match_id
                     LEFT JOIN matches m ON m.id=f.match_id WHERE f.competition_id=? AND (f.slot_a=? OR f.slot_b=?)
                     ORDER BY f.id LIMIT 25 OFFSET ?""",(cid,uid,uid,(page-1)*25)):
                    other=r["slot_b"] if r["slot_a"]==uid else r["slot_a"]
                    if other is not None and blocked(c,uid,other):continue
                    confirmed=r["status"]=="completed" and r["consent"]=="accepted" and not r["disputed"] and r["host_confirm"]==r["guest_confirm"]==r["revision"]
                    fixtures.append(dict(id=r["id"],label=r["label"],match_id=r["match_id"],confirmed=confirmed,
                        prepared=True,predecessors=[x for x in (r["predecessor_a"],r["predecessor_b"]) if x is not None]))
                if status=="available":
                    r=c.execute("SELECT points,placement FROM competition_standings WHERE competition_id=? AND generation=? AND account_id=?",(cid,d["generation"],uid)).fetchone()
                    standing=dict(r) if r else None
            return dict(id=cid,name=d["name"],kind=d["kind"],status=status,consent=d["consent"],opt_in=bool(d["opt_in"]),fixtures=fixtures,standing=standing)
    @site.post("/api/community/competitions/{cid}/consent")
    def consent(request:Request,cid:str,body:Consent):
        a=require(request);uid=a["id"];csrf_check(request,request.headers.get("x-csrf-token",""),a)
        with db() as c:
            c.execute("BEGIN IMMEDIATE");d=own(c,cid,uid)
            if body.action in ("accept","decline"):
                desired="accepted" if body.action=="accept" else "declined"
                if d["consent"]==desired:return dict(consent=desired,opt_in=bool(d["opt_in"]))
                if d["consent"]!="invited":raise HTTPException(409,"Invitation already decided; withdrawal policy not approved")
                c.execute("UPDATE competition_members SET consent=? WHERE competition_id=? AND account_id=?",(desired,cid,uid))
                return dict(consent=desired,opt_in=False)
            value=body.action=="show"
            if value and (d["consent"]!="accepted" or availability(d)!="available" or not c.execute("SELECT public_profile FROM accounts WHERE id=?",(uid,)).fetchone()[0]):raise HTTPException(409,"Available competition standing and public profile required")
            c.execute("UPDATE competition_members SET opt_in=? WHERE competition_id=? AND account_id=?",(int(value),cid,uid))
            return dict(consent=d["consent"],opt_in=value)
    @site.get("/api/community/competitions/{cid}/standings")
    def standings(request:Request,cid:str,page:int=Query(1,ge=1,le=100000)):
        uid=require(request)["id"]
        with db() as c:
            c.execute("BEGIN");d=own(c,cid,uid);status=availability(d)
            if status!="available" or d["consent"]!="accepted":return dict(status=status,items=[],total=0,page=page)
            join=""" FROM competition_standings s JOIN accounts a ON a.id=s.account_id JOIN competition_members m
               ON m.competition_id=s.competition_id AND m.account_id=s.account_id
               WHERE s.competition_id=? AND s.generation=? AND a.public_profile=1 AND m.opt_in=1 AND m.consent='accepted'
               AND NOT EXISTS(SELECT 1 FROM blocks WHERE (owner_id=? AND target_id=a.id) OR (target_id=? AND owner_id=a.id))"""
            args=(cid,d["generation"],uid,uid)
            total=c.execute("SELECT count(*)"+join,args).fetchone()[0]
            items=[dict(r) for r in c.execute("SELECT a.id,a.display_name,s.points,s.placement"+join+" ORDER BY s.placement,a.id LIMIT 25 OFFSET ?",args+((page-1)*25,))]
            return dict(status=status,items=items,total=total,page=page)
