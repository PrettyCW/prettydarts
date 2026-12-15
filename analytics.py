"""Owner-scoped X01 analytics. All metrics are derived from current visit facts."""
from collections import Counter, defaultdict, deque
from datetime import date, datetime, timedelta
from functools import lru_cache
import json
import statistics
from typing import Literal
from zoneinfo import ZoneInfo
from fastapi import HTTPException, Query, Request
from x01 import Rules, LegState, SEGMENTS, DOUBLES, checkout_routes

WINDOWS=(5,10,20,50,100,250)
BINS=((0,0),(1,59),(60,79),(80,99),(100,119),(120,139),(140,179),(180,180))

def ratio(n,d,scale=1):
    return round(scale*n/d,2) if d else None

def average(visits):
    known=[v for v in visits if v["dart_count"] is not None]
    return ratio(sum(v["credited"] for v in known),sum(v["dart_count"] for v in known),3)

def prefix(leg,n,rules):
    """Exact credited prefix, or None when coverage is insufficient."""
    remaining=n
    points=0
    for v in leg:
        count=v["dart_count"]
        if count is None:return None
        if remaining>=count:
            points+=v["credited"];remaining-=count
        else:
            if v["bust"] or v["credited"]==0:
                pass
            elif v["darts"] is not None:
                opened=v["before"]["opened"]
                for d in v["darts"][:remaining]:
                    if d in DOUBLES:opened=True
                    if opened:points+=SEGMENTS[d]
            else:return None
            remaining=0
        if remaining==0:return points
    return None

@lru_cache(maxsize=8192)
def can_finish(start,in_rule,out_rule,left,opened):
    return bool(checkout_routes(Rules(start,in_rule,out_rule),LegState(left,opened),limit=1))

def known_finish(r,v):
    b=v["before"]
    return can_finish(r["start"],r["in_rule"],r["out_rule"],b["remaining"],b["opened"])

def load(c,owner,start,in_rule,out_rule,source,opponent,*,recent_eligible=None,scope=None):
    records=[]
    order="DESC" if recent_eligible is not None else "ASC"
    rows=c.execute(f"""SELECT * FROM matches WHERE owner_id=? AND status='completed'
      AND game_mode=? AND (?='all' OR source=?) ORDER BY coalesce(played_at,created_at) {order},id {order}""",(owner,str(start),source,source))
    eligible_count=0
    for row in rows:
        if source!="all" and row["source"]!=source:continue
        if not row["state_json"]:continue
        state=json.loads(row["state_json"])
        r=state["rules"]["x01"]
        if (r["in_rule"],r["out_rule"])!=(in_rule,out_rule):continue
        names=json.loads(row["names_json"] or "[]")
        if opponent and not any(opponent.casefold()==x.casefold() for x in names[1:]):continue
        if recent_eligible is not None and (row["summary_json"] is not None or (len(names)>1)!=(scope=="competitive")):continue
        m=dict(id=row["id"],played_at=row["played_at"] if row["played_at"] is not None else row["created_at"],
               source=row["source"],rules=r,names=names,state=state,summary=json.loads(row["summary_json"]) if row["summary_json"] else None,legs=[])
        if m["summary"] is None:
            grouped={}
            for v in c.execute("SELECT player,leg,set_number,before_json,result_json FROM visits WHERE match_id=? AND undone_at IS NULL ORDER BY id",(row["id"],)):
                before=json.loads(v["before_json"])
                result=json.loads(v["result_json"])
                leg=grouped.setdefault(v["leg"],dict(index=v["leg"],starter=before["starter"],winner=None,visits=[],set_number=v["set_number"]))
                if v["player"]==0:leg["visits"].append(result["visit"])
                if result["leg_winner"] is not None:leg["winner"]=result["leg_winner"]
            m["legs"]=[leg for leg in grouped.values() if leg["winner"] is not None]
        records.append(m)
        if recent_eligible is not None:
            eligible_count+=sum(bool(l["visits"]) and all(v["dart_count"] is not None for v in l["visits"]) for l in m["legs"])
            if eligible_count>=recent_eligible:break
    return list(reversed(records)) if recent_eligible is not None else records

