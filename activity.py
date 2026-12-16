"""Owner-scoped activity and compatible practice statistics for the unified Stats hub."""
import json
from collections import deque
from typing import Literal
from fastapi import HTTPException, Query, Request
from practice import CATALOG, VERSION, Create, configuration, metrics, rank_value
from live import encode
from history import metadata

CATEGORIES=("all","x01","count_up","cricket","cutthroat","clock","practice")
GAME_NAMES={"count_up":"Count Up","cricket":"Cricket","cutthroat":"Cutthroat Cricket","clock":"Around the Clock"}

def activity_row(row):
    item=dict(kind=row["kind"],id=row["id"],game=row["game"],status=row["status"],dart_type=row["dart_type"],played_at=row["played_at"],source=row["source"])
    s=json.loads(row["state_json"] or "{}")
    if row["kind"]=="practice":
        drill=row["game"];conf=json.loads(row["config_json"])
        m=metrics(drill,conf,s);value,direction,label=rank_value(drill,conf,s)
        item.update(name=CATALOG[drill][0],category="practice",metrics=m,record_value=value,record_label=label,config=conf,version=row["version"])
    else:
        game=row["game"]
        item.update(name=(game+" X01") if game.isdigit() else GAME_NAMES.get(game,game),category="x01" if game.isdigit() else game,names=json.loads(row["names_json"] or "[]"))
        if row["summary_json"]:
            summary=json.loads(row["summary_json"])
            item.update(points=summary.get("points"),darts=summary.get("darts"),summary=True)
        elif game in GAME_NAMES and s.get("players"):
            p=s["players"][0]
            item.update(points=p.get("score") if game!="clock" else None,darts=p.get("darts"),visits=p.get("visits"),rounds=s["rules"].get("rounds"))
        elif s.get("leg_wins"):
            item.update(legs_won=s["leg_wins"][0],legs=s.get("completed_legs"))
    return item

def ratio(a,b,k=1):return round(a/b*k,2) if b else None

class PracticeTotals:
    def __init__(self):
        self.sessions=self.darts=self.points=self.score=self.hits=self.targets=self.successes=self.attempts=0
        self.best=None;self.best_session=None;self.exact=self.finish_darts=0
    def add(self,m,value,direction,session=None):
        self.sessions+=1;self.darts+=m["throws"];self.points+=m["points"];self.score+=m["score"]
        self.hits+=m["hits"];self.targets+=m["target_throws"];self.successes+=m["successes"];self.attempts+=m["attempts"]
        self.exact+=m["exact_darts"]
        # The underlying state supplies integer finishing counts, not rounded averages.
        self.finish_darts+=m.get("finish_darts",0)
        if self.best is None or (value<self.best if direction=="min" else value>self.best):
            self.best=value;self.best_session=session
    def remove(self,m):
        self.sessions-=1;self.darts-=m["throws"];self.points-=m["points"];self.score-=m["score"]
        self.hits-=m["hits"];self.targets-=m["target_throws"];self.successes-=m["successes"];self.attempts-=m["attempts"]
        self.exact-=m["exact_darts"];self.finish_darts-=m.get("finish_darts",0)
    def result(self):
        return dict(sessions=self.sessions,darts=self.darts,points=self.points,average=ratio(self.points,self.darts,3),
            mean_score=ratio(self.score,self.sessions),target_pct=ratio(self.hits,self.targets,100),success_pct=ratio(self.successes,self.attempts,100),
            target_throws=self.targets,attempts=self.attempts,best=self.best,best_session=self.best_session,
            exact_darts=self.exact,hits=self.hits,successes=self.successes,
            darts_per_finish=ratio(self.finish_darts,self.successes),darts_per_session=ratio(self.darts,self.sessions))

