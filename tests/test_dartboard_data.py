from test_activity import *  # shared client helpers


def test_count_up_and_board_combine_matches_and_old_practice(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        count_up_practice(c,h,"combine-practice-01")
        m=create_game(c,h,game="count_up",rounds=1,dart_type="bar")
        r=c.post(P+f"/api/games/{m['id']}/visits",headers=h,json=dict(key="combine-visit-000001",revision=0,player=0,mode="dart",darts=["T20","S5","MISS"]))
        assert r.status_code==200,r.text
        games=c.get(P+"/api/count-up").json()["games"]
        assert sorted((g["kind"],g["score"],g["darts"]) for g in games)==[("match",65,3),("practice",600,30)]
        assert c.get(P+"/api/count-up?dart_type=metal").json()["games"]==[]
        board=c.get(P+"/api/board?category=count_up").json()
        assert board["darts"]==3


def test_device_timezone_only_replaces_the_default(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        assert c.post(P+"/api/timezone",headers=h,json={"timezone":"Nowhere/Bad"}).status_code==422
        assert c.post(P+"/api/timezone",json={"timezone":"America/Chicago"}).status_code==403
        assert c.post(P+"/api/timezone",headers=h,json={"timezone":"America/Chicago"}).status_code==200
        assert c.get(P+"/api/me").json()["timezone"]=="America/Chicago"
        assert c.post(P+"/api/timezone",headers=h,json={"timezone":"Europe/London"}).status_code==200
        assert c.get(P+"/api/me").json()["timezone"]=="America/Chicago"