def windows(items,period,n,lo=None,hi=None,prev_lo=None):
    if period=="last":return items[-n:],items[max(0,len(items)-2*n):max(0,len(items)-n)]
    if period=="lifetime":return items,[]
    return ([i for i in items if lo<=i["played_at"]<hi],
            [i for i in items if prev_lo<=i["played_at"]<lo])

def bounds(period,tz,after=None,before=None,now=None):
    today=(now or datetime.now(tz)).astimezone(tz).date()
    end=today+timedelta(days=1)
    if period=="week":start=today-timedelta(days=today.weekday())
    elif period=="month":start=today.replace(day=1)
    elif period=="year":start=today.replace(month=1,day=1)
    elif period=="custom":
        if after is None or before is None or after>before:raise HTTPException(422,"Choose a valid inclusive date range")
        start=after;end=before+timedelta(days=1)
    else:return None,None,None
    prev=start-(end-start)
    return tuple(int(datetime.combine(d,datetime.min.time(),tzinfo=tz).timestamp()) for d in (start,end,prev))

def flatten(matches):
    return [dict(**leg,match_id=m["id"],played_at=m["played_at"],source=m["source"],rules=m["rules"],competitive=len(m["names"])>1)
            for m in matches for leg in m["legs"]]

def tally(legs,matches):
    visits=[v for l in legs for v in l["visits"]]
    known=[v for v in visits if v["dart_count"] is not None]
    darts=sum(v["dart_count"] for v in known)
    points=sum(v["credited"] for v in known)
    finishes=[v for v in visits if v["checkout"]]
    tries=[v for v in visits if v["checkout_attempts"] is not None]
    attempts=sum(v["checkout_attempts"] for v in tries)
    eligible=sum(known_finish(l["rules"],v) for l in legs for v in l["visits"])
    phase=[v for l in legs for v in l["visits"] if v["before"]["remaining"]>(170 if l["rules"]["out_rule"]=="double" else 180)]
    segments=Counter()
    positions=[dict(throws=0,hits=0,points=0) for _ in range(3)]
    for v in visits:
        for i,s in enumerate(v["darts"] or []):
            segments[s]+=1
            t=positions[i];t["throws"]+=1;t["hits"]+=s!="MISS";t["points"]+=SEGMENTS[s]
    for t in positions:
        t["hit_pct"]=ratio(t["hits"],t["throws"],100)
        t["raw_ppd"]=ratio(t["points"],t["throws"])
    exact=sum(segments.values())
    prefix_stats={}
    for n in (3,9,12):
        vals=[p for l in legs if (p:=prefix(l["visits"],n,l["rules"])) is not None]
        prefix_stats[str(n)]=dict(average=ratio(sum(vals),n*len(vals),3),legs=len(vals))
    complete_wins=[l for l in legs if l["winner"]==0 and l["visits"] and all(v["dart_count"] is not None for v in l["visits"])]
    win_darts=[sum(v["dart_count"] for v in l["visits"]) for l in complete_wins]
    competitive=[l for l in legs if l["competitive"]]
    comp_matches=[m for m in matches if len(m["names"])>1]
    full=[v["credited"] for v in visits if v["dart_count"]==3]
    starts=[v["before"]["remaining"] for v in finishes]
    distribution=[dict(label=str(lo) if lo==hi else f"{lo}–{hi}",count=sum(lo<=v["credited"]<=hi for v in visits)) for lo,hi in BINS]
    thresholds={str(n):dict(count=sum(v["credited"]>=n for v in visits),per100=ratio(sum(v["credited"]>=n for v in visits),len(visits),100)) for n in (100,140,180)}
    wins=sum(l["winner"]==0 for l in competitive)
    match_wins=sum(m["state"]["winner"]==0 for m in comp_matches)
    set_wins=sum(m["state"]["set_wins"][0] for m in comp_matches)
    total_sets=sum(sum(m["state"]["set_wins"]) for m in comp_matches)
    streak=best=0
    for m in comp_matches:
        if m["state"]["winner"]==0:streak+=1;best=max(best,streak)
        else:streak=0
    return dict(matches=len(matches),legs=len(legs),visits=len(visits),known_visits=len(known),known_darts=darts,
        credited_points=sum(v["credited"] for v in visits),known_count_points=points,exact_darts=exact,
        ppd=ratio(points,darts),average=ratio(points,darts,3),prefix=prefix_stats,
        scoring_average=average(phase),scoring_visits=len(phase),distribution=distribution,thresholds=thresholds,
        busts=sum(v["bust"] for v in visits),bust_rate=ratio(sum(v["bust"] for v in visits),len(visits),100),
        consistency=round(statistics.pstdev(full),2) if full else None,consistency_visits=len(full),
        winning_legs=len(complete_wins),darts_per_win=ratio(sum(win_darts),len(win_darts)),
        checkout_pct=ratio(sum(v["checkout"] for v in tries),attempts,100),checkout_attempts=attempts,
        attempt_known_visits=len(tries),checkout_count=len(finishes),checkout_eligible_visits=eligible,
        checkout_visit_pct=ratio(len(finishes),eligible,100),highest_checkout=max(starts,default=None),
        average_checkout=ratio(sum(starts),len(starts)),checkouts_100=sum(n>=100 for n in starts),
        finish_counts={str(n):sum(v["dart_count"]==n for v in finishes) for n in (1,2,3)},
        segments=[dict(segment=s,hits=n,pct=ratio(n,exact,100)) for s,n in sorted(segments.items(),key=lambda x:(-x[1],x[0]))],
        positions=positions,target_accuracy=None,target_known_darts=0,
        competitive_matches=len(comp_matches),match_wins=match_wins,match_win_pct=ratio(match_wins,len(comp_matches),100),
        competitive_legs=len(competitive),leg_wins=wins,leg_win_pct=ratio(wins,len(competitive),100),leg_differential=2*wins-len(competitive),
        sets=total_sets,set_wins=set_wins,set_win_pct=ratio(set_wins,total_sets,100),
        started_legs=sum(l["starter"]==0 for l in competitive),
        starter_win_pct=ratio(sum(l["winner"]==0 and l["starter"]==0 for l in competitive),sum(l["starter"]==0 for l in competitive),100),
        nonstarter_win_pct=ratio(sum(l["winner"]==0 and l["starter"]!=0 for l in competitive),sum(l["starter"]!=0 for l in competitive),100),
        current_win_streak=streak,best_win_streak=best)

