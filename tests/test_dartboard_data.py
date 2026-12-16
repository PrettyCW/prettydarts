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


def test_activity_reports_latest_x01_rules_so_stats_open_on_it(tmp_path):
    with client(tmp_path/"db") as c:
        register(c);h=headers(c)
        assert c.get(P+"/api/activity").json()["latest_x01"] is None
        r=c.post(P+"/api/matches",headers=h,json=dict(key="latest-x01-create-0001",start=40,out_rule="straight"))
        assert r.status_code==201,r.text
        r=c.post(P+f"/api/matches/{r.json()['id']}/visits",headers=h,json=dict(key="latest-x01-visit-000001",revision=0,player=0,mode="dart",darts=["D20"],checkout_attempts=1))
        assert r.status_code==200,r.text
        assert c.get(P+"/api/activity").json()["latest_x01"]==dict(start=40,in_rule="straight",out_rule="straight")


def test_browsers_get_a_readable_error_page_and_the_api_stays_json(tmp_path):
    with client(tmp_path/"db") as c:
        page=c.get(P+"/nope",headers={"accept":"text/html"})
        assert page.status_code==404 and "That page does not exist." in page.text
        assert c.get(P+"/api/nope",headers={"accept":"text/html"}).json()=={"detail":"Not Found"}
