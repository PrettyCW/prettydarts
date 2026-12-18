"""Owner-scoped X01 analytics. All metrics are derived from current visit facts."""
from collections import Counter, defaultdict, deque
from datetime import date, datetime, timedelta
from functools import lru_cache
import json
import statistics
from typing import Literal
from zoneinfo import ZoneInfo
from fastapi import HTTPException, Query, Request
from x01 import Rules, LegState, SEGMENTS, DOUBLES, RULE_VERSION, checkout_routes, base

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

def iter_records(c,owner,start,in_rule,out_rule,source,opponent,*,recent_eligible=None,scope=None,dart_type="all",rule_version=None):
    order="DESC" if recent_eligible is not None else "ASC"
    rows=c.execute(f"""SELECT * FROM matches WHERE owner_id=? AND status='completed'
      AND game_mode=? AND (? IS NULL OR rule_version=?) AND (?='all' OR source=?) AND (?='all' OR dart_type=?) ORDER BY coalesce(played_at,created_at) {order},id {order}""",(owner,str(start),rule_version,rule_version,source,source,dart_type,dart_type))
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
               source=row["source"],dart_type=row["dart_type"],rules=r,names=names,state=state,summary=json.loads(row["summary_json"]) if row["summary_json"] else None,legs=[])
        if m["summary"] is None:
            grouped={}
            for v in c.execute("SELECT player,leg,set_number,before_json,result_json FROM visits WHERE match_id=? AND undone_at IS NULL ORDER BY id",(row["id"],)):
                before=json.loads(v["before_json"])
                result=json.loads(v["result_json"])
                leg=grouped.setdefault(v["leg"],dict(index=v["leg"],starter=before["starter"],winner=None,visits=[],set_number=v["set_number"]))
                if v["player"]==0:leg["visits"].append(result["visit"])
                if result["leg_winner"] is not None:leg["winner"]=result["leg_winner"]
            m["legs"]=[leg for leg in grouped.values() if leg["winner"] is not None]
        yield m
        if recent_eligible is not None:
            eligible_count+=sum(bool(l["visits"]) and all(v["dart_count"] is not None for v in l["visits"]) for l in m["legs"])
            if eligible_count>=recent_eligible:break
    