def summary_metrics(records):
    ss=[m["summary"] for m in records]
    known=[s for s in ss if s["points"] is not None and s["darts"] is not None and s["darts"]>0]
    darts=sum(s["darts"] for s in known);points=sum(s["points"] for s in known)
    results=Counter(s["result"] for s in ss)
    return dict(matches=len(ss),known_matches=len(known),points=points,darts=darts,average=ratio(points,darts,3),
                ppd=ratio(points,darts),results=dict(results))

def records_for(matches,legs):
    def item(m,v):return dict(value=v,match_id=m["id"],played_at=m["played_at"],source=m["source"])
    candidates=defaultdict(list)
    for m in matches:
        visits=[v for l in m["legs"] for v in l["visits"]]
        if len(m["legs"])>=3 and visits and all(v["dart_count"] is not None for v in visits):
            a=average(visits)
            if a is not None:candidates["best_match_average"].append(item(m,a))
        candidates["most_180s"].append(item(m,sum(v["credited"]==180 for v in visits)))
    for l in legs:
        m=dict(id=l["match_id"],played_at=l["played_at"],source=l["source"])
        v=l["visits"]
        for finish in (x for x in v if x["checkout"]):candidates["highest_checkout"].append(item(m,finish["before"]["remaining"]))
        if v and all(x["dart_count"] is not None for x in v):
            a=average(v)
            if a is not None:candidates["best_leg_average"].append(item(m,a))
            if l["winner"]==0:candidates["fewest_winning_leg_darts"].append(item(m,sum(x["dart_count"] for x in v)))
    return {k:(min(v,key=lambda x:x["value"]) if k=="fewest_winning_leg_darts" else max(v,key=lambda x:x["value"])) for k,v in candidates.items()}

