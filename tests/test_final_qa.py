"""Final performance QA: compare exact historical results and measure retained memory."""
import copy
import gc
import statistics
import time
import tracemalloc
from dataclasses import asdict
from analytics import report,stream_report,iter_records
from test_analytics import game,finish
from test_foundation import client,register,P
from x01 import Rules,MatchRules,start_match,play_darts
from live import encode
import sqlite3

def mixed():
    records=[]
    for i in range(1,31):
        if i%5==0:
            records.append(dict(id=i,played_at=i,source="manual_summary",summary=dict(points=501 if i%10 else None,darts=30,result="win")))
            continue
        if i%3==0:m=game(i,[dict(total=120)]*3+[dict(total=101),finish()])
        elif i%3==1:m=game(i,[dict(total=60)]*7+[dict(total=41),finish()])
        else:m=game(i,[dict(bust=True),dict(total=0,checkout_attempts=2),finish()],start=40)
        if i%2==0:
            m["names"]=["Pretty","Guest"]
            won=i%7!=0
            m["state"]["winner"]=0 if won else 1
            m["state"]["set_wins"]=[int(won),int(not won)]
            m["legs"][0]["winner"]=0 if won else 1
            m["legs"][0]["starter"]=i%3==0
        if i%4==0:
            leg=copy.deepcopy(m["legs"][0]);leg["index"]=1;m["legs"].append(leg)
        records.append(m)
    return records

def test_streaming_matches_reference_all_windows():
    rows=mixed()
    for unit in ("leg","match"):
        for n in (5,10,20,50,100,250):
            for period in ("last","lifetime","custom"):
                args=dict(period=period,unit=unit,n=n,lo=17,hi=28,prev_lo=6)
                assert stream_report(iter(rows),**args)==report(rows,**args),(unit,n,period)

def test_streaming_memory_does_not_scale_with_career():
    prototype=game(1,[["T20"]*3,["T20"]*3,["T20","T19","D12"]])
    def dataset(n):
        for i in range(n):
            yield dict(prototype,id=i,played_at=i)
    stream_report(dataset(100),n=250)
    def measure(n):
        gc.collect();tracemalloc.start()
        try:
            result=stream_report(dataset(n),n=250)
            current,peak=tracemalloc.get_traced_memory()
        finally:tracemalloc.stop()
        assert result["lifetime"]["matches"]==n
        assert result["lifetime"]["average"]==167
        assert result["current"]["matches"]==250
        return peak,current
    small,_=measure(500)
    large,retained=measure(5000)
    assert large<small*1.5+1024*1024
    assert large<12*1024*1024
    print(f"QA streaming memory: 500 matches peak {small/1048576:.2f} MiB; 5000 matches peak {large/1048576:.2f} MiB; retained {retained/1048576:.2f} MiB (Python traced allocations)",flush=True)

def rss_mib():
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):return int(line.split()[1])/1024
    raise RuntimeError("RSS not available")

def test_repeated_large_history_api_workload(tmp_path):
    path=tmp_path/"db"
    rules=MatchRules(Rules(501));s=start_match(rules);events=[]
    for darts in [["T20"]*3,["T20"]*3,["T20","T19","D12"]]:
        turn=play_darts(s,0,darts);result=asdict(turn);result.pop("state")
        events.append((encode(asdict(s)),encode(dict(mode="dart",darts=darts)),encode(result)));s=turn.state
    with client(path) as c:
        register(c);owner=c.get(P+"/api/me").json()["id"]
        with sqlite3.connect(path) as db:
            for i in range(5000):
                m=db.execute("""INSERT INTO matches(owner_id,game_mode,created_at,updated_at,played_at,status,state_json,names_json,revision)
                  VALUES(?,'501',?,?,?,'completed',?,'["Pretty"]',3)""",(owner,i,i,i,encode(asdict(s)))).lastrowid
                db.executemany("""INSERT INTO visits(match_id,revision,player,leg,set_number,before_json,input_json,result_json,created_at)
                  VALUES(?,?,0,0,0,?,?,?,?)""",[(m,j,*v,i) for j,v in enumerate(events,1)])
        def cycle(i):
            t=time.perf_counter()
            r=c.get(P+"/api/stats?period=lifetime&n=250" if i%2 else P+"/api/stats?n=20")
            assert r.status_code==200,r.text
            d=r.json()
            assert d["lifetime"]["matches"]==5000 and d["lifetime"]["known_darts"]==45000 and d["lifetime"]["average"]==167
            assert c.get(P+"/api/community/achievements").status_code==200
            assert c.get(P+"/api/history?page=200").json()["total"]==5000
            return time.perf_counter()-t
        for i in range(3):cycle(i)
        gc.collect();start=rss_mib();samples=[];times=[]
        for i in range(12):
            times.append(cycle(i));gc.collect();samples.append(rss_mib())
        assert samples[-1]-start<24
        assert max(samples)-start<32
        print(f"QA repeated 5000-match workload: 12 cycles, 15000 visits / 45000 darts; RSS warm {start:.2f}, peak {max(samples):.2f}, final {samples[-1]:.2f} MiB; median cycle {statistics.median(times):.3f}s",flush=True)
