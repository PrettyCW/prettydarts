import pytest
from practice import CATALOG, Create, configuration, start_state, target, apply, metrics, checkout_pool
from x01 import RuleError
from test_foundation import client,register,login,P
from test_live import headers
def initial(p,**kw):
    c=configuration(Create(key="create-key-00000001",drill=p,**kw))
    return c,start_state(p,c,"seed")
def dart(p,c,s,d):
    return apply(p,c,"seed",s,"dart",d)[0]
@pytest.mark.parametrize("p",["P01","P02","P06"])
def test_scoring_totals(p):
    c,s=initial(p)
    s=apply(p,c,"seed",s,"total",total=180)[0]
    assert s["throws"]==3 and s["known_darts"]==0 and s["points"]==180 and s["thresholds"]["180"]==1
    with pytest.raises(RuleError):apply(p,c,"seed",s,"total",total=179)
def test_exact_100_limit():
    c,s=initial("P01")
    for _ in range(33):s=apply("P01",c,"seed",s,"total",total=60)[0]
    s,obs=apply("P01",c,"seed",s,"total",total=60)
    assert s["done"] and s["throws"]==100 and obs["dart_count"]==1 and obs["darts"] is None
    with pytest.raises(RuleError):dart("P01",c,s,"MISS")
def test_bob_deductions_and_elimination():
    c,s=initial("P07")
    for d in ("D1","D1","MISS"):s=dart("P07",c,s,d)
    assert s["score"]==31 and target("P07",c,"seed",s)=="D2"
    for _ in range(30):
        if s["done"]:break
        s=dart("P07",c,s,"MISS")
    assert s["done"] and s["score"]<0 and s["outcome"]=="eliminated"
def test_around_and_custom():
    c,s=initial("P08")
    s=dart("P08",c,s,"S1");assert s["index"]==0
    for d in [f"D{i}" for i in range(1,21)]+["BULL"]:s=dart("P08",c,s,d)
    assert s["done"] and s["throws"]==22
    c,s=initial("P18",ring="any")
    for i in range(1,21):s=dart("P18",c,s,f"T{i}")
    assert s["done"] and s["hits"]==20
    c,s=initial("CUSTOM",targets=["T20","D20"],repeats=2)
    for d in ["T20","MISS","T20","D20"]:s=dart("CUSTOM",c,s,d)
    assert s["done"] and s["hits"]==3
def test_seeded_and_target_data():
    c,s=initial("P11");first=target("P11",c,"seed",s)
    for _ in range(3):
        assert target("P11",c,"seed",s)==first
        s,obs=apply("P11",c,"seed",s,"dart",first)
        assert obs["target_hit"] is True
    assert s["hits"]==3
    with pytest.raises(RuleError):apply("P11",c,"seed",s,"total",total=60)
    assert target("P11",c,"seed",s)==target("P11",c,"seed",s)
def test_checkout_170_and_bust():
    c,s=initial("P12")
    for d in ["T20","T20","BULL"]:s=dart("P12",c,s,d)
    assert s["done"] and s["successes"]==1 and s["points"]==170 and s["throws"]==3
    c,s=initial("P25")
    for d in ["T20"]*6+["T20","T19","S1"]:s=dart("P25",c,s,d)
    assert s["left"]==23
    s=dart("P25",c,s,"T20")
    assert s["left"]==23 and s["busts"]==1
def test_121_progress_and_ranges():
    c,s=initial("P13")
    for d in ["T20","T11","D14"]:s=dart("P13",c,s,d)
    assert s["start"]==122 and s["successes"]==1
    for _ in range(9):s=dart("P13",c,s,"MISS")
    assert s["start"]==121 and s["attempts"]==2
    assert 169 not in checkout_pool(81,170) and 170 in checkout_pool(81,170)
    c,s=initial("P17")
    for _ in range(60):s=dart("P17",c,s,"MISS")
    assert s["done"] and s["attempts"]==20 and s["successes"]==0
