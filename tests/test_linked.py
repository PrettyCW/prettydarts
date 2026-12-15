from test_foundation import client,register,login,P
from test_live import headers,new,action
from test_community import uid,privacy
C=P+"/api/community"
def change(c,h,m,kind,**extra):
    return c.post(C+f"/linked/{m['id']}",headers=h,json=dict(action=kind,revision=m["revision"],match_revision=m["match_revision"],**extra))
def detail(c,mid):return c.get(C+f"/linked/{mid}").json()
def test_linked_mutual_confirmation_correction_and_privacy(tmp_path):
    path=tmp_path/"db"
    with client(path) as a,client(path) as b,client(path) as third:
        register(a);register(b,"opponent");register(third,"third")
        h,hb=headers(a),headers(b);privacy(a,h);privacy(b,hb)
        m=new(a,h,start=40,opponent_id=uid(b),dart_type="bar");mid=m["id"]
        assert new(a,h,start=40,opponent_id=uid(b),dart_type="bar")["id"]==mid
        d=detail(b,mid)
        assert d["status"]=="pending" and d["visits"]==[]
        assert action(a,h,m,player=0,mode="dart",darts=["D20"]).status_code==409
        assert change(a,h,d,"accept").status_code==409
        assert change(b,{},d,"accept").status_code==403
        assert third.get(C+f"/linked/{mid}").status_code==404
        assert change(b,hb,d,"accept",dart_type="metal").status_code==200
        assert change(b,hb,d,"accept").status_code==409
        assert b.get(P+f"/api/matches/{mid}").status_code==404
        assert action(a,h,m,player=0,mode="dart",darts=["D20"]).status_code==200
        d=detail(a,mid);assert d["status"]=="pending_confirmation"
        assert d["visits"][0]["darts"]==["D20"]
        assert change(a,h,d,"confirm").status_code==200
        assert change(b,hb,d,"confirm").status_code==409
        q=C+f"/head-to-head/{uid(b)}?start=40"
        assert a.get(q).json()["total"]==0
        assert change(b,hb,detail(b,mid),"confirm").json()["status"]=="confirmed"
        assert a.get(q).json()["wins"]==1
        assert b.get(C+f"/head-to-head/{uid(a)}?start=40&dart_type=metal").json()["losses"]==1
        assert a.get(q+"&dart_type=metal").json()["total"]==0
        row=a.get(P+f"/api/history/{mid}").json()
        r=a.post(P+f"/api/history/{mid}/correct",headers=h,json=dict(key="linked-correction-0001",revision=row["revision"],reason="Correct missed dart",visit_id=row["visits"][0]["id"],visit=dict(player=0,mode="dart",darts=["MISS","D20"])))
        assert r.status_code==200,r.text
        assert a.get(q).json()["total"]==0
        assert detail(b,mid)["status"]=="pending_confirmation"
        assert change(b,hb,detail(b,mid),"dispute").json()["status"]=="disputed"
        assert change(a,h,detail(a,mid),"confirm").status_code==409
        assert b.get(P+"/api/stats?start=40").json()["current"]["matches"]==0
    with client(path) as a:
        login(a)
        assert detail(a,mid)["status"]=="disputed"

def test_linked_decline_and_no_guest_inference(tmp_path):
    with client(tmp_path/"db") as a,client(tmp_path/"db") as b:
        register(a);register(b,"opponent");h,hb=headers(a),headers(b)
        privacy(a,h);privacy(b,hb)
        m=new(a,h,start=40,guests=["opponent"])
        assert action(a,h,m,player=0,mode="dart",darts=["D20"]).status_code==200
        assert a.get(C+f"/head-to-head/{uid(b)}?start=40").json()["total"]==0
        m=new(a,h,start=40,key="linked-decline-0001",opponent_id=uid(b))
        assert change(b,hb,detail(b,m["id"]),"decline").json()["status"]=="declined"
        assert a.get(P+f"/api/matches/{m['id']}").json()["status"]=="abandoned"