def practice_progress(current,previous,metric):
    denominator={"average":"darts","target_pct":"target_throws","success_pct":"attempts",
                 "mean_score":"sessions","darts_per_session":"sessions"}[metric]
    a,b=current[metric],previous[metric]
    return dict(metric=metric,direction="min" if metric=="darts_per_session" else "max",
                sample_key=denominator,current=a,previous=b,
                current_n=current[denominator],previous_n=previous[denominator],
                change=round(a-b,2) if a is not None and b is not None else None)

def install(site,db,require):
    @site.get("/api/activity")
    def activity(request:Request,category:Literal["all","x01","count_up","cricket","cutthroat","clock","practice"]="all",
        dart_type:Literal["all","unspecified","bar","metal"]="all",status:Literal["active","completed","abandoned"]|None=None,
        drill:str|None=None,source:Literal["live","manual_detail","manual_summary"]|None=None,
        start:int|None=None,q:str=Query("",max_length=100),after:int|None=None,before:int|None=None,
        page:int=Query(1,ge=1,le=1000000),limit:int=Query(25,ge=1,le=100)):
        a=require(request);owner=a["id"]
        if drill is not None and drill not in CATALOG:raise HTTPException(422,"Unknown drill")
        m=["owner_id=?","status!='legacy'"];p=["owner_id=?"];mv=[owner];pv=[owner]
        if category=="practice":m.append("0")
        elif category=="x01":m.append("game_mode GLOB '[0-9]*'");p.append("0")
        elif category=="count_up":m.append("game_mode='count_up'");p.append("drill='P02'")
        elif category!="all":m.append("game_mode=?");mv.append(category);p.append("0")
        if drill is not None:m.append("0");p.append("drill=?");pv.append(drill)
        if start is not None:m.append("game_mode=?");mv.append(str(start));p.append("0")
        if source is not None:m.append("source=?");mv.append(source);p.append("0")
        if q:m.append("instr(lower(names_json),lower(?))>0");mv.append(q);p.append("0")
        for column,value in (("dart_type",None if dart_type=="all" else dart_type),("status",status)):
            if value is not None:m.append(column+"=?");p.append(column+"=?");mv.append(value);pv.append(value)
        for operator,value in ((">=",after),("<",before)):
            if value is not None:
                m.append("coalesce(played_at,created_at)"+operator+"?");p.append("created_at"+operator+"?");mv.append(value);pv.append(value)
        mw=" AND ".join(m);pw=" AND ".join(p)
        with db() as c:
            c.execute("BEGIN")
            total=c.execute("SELECT (SELECT count(*) FROM matches WHERE "+mw+")+(SELECT count(*) FROM practice_attempts WHERE "+pw+")",mv+pv).fetchone()[0]
            # Sort narrow rows first; fetch only one page of state payloads.
            query="SELECT 'match' kind,id,coalesce(played_at,created_at) played_at FROM matches WHERE "+mw+" UNION ALL SELECT 'practice' kind,id,created_at played_at FROM practice_attempts WHERE "+pw+" ORDER BY played_at DESC,kind,id DESC LIMIT ? OFFSET ?"
            keys=c.execute(query,mv+pv+[limit,(page-1)*limit]).fetchall()
            items=[]
            for k in keys:
                if k["kind"]=="match":
                    row=c.execute("SELECT 'match' kind,id,game_mode game,status,dart_type,coalesce(played_at,created_at) played_at,source,state_json,names_json,summary_json FROM matches WHERE owner_id=? AND id=?",(owner,k["id"])).fetchone()
                else:
                    row=c.execute("SELECT 'practice' kind,id,drill game,status,dart_type,created_at played_at,'practice' source,state_json,config_json,version FROM practice_attempts WHERE owner_id=? AND id=?",(owner,k["id"])).fetchone()
                items.append(activity_row(row))
            # Completed counts are grouped by actual mode; practice P02 remains practice.
            equipment="" if dart_type=="all" else " AND dart_type=?"
            args=[owner]+([] if dart_type=="all" else [dart_type])
            modes={};drills={}
            for row in c.execute("SELECT game_mode,count(*) n FROM matches WHERE owner_id=? AND status='completed'"+equipment+" GROUP BY game_mode",args):
                mode="x01" if row["game_mode"].isdigit() else row["game_mode"]
                modes[mode]=modes.get(mode,0)+row["n"]
            for row in c.execute("SELECT drill,count(*) n FROM practice_attempts WHERE owner_id=? AND status='completed'"+equipment+" GROUP BY drill",args):
                drills[row["drill"]]=row["n"]
            # X01 stats open on the rules of the latest finished game, so it is never filtered out.
            row=c.execute("SELECT game_mode,state_json FROM matches WHERE owner_id=? AND status='completed' AND game_mode GLOB '[0-9]*'"+equipment+" ORDER BY coalesce(played_at,created_at) DESC,id DESC LIMIT 1",args).fetchone()
            latest=None
            if row:
                state=json.loads(row["state_json"] or "{}");rules=(state.get("rules") or {}).get("x01") or {}
                latest=dict(start=int(row["game_mode"]),**{k:rules[k] for k in ("in_rule","out_rule") if k in rules})
        return dict(items=items,total=total,page=page,limit=limit,completed_matches=modes,completed_practice=drills,latest_x01=latest)

    @site.get("/api/count-up")
    def count_up(request:Request,dart_type:Literal["all","unspecified","bar","metal"]="all"):
        owner=require(request)["id"];games=[]
        with db() as c:
            c.execute("BEGIN")
            for row in c.execute("SELECT id,coalesce(played_at,created_at) played_at,dart_type,state_json FROM matches WHERE owner_id=? AND game_mode='count_up' AND status='completed' AND (?='all' OR dart_type=?)",(owner,dart_type,dart_type)):
                state=json.loads(row["state_json"] or "{}")
                if not state.get("players"):continue
                p=state["players"][0]
                games.append(dict(kind="match",id=row["id"],played_at=row["played_at"],dart_type=row["dart_type"],score=p["score"],darts=p["darts"],rounds=state["rules"]["rounds"]))
            for row in c.execute("SELECT id,completed_at,dart_type,state_json,config_json FROM practice_attempts WHERE owner_id=? AND drill='P02' AND status='completed' AND (?='all' OR dart_type=?)",(owner,dart_type,dart_type)):
                m=metrics("P02",json.loads(row["config_json"]),json.loads(row["state_json"]))
                games.append(dict(kind="practice",id=row["id"],played_at=row["completed_at"],dart_type=row["dart_type"],score=m["points"],darts=m["throws"],rounds=10))
        games.sort(key=lambda g:(g["played_at"],g["kind"],g["id"]))
        return dict(games=games)

    @site.get("/api/practice-stats")
    def practice_stats(request:Request,drill:str="P02",attempt:int|None=None,
        dart_type:Literal["all","unspecified","bar","metal"]="all",n:int=20,career:bool=False):
        a=require(request)
        if drill not in CATALOG or n not in (5,10,20,50,100,250):raise HTTPException(422,"Invalid drill or window")
        with db() as c:
            c.execute("BEGIN")
            if attempt is not None:
                r=c.execute("SELECT drill,version,config_json FROM practice_attempts WHERE owner_id=? AND id=?",(a["id"],attempt)).fetchone()
                if not r:raise HTTPException(404,"Practice attempt not found")
                drill,version,conf=r["drill"],r["version"],r["config_json"]
            else:
                # Most recent completed compatible configuration, or standard default.
                r=c.execute("SELECT version,config_json FROM practice_attempts WHERE owner_id=? AND drill=? AND status='completed' AND (?='all' OR dart_type=?) ORDER BY completed_at DESC,id DESC LIMIT 1",(a["id"],drill,dart_type,dart_type)).fetchone()
                version=r["version"] if r else VERSION
                conf=r["config_json"] if r else encode(configuration(Create(key="activity-default",drill=drill))) if drill!="CUSTOM" else None
            # Configuration choices are representatives of distinct saved rules, never synthetic attempts.
            choices=[]
            for row in c.execute("""SELECT id,version,config_json,n FROM (
                SELECT id,version,config_json,completed_at,
                       count(*) OVER (PARTITION BY version,config_json) n,
                       row_number() OVER (PARTITION BY version,config_json ORDER BY completed_at DESC,id DESC) rn
                FROM practice_attempts WHERE owner_id=? AND drill=? AND status='completed'
                AND (?='all' OR dart_type=?))
                WHERE rn=1 ORDER BY completed_at DESC,id DESC LIMIT 101""",(a["id"],drill,dart_type,dart_type)):
                choices.append(dict(attempt=row["id"],version=row["version"],config=json.loads(row["config_json"]),sessions=row["n"]))
            more_configs=len(choices)>100
            choices=choices[:100]
            if conf is None:return dict(drill=drill,name=CATALOG[drill][0],config=None,version=version,dart_type=dart_type,current=PracticeTotals().result(),previous=PracticeTotals().result(),lifetime=PracticeTotals().result(),recent=[],trend=[],record_label=None,configurations=choices,more_configurations=more_configs,metric=None)
            config=json.loads(conf);lifetime=PracticeTotals();recent=deque(maxlen=max(2*n,50));label=None
            trend=deque(maxlen=50);rolling=deque(maxlen=n);roll=PracticeTotals()
            kind=CATALOG[drill][3]
            metric=("mean_score" if drill=="P07" else "darts_per_session" if drill in ("P08","P18","P12","P25")
                else "success_pct" if kind=="checkout" else "average" if kind=="points" or kind=="custom" and config.get("scoring")=="points" else "target_pct")
            selected_attempt=next((x["attempt"] for x in choices if x["version"]==version and x["config"]==config),attempt)
            for row in c.execute("SELECT id,created_at,completed_at,state_json,dart_type FROM practice_attempts WHERE owner_id=? AND drill=? AND version=? AND config_json=? AND status='completed' AND (?='all' OR dart_type=?) ORDER BY completed_at,id",(a["id"],drill,version,conf,dart_type,dart_type)):
                state=json.loads(row["state_json"]);m=metrics(drill,config,state);value,direction,label=rank_value(drill,config,state)
                m["finish_darts"]=state["finish_darts"]
                session=dict(id=row["id"],played_at=row["completed_at"],dart_type=row["dart_type"],record_value=value)
                lifetime.add(m,value,direction,session);recent.append((m,value,direction,session))
                if len(rolling)==n:roll.remove(rolling[0][0])
                rolling.append((m,value,direction,session));roll.add(m,value,direction,session)
                # Rolling PB is not used; only subtractable sufficient facts drive the chart.
                single=PracticeTotals();single.add(m,value,direction,session)
                sr=single.result();rrr=roll.result()
                trend.append(dict(**session,individual=sr[metric],rolling=rrr[metric],
                    sessions=rrr["sessions"],darts=rrr["darts"],exact_darts=rrr["exact_darts"],
                    target_throws=rrr["target_throws"],attempts=rrr["attempts"]))
            current=PracticeTotals();previous=PracticeTotals();rr=list(recent)
            for entry in rr[-n:]:current.add(*entry)
            for entry in rr[-2*n:-n]:previous.add(*entry)
            size=50 if career else min(n,50)
            progress=practice_progress(current.result(),previous.result(),metric)
            return dict(drill=drill,name=CATALOG[drill][0],config=config,version=version,dart_type=dart_type,
                current=current.result(),previous=previous.result(),lifetime=lifetime.result(),record_label=label,
                configurations=choices,more_configurations=more_configs,selected_attempt=selected_attempt,metric=metric,progress=progress,
                recent=[dict(**session,metrics=m) for m,_,_,session in rr[-size:]],
                trend=list(trend)[-size:],window=n)