def load(c,owner,start,in_rule,out_rule,source,opponent,*,recent_eligible=None,scope=None,dart_type="all"):
    records=list(iter_records(c,owner,start,in_rule,out_rule,source,opponent,recent_eligible=recent_eligible,scope=scope,dart_type=dart_type))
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
    return [dict(**leg,match_id=m["id"],played_at=m["played_at"],source=m["source"],rules=m["rules"],competitive=len(m["names"])>1,dart_type=m.get("dart_type","unspecified"))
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



class CheckoutFacts:
    """Bounded checkout facts. Confirmed finish is not declared dart intent."""
    def __init__(self):
        self.counts=Counter()
        self.scores=defaultdict(Counter)
        self.segments=Counter()
        self.recent=deque(maxlen=20)
        self.highest=None
        self.shortest=None

    def visit(self,leg,v,index,eligible):
        if eligible:
            score=v["before"]["remaining"]
            s=self.scores[score]
            s["eligible"]+=1
            s["finishes"]+=int(v["checkout"])
            if v["checkout_attempts"] is not None:
                s["declared_visits"]+=1
                s["attempts"]+=v["checkout_attempts"]
                s["declared_finishes"]+=int(v["checkout"])
        if not v["checkout"]:return
        self.counts["finishes"]+=1
        segment=v.get("finishing_segment")
        segment=base(segment) if segment else segment
        if segment in SEGMENTS and segment!="MISS":
            self.segments[segment]+=1
            self.counts["known_segments"]+=1
            self.counts["double_finishes"]+=int(segment in DOUBLES)
        else:segment=None
        count=v["dart_count"]
        self.counts["known_counts"]+=int(count is not None)
        row=dict(match_id=leg["match_id"],played_at=leg["played_at"],source=leg["source"],
                 dart_type=leg.get("dart_type","unspecified"),leg=leg["index"]+1,
                 set_number=leg["set_number"]+1,visit=index,
                 score=v["before"]["remaining"],segment=segment,darts=count,
                 attempts=v["checkout_attempts"],granularity=v["source"])
        self.recent.append(row)
        if self.highest is None or row["score"]>self.highest["score"]:self.highest=row
        if count is not None and (self.shortest is None or count<self.shortest["darts"]):self.shortest=row

    def merge(self,other):
        self.counts.update(other.counts)
        self.segments.update(other.segments)
        for score,c in other.scores.items():self.scores[score].update(c)
        self.recent.extend(other.recent)
        if other.highest is not None and (self.highest is None or other.highest["score"]>self.highest["score"]):
            self.highest=other.highest
        if other.shortest is not None and (self.shortest is None or other.shortest["darts"]<self.shortest["darts"]):
            self.shortest=other.shortest

    def result(self):
        c=self.counts
        def score_row(score,s):
            return dict(score=score,eligible=s["eligible"],finishes=s["finishes"],
                        visit_pct=ratio(s["finishes"],s["eligible"],100),
                        declared_visits=s["declared_visits"],attempts=s["attempts"],
                        declared_finishes=s["declared_finishes"],
                        attempt_pct=ratio(s["declared_finishes"],s["attempts"],100))
        return dict(finishes=c["finishes"],known_segments=c["known_segments"],
                    double_finishes=c["double_finishes"],known_counts=c["known_counts"],
                    segments=[dict(segment=s,finishes=self.segments[s],
                                   share=ratio(self.segments[s],c["known_segments"],100),
                                   double=s in DOUBLES)
                              for s in sorted(set(self.segments)|DOUBLES,
                                              key=lambda s:(s not in DOUBLES,SEGMENTS[s],s))],
                    scores=[score_row(score,s) for score,s in sorted(self.scores.items())],
                    recent=list(reversed(self.recent)),highest=self.highest,shortest=self.shortest,
                    target_known_darts=0,target_accuracy=None)

class Totals:
    """Exact additive sufficient statistics; memory independent of career length."""
    def __init__(self, checkout=False):
        self.checkout=CheckoutFacts() if checkout else None
        self.c=Counter()
        self.segments=Counter()
        self.full=Counter()
        self.distribution=Counter()
        self.positions=Counter()
        self.high=None
        self.streak=self.best=self.leading=0

    def leg(self,l):
        c=self.c;v=l["visits"];c["legs"]+=1
        if l["competitive"]:
            c["competitive_legs"]+=1;c["leg_wins"]+=l["winner"]==0
            c["started_legs"]+=l["starter"]==0
            c["started_wins"]+=l["winner"]==0 and l["starter"]==0
            c["nonstarted_wins"]+=l["winner"]==0 and l["starter"]!=0
        for n in (3,9,12):
            p=prefix(v,n,l["rules"])
            if p is not None:c[f"prefix_{n}"]+=p;c[f"prefix_n_{n}"]+=1
        if l["winner"]==0 and v and all(x["dart_count"] is not None for x in v):
            c["winning_legs"]+=1;c["win_darts"]+=sum(x["dart_count"] for x in v)
        for index,x in enumerate(v,1):
            count=x["dart_count"];p=x["credited"];c["visits"]+=1;c["credited_points"]+=p
            if count is not None:
                c["known_visits"]+=1;c["known_darts"]+=count;c["known_count_points"]+=p
            if count==3:self.full[p]+=1
            if x["before"]["remaining"]>(170 if l["rules"]["out_rule"]=="double" else 180):
                c["scoring_visits"]+=1
                if count is not None:c["phase_points"]+=p;c["phase_darts"]+=count
            eligible=known_finish(l["rules"],x)
            c["checkout_eligible_visits"]+=eligible
            if self.checkout is not None:self.checkout.visit(l,x,index,eligible)
            c["busts"]+=x["bust"]
            if x["checkout_attempts"] is not None:
                c["attempt_known_visits"]+=1;c["checkout_attempts"]+=x["checkout_attempts"];c["attempt_finishes"]+=x["checkout"]
            if x["checkout"]:
                start=x["before"]["remaining"];c["checkout_count"]+=1;c["checkout_points"]+=start;c["checkouts_100"]+=start>=100
                self.high=start if self.high is None else max(self.high,start)
                c[f"finish_{count}"]+=1
            self.distribution[p]+=1
            for i,d in enumerate(x["darts"] or []):
                self.segments[d]+=1
                self.positions[i,"throws"]+=1;self.positions[i,"hits"]+=d!="MISS";self.positions[i,"points"]+=SEGMENTS[d]

    def match(self,m):
        c=self.c;c["matches"]+=1
        if len(m["names"])>1:
            win=m["state"]["winner"]==0
            if win and self.leading==c["competitive_matches"]:self.leading+=1
            c["competitive_matches"]+=1;c["match_wins"]+=win
            c["sets"]+=sum(m["state"]["set_wins"]);c["set_wins"]+=m["state"]["set_wins"][0]
            self.streak=self.streak+1 if win else 0;self.best=max(self.best,self.streak)

    def merge(self,o):
        # Concatenation order matters for competitive win streaks.
        if self.leading==self.c["competitive_matches"]:self.leading+=o.leading
        self.best=max(self.best,o.best,self.streak+o.leading)
        if o.c["competitive_matches"]:
            self.streak=self.streak+o.streak if o.leading==o.c["competitive_matches"] else o.streak
        self.c.update(o.c);self.segments.update(o.segments);self.full.update(o.full)
        self.distribution.update(o.distribution);self.positions.update(o.positions)
        if self.checkout is not None and o.checkout is not None:self.checkout.merge(o.checkout)
        if o.high is not None:self.high=o.high if self.high is None else max(self.high,o.high)

    def result(self):
        c=self.c;d=c["known_darts"];p=c["known_count_points"];n=c["visits"];exact=sum(self.segments.values())
        positions=[]
        for i in range(3):
            t={k:self.positions[i,k] for k in ("throws","hits","points")}
            t.update(hit_pct=ratio(t["hits"],t["throws"],100),raw_ppd=ratio(t["points"],t["throws"]))
            positions.append(t)
        full_n=sum(self.full.values())
        # Exact integer moments avoid rounding per-match averages before merging.
        var=(sum(x*x*k for x,k in self.full.items())*full_n-sum(x*k for x,k in self.full.items())**2) if full_n else 0
        return dict(**{k:c[k] for k in ("matches","legs","visits","known_visits","known_darts","credited_points","known_count_points","scoring_visits","busts","winning_legs","checkout_attempts","attempt_known_visits","checkout_count","checkout_eligible_visits","checkouts_100","competitive_matches","match_wins","competitive_legs","leg_wins","sets","set_wins","started_legs")},
            exact_darts=exact,ppd=ratio(p,d),average=ratio(p,d,3),
            prefix={str(i):dict(average=ratio(c[f"prefix_{i}"],i*c[f"prefix_n_{i}"],3),legs=c[f"prefix_n_{i}"]) for i in (3,9,12)},
            scoring_average=ratio(c["phase_points"],c["phase_darts"],3),
            distribution=[dict(label=str(lo) if lo==hi else f"{lo}–{hi}",count=sum(k for x,k in self.distribution.items() if lo<=x<=hi)) for lo,hi in BINS],
            thresholds={str(i):dict(count=(q:=sum(k for x,k in self.distribution.items() if x>=i)),per100=ratio(q,n,100)) for i in (100,140,180)},
            bust_rate=ratio(c["busts"],n,100),consistency=round(var**0.5/full_n,2) if full_n else None,consistency_visits=full_n,
            darts_per_win=ratio(c["win_darts"],c["winning_legs"]),checkout_pct=ratio(c["attempt_finishes"],c["checkout_attempts"],100),
            checkout_visit_pct=ratio(c["checkout_count"],c["checkout_eligible_visits"],100),highest_checkout=self.high,
            average_checkout=ratio(c["checkout_points"],c["checkout_count"]),finish_counts={str(i):c[f"finish_{i}"] for i in (1,2,3)},
            segments=[dict(segment=s,hits=k,pct=ratio(k,exact,100)) for s,k in sorted(self.segments.items(),key=lambda x:(-x[1],x[0]))],
            positions=positions,target_accuracy=None,target_known_darts=0,
            match_win_pct=ratio(c["match_wins"],c["competitive_matches"],100),leg_win_pct=ratio(c["leg_wins"],c["competitive_legs"],100),
            leg_differential=2*c["leg_wins"]-c["competitive_legs"],set_win_pct=ratio(c["set_wins"],c["sets"],100),
            starter_win_pct=ratio(c["started_wins"],c["started_legs"],100),
            nonstarter_win_pct=ratio(c["nonstarted_wins"],c["competitive_legs"]-c["started_legs"],100),
            current_win_streak=self.streak,best_win_streak=self.best)

class SummaryTotals:
    def __init__(self):
        self.matches=self.known=self.points=self.darts=0
        self.results=Counter()
    def add(self,s):
        self.matches+=1;self.results[s["result"]]+=1
        if s["points"] is not None and s["darts"] is not None and s["darts"]>0:
            self.known+=1;self.points+=s["points"];self.darts+=s["darts"]
    def result(self):
        return dict(matches=self.matches,known_matches=self.known,points=self.points,darts=self.darts,
                    average=ratio(self.points,self.darts,3),ppd=ratio(self.points,self.darts),results=dict(self.results))

# Chart facts use the same sufficient statistics as the authoritative report.
def chart_facts(fact):
    c=fact.c
    full_n=sum(fact.full.values())
    return (c["known_count_points"],c["known_darts"],c["prefix_9"],c["prefix_n_9"],
            c["phase_points"],c["phase_darts"],c["attempt_finishes"],c["checkout_attempts"],
            c["checkout_count"],c["checkout_eligible_visits"],c["busts"],c["visits"],
            c["win_darts"],c["winning_legs"],full_n,
            sum(x*k for x,k in fact.full.items()),sum(x*x*k for x,k in fact.full.items()),
            *(sum(k for x,k in fact.distribution.items() if x>=threshold) for threshold in (100,140,180)))

class ChartWindow:
    def __init__(self,size=None):
        self.size=size;self.rows=deque();self.sums=[0]*20
    def add(self,values):
        if self.size is not None:
            self.rows.append(values)
            if len(self.rows)>self.size:
                for i,x in enumerate(self.rows.popleft()):self.sums[i]-=x
        for i,x in enumerate(values):self.sums[i]+=x
    def average(self):
        return ratio(self.sums[0],self.sums[1],3)
    def result(self):
        p,d,p9,n9,phase,phase_d,fin,attempts,checkouts,eligible,bust,visits,win_d,wins,full_n,full_sum,full_sq,c100,c140,c180=self.sums
        return dict(average=ratio(p,d,3),first9=ratio(p9,n9*9,3),scoring=ratio(phase,phase_d,3),
            checkout_pct=ratio(fin,attempts,100),checkout_visit_pct=ratio(checkouts,eligible,100),
            bust_rate=ratio(bust,visits,100),darts_per_win=ratio(win_d,wins),
            consistency=round(max(0,full_sq*full_n-full_sum**2)**0.5/full_n,2) if full_n else None,
            rate100=ratio(c100,visits,100),rate140=ratio(c140,visits,100),rate180=ratio(c180,visits,100),
            known_darts=d,first9_legs=n9,scoring_darts=phase_d,checkout_attempts=attempts,
            checkout_eligible_visits=eligible,visits=visits,winning_legs=wins,full_visits=full_n)

class ChartSeries:
    def __init__(self,n,limit):
        self.windows={size:ChartWindow(size) for size in {10,20,50,n}}
        self.career=ChartWindow();self.points=deque(maxlen=limit);self.n=n
    def add(self,fact,match_id,leg,t,selected):
        v=chart_facts(fact)
        for w in self.windows.values():w.add(v)
        self.career.add(v)
        if selected:
            self.points.append(dict(match_id=match_id,leg=leg,played_at=t,average=ratio(v[0],v[1],3),
                rolling10=self.windows[10].average(),rolling20=self.windows[20].average(),
                rolling50=self.windows[50].average(),career=self.career.average(),
                **{k:v for k,v in self.windows[self.n].result().items() if k!="average"}))

class PeriodTotals:
    def __init__(self, period, n, checkout=False):
        self.current = Totals(checkout)
        self.previous = Totals(checkout)
        self.recent = deque(maxlen=2*n) if period == "last" else None
        self.n = n

    def add(self, fact, bucket):
        if self.recent is not None:
            self.recent.append(fact)
        elif bucket == 1:
            self.current.merge(fact)
        elif bucket == -1:
            self.previous.merge(fact)

    def result(self):
        if self.recent is not None:
            split = max(0, len(self.recent) - self.n)
            for i, fact in enumerate(self.recent):
                (self.previous if i < split else self.current).merge(fact)
        return self.current.result(), self.previous.result()


def equipment_metrics(window, unit):
    current, previous = window.result()
    sample_key = "legs" if unit == "leg" else "matches"
    keys = ("average", "known_darts", "checkout_pct", "checkout_attempts",
            "checkout_visit_pct", "checkout_eligible_visits", "consistency",
            "consistency_visits")
    return dict(
        **{key: current[key] for key in keys},
        records=current[sample_key],
        previous_average=previous["average"],
        previous_known_darts=previous["known_darts"],
        previous_records=previous[sample_key],
        average_change=average_change(current, previous),
    )


def average_change(current, previous):
    return (None if current["average"] is None or previous["average"] is None
            else round(current["average"] - previous["average"], 2))


def improvement_report(current, previous, unit):
    """Comparable measured changes, never a synthetic skill rating."""
    rows=[]
    specs=(
        ("average","3-dart average","known_darts","known darts","points","higher"),
        ("checkout_pct","Checkout % (declared attempts)","checkout_attempts","declared attempts","pp","higher"),
        ("checkout_visit_pct","Checkout visit success","checkout_eligible_visits","eligible visits","pp","higher"),
        ("bust_rate","Bust rate","visits","visits","pp","lower"),
        ("darts_per_win","Darts per winning leg","winning_legs","complete-count wins","darts","lower"),
        ("consistency","Full-visit standard deviation","consistency_visits","three-dart visits","points","neutral"),
    )
    for key,label,denom,coverage,scale,direction in specs:
        a,b=current[key],previous[key]
        delta=round(a-b,2) if a is not None and b is not None else None
        status=("unavailable" if delta is None else "unchanged" if delta==0 else
                "changed" if direction=="neutral" else
                "improved" if (delta>0)==(direction=="higher") else "declined")
        rows.append(dict(metric=key,label=label,current=a,previous=b,change=delta,
                         current_n=current[denom],previous_n=previous[denom],
                         sample_label=coverage,unit=scale,status=status))
    key="matches" if unit=="match" else "legs"
    return dict(current_records=current[key],previous_records=previous[key],metrics=rows)

def dart_comparison(darts):
    """Last and preceding nonoverlapping 100 observed individual throws."""
    recent=list(darts)
    current,previous=recent[-100:],recent[:-100]
    def sample(items):
        counts=Counter(items);n=len(items)
        return dict(darts=n,segments=[dict(segment=k,hits=v,pct=ratio(v,n,100))
                                      for k,v in sorted(counts.items(),key=lambda x:(-x[1],x[0]))])
    return dict(window=100,current=sample(current),previous=sample(previous))


def practice_insights(current,previous):
    """Descriptive evidence, not a skill grade or inferred target accuracy."""
    rows=[]
    def add(category,drill,metric,label,value,prior,n,prior_n,reason):
        rows.append(dict(category=category,drill=drill,metric=metric,label=label,value=value,
                         previous=prior,sample=n,previous_sample=prior_n,reason=reason))
    a,b=current["average"],previous["average"]
    if a is not None:
        add("Scoring","P02","average","3-dart average",a,b,current["known_darts"],previous["known_darts"],
            "Scoring declined against your preceding window." if b is not None and a<b else
            "Use a repeatable scoring drill to measure your own baseline and progression.")
    a,b=current["checkout_pct"],previous["checkout_pct"]
    if a is not None:
        add("Finishing","P14","checkout_pct","Checkout % (declared attempts)",a,b,current["checkout_attempts"],previous["checkout_attempts"],
            "Some declared finishing attempts were unsuccessful." if a<100 else
            "Use randomized legal starts to measure finishing across different remainders.")
    elif current["checkout_eligible_visits"]:
        add("Finishing","P14","checkout_visit_pct","Eligible checkout visit success %",current["checkout_visit_pct"],
            previous["checkout_visit_pct"],current["checkout_eligible_visits"],previous["checkout_eligible_visits"],
            "Visit outcomes are known but declared attempt accuracy is unavailable.")
    if current["visits"]:
        add("Doubles","P09","target_accuracy","Double target accuracy",None,None,0,0,
            "X01 does not record per-dart intended targets. Measure doubles with a fixed or cycling target drill; no weakness in any particular double is inferred.")
    a,b=current["consistency"],previous["consistency"]
    if a is not None:
        add("Consistency","P24","consistency","Full-visit score standard deviation",a,b,current["consistency_visits"],previous["consistency_visits"],
            "Full-visit spread increased; this does not by itself imply worse scoring." if b is not None and a>b else
            "Use repeated scoring throws to observe spread; lower spread alone is not better scoring.")
    return rows

def stream_report(records,period="last",unit="match",n=20,lo=None,hi=None,prev_lo=None,*,charts=False,compare_equipment=False,dart_type="all",improvement=False,checkout=False,insights=False):
    periods=PeriodTotals(period,n,checkout);lifetime=Totals(checkout)
    equipment={kind: PeriodTotals(period,n) for kind in ("bar","metal")} if compare_equipment else {}
    sm=SummaryTotals();ps=SummaryTotals();sl=SummaryTotals()
    summaries=deque(maxlen=2*n)
    trend=deque(maxlen=min(n,100) if period=="last" else 100)
    rolling=deque();rp=rd=0;selected=0;best={}
    series=ChartSeries(n,min(n,100) if period=="last" else 100) if charts else None
    observed=deque(maxlen=200) if improvement else None
    def bucket(t):
        if period=="lifetime":return 1
        if period=="last":return 0
        return 1 if lo<=t<hi else -1 if prev_lo<=t<lo else 0
    for m in records:
        t=m["played_at"];b=bucket(t)
        kind=m.get("dart_type", "unspecified")
        included=dart_type=="all" or kind==dart_type
        comparison=equipment.get(kind)
        if not included and comparison is None:continue
        if m["summary"] is not None:
            if not included:continue
            sl.add(m["summary"])
            if unit=="match":
                if period=="last":summaries.append(m["summary"])
                elif b==1:sm.add(m["summary"])
                elif b==-1:ps.add(m["summary"])
            continue
        legs=flatten([m])
        if observed is not None and included and (hi is None or t<hi):
            for leg in legs:
                for visit in leg["visits"]:
                    observed.extend(visit["darts"] or ())
        whole=Totals(checkout and included);whole.match(m)
        for leg in legs:whole.leg(leg)
        if included:
            lifetime.merge(whole)
            for k,v in records_for([m],legs).items():
                if k not in best or (v["value"]<best[k]["value"] if k=="fewest_winning_leg_darts" else v["value"]>best[k]["value"]):best[k]=v
        units=[(None,whole)] if unit=="match" else ((leg["index"]+1,leg) for leg in legs)
        for i,value in units:
            if unit=="match":fact=value
            else:fact=Totals(checkout and included);fact.leg(value)
            if comparison is not None:comparison.add(fact,b)
            if not included:continue
            p=fact.c["known_count_points"];d=fact.c["known_darts"]
            rolling.append((p,d));rp+=p;rd+=d
            if len(rolling)>n:
                pp,dd=rolling.popleft();rp-=pp;rd-=dd
            periods.add(fact,b)
            if series is not None:series.add(fact,m["id"],i,t,period=="last" or b==1)
            if period=="last" or b==1:
                selected+=1
                trend.append(dict(match_id=m["id"],leg=i,played_at=t,average=ratio(p,d,3),rolling=ratio(rp,rd,3)))
    if period=="last":
        selected=min(n,selected)
        ss=list(summaries)
        for x in ss[-n:]:sm.add(x)
        for x in ss[:-n]:ps.add(x)
    result,prior=periods.result()
    delta=average_change(result,prior)
    result_data=dict(current=result,previous=prior,lifetime=lifetime.result(),average_change=delta,
        summary_only=sm.result(),summary_previous=ps.result(),summary_lifetime=sl.result(),
        records=best,trend=list(trend),trend_total=selected,unit=unit,period=period,window=n)
    if insights:result_data["practice_insights"]=practice_insights(result,prior)
    if checkout:
        result_data["checkout"]=dict(current=periods.current.checkout.result(),previous=periods.previous.checkout.result(),
                                     lifetime=dict(finishes=lifetime.checkout.counts["finishes"],highest=lifetime.checkout.highest,
                                                   shortest=lifetime.checkout.shortest))
    if series is not None:result_data["charts"]=list(series.points)
    if compare_equipment:result_data["equipment"]={kind: equipment_metrics(window,unit) for kind,window in equipment.items()}
    if improvement:
        result_data["improvement"]=improvement_report(result,prior,unit)
        result_data["dart_comparison"]=dart_comparison(observed)
    return result_data

def board_counts(c,owner,category,dart_type):
    """Owner's recorded individual darts per segment, finished matches and practice."""
    counts=Counter()
    args=[owner,dart_type,dart_type]
    if category!="practice":
        where={"all":"1","x01":"m.game_mode GLOB '[0-9]*'"}.get(category,"m.game_mode=?")
        for segment,n in c.execute(f"""SELECT j.value,count(*) FROM matches m JOIN visits v ON v.match_id=m.id,
          json_each(v.result_json,'$.visit.darts') j WHERE m.owner_id=? AND m.status='completed' AND (?='all' OR m.dart_type=?)
          AND v.player=0 AND v.undone_at IS NULL AND j.type='text' AND {where} GROUP BY j.value""",
          args+([category] if where=="m.game_mode=?" else [])):
            counts[segment]+=n
    if category in ("all","practice","count_up"):
        where="p.drill='P02'" if category=="count_up" else "1"
        for segment,n in c.execute(f"""SELECT j.value,count(*) FROM practice_attempts p JOIN practice_events e ON e.attempt_id=p.id,
          json_each(e.observation_json,'$.darts') j WHERE p.owner_id=? AND p.status='completed' AND (?='all' OR p.dart_type=?)
          AND e.undone_at IS NULL AND j.type='text' AND {where} GROUP BY j.value""",args):
            counts[segment]+=n
    return dict(darts=sum(counts.values()),segments=[dict(segment=s,hits=n) for s,n in counts.most_common()])

def install(site,db,require):
    @site.get("/api/board")
    def board(request:Request,category:Literal["all","x01","count_up","cricket","cutthroat","clock","practice"]="all",
              dart_type:Literal["all","unspecified","bar","metal"]="all"):
        a=require(request)
        with db() as c:
            return board_counts(c,a["id"],category,dart_type)
    @site.get("/api/stats")
    def stats(request:Request,start:int=Query(501,ge=2,le=10001),
              in_rule:Literal["straight","double"]="straight",out_rule:Literal["straight","double","master"]="double",
              source:Literal["all","live","manual_detail","manual_summary"]="all",
              opponent:str=Query("",max_length=50),period:Literal["last","lifetime","week","month","year","custom"]="last",
              unit:Literal["match","leg"]="match",n:int=20,dart_type:Literal["all","unspecified","bar","metal"]="all",after:date|None=None,before:date|None=None,charts:bool=False,compare_equipment:bool=False,improvement:bool=False,checkout:bool=False,insights:bool=False):
        a=require(request)
        if n not in WINDOWS:raise HTTPException(422,"Invalid rolling window")
        tz=ZoneInfo(a["timezone"])
        lo,hi,prev=bounds(period,tz,after,before)
        with db() as c:
            c.execute("BEGIN")
            records = iter_records(c,a["id"],start,in_rule,out_rule,source,opponent,
                dart_type="all" if compare_equipment else dart_type,
                rule_version=RULE_VERSION if compare_equipment or improvement or checkout or insights else None)
            result=stream_report(records,period,unit,n,lo,hi,prev,charts=charts,
                compare_equipment=compare_equipment,dart_type=dart_type,improvement=improvement,checkout=checkout,insights=insights)
        result["filters"]=dict(start=start,in_rule=in_rule,out_rule=out_rule,source=source,opponent=opponent,timezone=a["timezone"],dart_type=dart_type)
        if compare_equipment or improvement or checkout or insights:result["filters"]["rule_version"]=RULE_VERSION
        return result