def report(records,period="last",unit="match",n=20,lo=None,hi=None,prev_lo=None):
    detailed=[m for m in records if m["summary"] is None]
    summaries=[m for m in records if m["summary"] is not None]
    all_legs=flatten(detailed)
    if unit=="match":
        current,prior=windows(detailed,period,n,lo,hi,prev_lo)
        legs=flatten(current);prevlegs=flatten(prior)
    else:
        legs,prevlegs=windows(all_legs,period,n,lo,hi,prev_lo)
        # Match results are not attributed to partial leg windows.
        current=[];prior=[]
    sm,ps=windows(summaries,period,n,lo,hi,prev_lo) if unit=="match" else ([],[])
    result=tally(legs,current);previous=tally(prevlegs,prior);lifetime=tally(all_legs,detailed)
    trend=deque(maxlen=100)
    units=detailed if unit=="match" else all_legs
    selected=current if unit=="match" else legs
    selected_keys={x["id"] if unit=="match" else (x["match_id"],x["index"]) for x in selected}
    rolling=deque()
    rp=rd=0
    for m in units:
        ident=m["id"] if unit=="match" else (m["match_id"],m["index"])
        vv=(v for l in m["legs"] for v in l["visits"]) if unit=="match" else iter(m["visits"])
        points=darts=0
        for v in vv:
            if v["dart_count"] is not None:
                points+=v["credited"];darts+=v["dart_count"]
        rolling.append((points,darts));rp+=points;rd+=darts
        if len(rolling)>n:
            p,d=rolling.popleft();rp-=p;rd-=d
        if ident in selected_keys:
            trend.append(dict(match_id=m["id"] if unit=="match" else m["match_id"],leg=None if unit=="match" else m["index"]+1,
                played_at=m["played_at"],average=ratio(points,darts,3),rolling=ratio(rp,rd,3)))
    delta=None if result["average"] is None or previous["average"] is None else round(result["average"]-previous["average"],2)
    return dict(current=result,previous=previous,lifetime=lifetime,average_change=delta,
        summary_only=summary_metrics(sm),summary_previous=summary_metrics(ps),summary_lifetime=summary_metrics(summaries),
        records=records_for(detailed,all_legs),trend=list(trend),trend_total=len(selected),unit=unit,period=period,window=n)

def install(site,db,require):
    @site.get("/api/stats")
    def stats(request:Request,start:int=Query(501,ge=2,le=10001),
              in_rule:Literal["straight","double"]="straight",out_rule:Literal["straight","double","master"]="double",
              source:Literal["all","live","manual_detail","manual_summary"]="all",
              opponent:str=Query("",max_length=50),period:Literal["last","lifetime","week","month","year","custom"]="last",
              unit:Literal["match","leg"]="match",n:int=20,after:date|None=None,before:date|None=None):
        a=require(request)
        if n not in WINDOWS:raise HTTPException(422,"Invalid rolling window")
        tz=ZoneInfo(a["timezone"])
        lo,hi,prev=bounds(period,tz,after,before)
        with db() as c:
            c.execute("BEGIN")
            rows=load(c,a["id"],start,in_rule,out_rule,source,opponent)
        result=report(rows,period,unit,n,lo,hi,prev)
        result["filters"]=dict(start=start,in_rule=in_rule,out_rule=out_rule,source=source,opponent=opponent,timezone=a["timezone"])
        return result