def test_bull_and_rolling():
    c,s=initial("P21")
    for d in ["25","BULL","MISS"]:s=dart("P21",c,s,d)
    assert s["score"]==75 and metrics("P21",c,s)["outer_pct"]==33.33
    c,s=initial("P24")
    for _ in range(50):s=dart("P24",c,s,"T20")
    assert s["rolling_50"]==180 and s["rolling_consistency"]==0
    s=dart("P24",c,s,"MISS")
    assert s["rolling_50"]==176.4
def test_catalog_and_configuration():
    assert len(CATALOG)==26
    with pytest.raises(RuleError):initial("P26")
    with pytest.raises(RuleError):initial("P10",target="S20")
    with pytest.raises(RuleError):initial("P01",repeats=2)
def create(c,h,**opts):
    r=c.post(P+"/api/practice/attempts",headers=h,json={"key":"create-key-00000001","drill":"CUSTOM","targets":["T20"],**opts})
    assert r.status_code==201,r.text
    return r.json()
def act(c,h,a,kind="throw",key="action-key-00000001",**kw):
    return c.post(P+f"/api/practice/attempts/{a['id']}/{kind}",headers=h,json={"key":key,"revision":a["revision"],**kw})
def test_persistence_idempotency_undo_and_records(tmp_path):
    path=tmp_path/"db"
    with client(path) as c:
        register(c);h=headers(c);a=create(c,h)
        assert create(c,h)["id"]==a["id"]
        r=act(c,h,a,segment="T20")
        assert r.status_code==200,r.text
        n=r.json();assert n["status"]=="completed" and n["metrics"]["hits"]==1
        assert act(c,h,a,segment="T20").json()["revision"]==1
        assert act(c,h,a,segment="MISS").status_code==409
        assert act(c,h,a,key="action-key-00000002",segment="MISS").status_code==409
        assert c.get(P+f"/api/practice/attempts/{a['id']}/records").json()["best"]["record_value"]==1
        u=act(c,h,n,"undo",key="action-key-00000003").json()
        assert u["status"]=="active" and u["metrics"]["throws"]==0
        assert c.get(P+f"/api/practice/attempts/{a['id']}/records").json()["completed"]==0
    with client(path) as c:
        login(c);h=headers(c);u=c.get(P+f"/api/practice/attempts/{a['id']}").json()
        assert u["revision"]==2
        n=act(c,h,u,key="action-key-00000004",segment="MISS").json()
        assert n["status"]=="completed" and n["metrics"]["hits"]==0
        assert c.get(P+"/api/stats").json()["current"]["matches"]==0
def test_access_and_abandon(tmp_path):
    path=tmp_path/"db"
    with client(path) as a,client(path) as b:
        register(a);register(b,"second");h=headers(a);m=create(a,h,repeats=2)
        assert act(a,{},m,segment="T20").status_code==403
        assert b.get(P+f"/api/practice/attempts/{m['id']}").status_code==404
        assert act(b,headers(b),m,segment="T20").status_code==404
        r=act(a,h,m,"abandon");assert r.status_code==200 and r.json()["status"]=="abandoned"
        assert a.get(P+f"/api/practice/attempts/{m['id']}/records").json()["completed"]==0
        assert a.get(P+"/api/practice/attempts?drill=CUSTOM").json()["total"]==1
        assert a.get(P+"/practice").status_code==200
        assert a.get(P+"/static/dartpad.js").status_code==200
        assert a.get(P+"/static/practice.js").status_code==200

def test_121_nine_dart_cap_after_early_bust():
    c,s=initial("P13")
    # Early bust shifts the visit boundary; the ninth physical dart is mid-visit.
    for d in ["T20","MISS","MISS","T20","S2","S1","S1","S1","S1"]:
        s=dart("P13",c,s,d)
    # T20 leaves 1 and busts immediately on dart four. S2 plus four S1 follow.
    assert s["attempts"]==1 and s["points"]==66

@pytest.mark.parametrize("p,target_name", [("P03","T20"),("P04","T19"),("P05","T18")])
def test_fixed_triple_completion(p,target_name):
    c,s=initial(p)
    for _ in range(100):s=dart(p,c,s,target_name)
    assert s["done"] and s["hits"]==100 and s["throws"]==100
