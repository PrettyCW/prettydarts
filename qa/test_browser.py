"""Real browser smoke tests against an actual local Uvicorn HTTP server."""
import os
import subprocess
import sys
import time
from urllib.request import urlopen
from contextlib import contextmanager
import pytest
from playwright.sync_api import sync_playwright,expect
from test_foundation import PASSWORD

@contextmanager
def server(db):
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));port=s.getsockname()[1]
    origin=f"http://127.0.0.1:{port}"
    env=dict(os.environ,PRETTYDARTS_DB=str(db),PRETTYDARTS_BASE_PATH="/prettydarts",PRETTYDARTS_SECURE_COOKIES="0")
    proc=subprocess.Popen([sys.executable,"-m","uvicorn","app:app","--host","127.0.0.1","--port",str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if proc.poll() is not None:raise RuntimeError("HTTP process exited")
            try:
                with urlopen(origin+"/health",timeout=1) as r:
                    if r.status==200:break
            except OSError:time.sleep(.1)
        else:raise RuntimeError("HTTP server not ready")
        yield origin+"/prettydarts"
    finally:
        proc.terminate()
        try:proc.wait(timeout=10)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()

def click(page,action,value=None):
    selector=f'[data-action="{action}"]'+(f'[data-value="{value}"]' if value is not None else "")
    page.locator(selector).first.click()

def no_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")

@pytest.mark.parametrize("viewport",[{"width":390,"height":844},{"width":1280,"height":800}],ids=["mobile","desktop"])
def test_real_browser_release(tmp_path,viewport):
    db=tmp_path/"browser.sqlite3"
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        context=browser.new_context(viewport=viewport,accept_downloads=True)
        page=context.new_page();errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        with server(db) as base:
            page.goto(base+"/register")
            page.locator('[name=username]').fill("browserqa")
            page.locator('[name=display_name]').fill("Browser QA <test>")
            page.locator('[name=password]').fill(PASSWORD)
            page.get_by_role("button",name="Register",exact=True).click()
            expect(page.get_by_text("Welcome, Browser QA <test>.")).to_be_visible()
            page.goto(base+"/play")
            page.locator('#setup [name=dart_type][value="metal"]').check()
            page.locator("#setup button.btn-primary").click()
            expect(page.get_by_text("X01 · straight in / double out · Metal Darts",exact=True)).to_be_visible()
            expect(page.locator(".remaining")).to_have_text("501")
            no_overflow(page)
            assert page.locator(".dart-input").bounding_box()["width"]>=300
            click(page,"dart","T20")
            click(page,"dart","T20");click(page,"dart","SO20")
            click(page,"next")
            expect(page.locator(".remaining")).to_have_text("361")
            click(page,"mode","total")
            if viewport["width"]>1000:
                page.keyboard.type("100");page.keyboard.press("Enter")
            else:
                for n in "100":click(page,"digit",n)
                click(page,"next")
            expect(page.locator(".remaining")).to_have_text("261")
            page.reload()
            page.get_by_role("button",name="Resume",exact=True).first.click()
            expect(page.locator(".remaining")).to_have_text("261")
            click(page,"lobby")
            page.locator("#setup [name=start]").fill("40")
            page.locator('#setup [name=dart_type][value="bar"]').check()
            page.locator("#setup button.btn-primary").click()
            click(page,"mode","total")
            for n in "40":click(page,"digit",n)
            page.locator("#count").select_option("1")
            page.locator("#finish").select_option("D20")
            click(page,"next")
            expect(page.get_by_role("heading",name="Match complete · Browser QA <test>")).to_be_visible()
            page.goto(base+"/history")
            page.get_by_text("Advanced filters",exact=True).click()
            page.locator("#filter [name=start]").fill("40")
            page.locator('#filter button:not([type="button"])').click()
            page.get_by_role("button",name="View",exact=True).first.click()
            expect(page.get_by_role("heading",name="Turns")).to_be_visible()
            with page.expect_download() as dl:page.get_by_text("Download this game (spreadsheet)",exact=True).click()
            assert dl.value.suggested_filename.endswith(".csv")
            page.goto(base+"/stats?game=x01")
            page.get_by_text("Advanced X01 filters",exact=True).click()
            page.locator("#stats-filter [name=start]").fill("40")
            page.locator("#stats-filter [name=dart_type]").select_option("bar")
            page.locator("#stats-filter button").click()
            expect(page.locator(".stat-value").first).to_have_text("120")
            no_overflow(page)
            page.goto(base+"/practice")
            click(page,"select","CUSTOM")
            page.locator('[name=targets]').fill("T20")
            page.locator('[name=repeats]').fill("1")
            page.locator('[name=dart_limit]').fill("1")
            page.locator("#practice-start button").click()
            click(page,"dart","T20")
            expect(page.get_by_role("heading",name="Practice complete")).to_be_visible()
            page.goto(base+"/games?game=count_up")
            page.locator("#game-create [name=rounds]").fill("1")
            page.locator("#game-create button").click()
            click(page,"mode","total")
            for n in "60":click(page,"digit",n)
            click(page,"next")
            expect(page.get_by_role("heading",name="Match complete",exact=True)).to_be_visible()
            page.goto(base+"/more")
            expect(page.locator("#privacy")).to_be_visible()
            no_overflow(page)
            page.locator('[name=public_profile]').check()
            page.locator('[name=leaderboard_opt_in]').check()
            page.locator("#privacy button").click()
            expect(page.locator("#social-message")).to_have_text("Saved.")
            assert not errors,errors
        # Real process restart on same disk, different loopback port; cookies are host/path scoped.
        with server(db) as base:
            page.goto(base+"/play")
            page.get_by_role("button",name="Resume",exact=True).first.click()
            expect(page.locator(".remaining")).to_have_text("261")
            assert not errors,errors
        print(f"QA real Chromium {viewport['width']}x{viewport['height']}: auth, dual input, resume, checkout, export, stats, practice, Count Up, privacy, process restart passed",flush=True)
        browser.close()


def test_practice_local_batch_and_no_idle_requests(tmp_path):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        page=browser.new_page(viewport={"width":390,"height":844})
        requests=[];errors=[]
        page.on("request",lambda r:requests.append((r.method,r.url)))
        page.on("pageerror",lambda e:errors.append(str(e)))
        with server(tmp_path/"batch.sqlite3") as base:
            page.goto(base+"/register")
            page.locator('[name=username]').fill("batchqa")
            page.locator('[name=display_name]').fill("Batch QA")
            page.locator('[name=password]').fill(PASSWORD)
            page.get_by_role("button",name="Register",exact=True).click()
            page.wait_for_url(base+"/")
            page.goto(base+"/practice")
            click(page,"select","CUSTOM")
            page.locator('[name=targets]').fill("T20,D20,BULL")
            page.locator('[name=repeats]').fill("2")
            page.locator('[name=dart_limit]').fill("6")
            page.locator("#practice-start button").click()
            expect(page.locator(".remaining")).to_have_text("T20")
            expect(page.locator("#practice-records")).not_to_have_text("Loading…")
            page.evaluate("window.padNode=document.querySelector('.dart-input [data-action]')")
            baseline=len(requests)
            click(page,"dart","T20")
            expect(page.locator(".remaining")).to_have_text("D20")
            click(page,"dart","D20")
            expect(page.locator(".remaining")).to_have_text("BULL")
            assert page.evaluate("window.padNode===document.querySelector('.dart-input [data-action]')")
            assert len(requests)==baseline
            # Draft survives reloading the same browser tab without sending scores.
            page.reload()
            page.get_by_role("button",name="Resume",exact=True).first.click()
            expect(page.locator(".remaining")).to_have_text("BULL")
            expect(page.get_by_text("Pending: T20 D20",exact=True)).to_be_visible()
            click(page,"dart","BULL")
            expect(page.locator(".remaining")).to_have_text("T20")
            expect(page.get_by_text("0 / 3 darts this turn",exact=True)).to_be_visible()
            expect(page.locator("#practice-records")).not_to_have_text("Loading…")
            assert sum(method=="POST" and url.endswith("/batch") for method,url in requests)==1
            assert not any(method=="POST" and url.endswith("/throw") for method,url in requests)
            before=len(requests)
            page.wait_for_timeout(1500)
            assert len(requests)==before
            click(page,"dart","T20")
            click(page,"dart","D20");click(page,"dart","BULL")
            expect(page.get_by_role("heading",name="Practice complete")).to_be_visible()
            assert sum(method=="POST" and url.endswith("/batch") for method,url in requests)==2
            assert not errors,errors
            print("QA browser practice: local target feedback, stable keypad, recovered draft, 6 darts in 2 requests, zero idle requests during 1.5s observation",flush=True)
        browser.close()


def test_slow_network_local_scoring_feedback(tmp_path):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        page=browser.new_page(viewport={"width":390,"height":844})
        requests=[];errors=[]
        page.on("request",lambda r:requests.append((r.method,r.url)))
        page.on("pageerror",lambda e:errors.append(str(e)))
        with server(tmp_path/"slow.sqlite3") as base:
            page.goto(base+"/register")
            page.locator('[name=username]').fill("slowqa")
            page.locator('[name=display_name]').fill("Slow QA")
            page.locator('[name=password]').fill(PASSWORD)
            page.get_by_role("button",name="Register",exact=True).click()
            page.wait_for_url(base+"/")
            page.goto(base+"/practice")
            click(page,"select","CUSTOM")
            page.locator('[name=targets]').fill("T20,D20,BULL")
            page.locator('[name=repeats]').fill("2")
            page.locator('[name=dart_limit]').fill("6")
            page.locator("#practice-start button").click()
            expect(page.locator(".remaining")).to_have_text("T20")
            expect(page.locator("#practice-records")).not_to_have_text("Loading…")
            cdp=page.context.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send("Network.emulateNetworkConditions",dict(offline=False,latency=350,downloadThroughput=50000,uploadThroughput=25000))
            before=len(requests)
            samples=[]
            for ring,dart,wanted in [("T","T20","D20"),("D","D20","BULL")]:
                elapsed=page.evaluate("""async ([ring,dart,wanted])=>{
                    const t=performance.now();
                    document.querySelector('[data-action=dart][data-value='+dart+']').dispatchEvent(new MouseEvent('click',{bubbles:true}));
                    if(document.querySelector('.remaining').textContent.trim()!==wanted)throw Error('missing local target preview');
                    await new Promise(resolve=>requestAnimationFrame(resolve));
                    return performance.now()-t;
                }""",[ring,dart,wanted])
                samples.append(elapsed)
            assert len(requests)==before
            assert max(samples)<100
            start=time.perf_counter()
            click(page,"dart","BULL")
            expect(page.get_by_text("0 / 3 darts this turn",exact=True)).to_be_visible()
            elapsed=(time.perf_counter()-start)*1000
            assert sum(method=="POST" and url.endswith("/batch") for method,url in requests)==1
            expect(page.locator(".remaining")).to_have_text("T20")
            expect(page.locator("#practice-records")).not_to_have_text("Loading…")
            before=len(requests)
            page.wait_for_timeout(5000)
            assert len(requests)==before
            assert not errors,errors
            print(f"QA throttled Chromium 350ms latency/400kbps down/200kbps up: local input-to-next-frame {samples[0]:.1f}/{samples[1]:.1f}ms; confirmed visit {elapsed:.0f}ms; 1 batch request; zero idle requests in 5s",flush=True)
        browser.close()

@pytest.mark.parametrize("engine",["chromium","webkit"])
def test_unified_mobile_count_up_history(tmp_path,engine):
    with sync_playwright() as pw:
        browser=getattr(pw,engine).launch(**({"args":["--no-sandbox"]} if engine=="chromium" else {}))
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        with server(tmp_path/"unified.sqlite3") as base:
            page.goto(base+"/register")
            page.locator('[name=username]').fill("unifiedqa")
            page.locator('[name=display_name]').fill("Unified QA")
            page.locator('[name=password]').fill("a")
            page.get_by_role("button",name="Register",exact=True).click()
            page.wait_for_url(base+"/")
            page.goto(base+"/practice")
            expect(page.locator('[data-action="select"][data-value="P03"]').first).to_be_visible()
            assert page.locator('[data-value="P02"]').count()==0
            headers={"X-CSRF-Token":page.locator("#practice").get_attribute("data-csrf")}
            r=page.request.post(base+"/api/practice/attempts",headers=headers,data=dict(key="unified-old-countup-01",drill="P02",dart_type="bar"))
            assert r.status==201,r.text()
            page.goto(base+"/practice?resume="+str(r.json()["id"]))
            click(page,"mode","total")
            for _ in range(10):
                for digit in "60":click(page,"digit",digit)
                click(page,"submit-total")
                expect(page.locator("#practice-records")).not_to_have_text("Loading…")
            expect(page.get_by_role("heading",name="Practice complete")).to_be_visible()
            page.get_by_role("link",name="View result in Stats").click()
            expect(page.get_by_role("heading",name="Count Up · Practice")).to_be_visible()
            expect(page.locator(".stat-value").first).to_have_text("600")
            no_overflow(page)
            page.locator('[data-group="view"][data-value="overview"]').click()
            page.locator('[data-group="game"][data-value="count_up"]').first.click()
            expect(page.get_by_role("heading",name="3-dart average by game")).to_be_visible()
            expect(page.get_by_text("600",exact=True).first).to_be_visible()
            no_overflow(page)
            page.locator('[data-group="view"][data-value="history"]').first.click()
            expect(page.get_by_role("heading",name="Activity history")).to_be_visible()
            expect(page.get_by_text("Score 600",exact=True)).to_be_visible()
            assert not page.locator("#manual-panel").evaluate("(el)=>el.open")
            page.get_by_text("Advanced filters",exact=True).click()
            no_overflow(page)
            page.get_by_text("Add historical match",exact=True).click()
            no_overflow(page)
            assert page.evaluate("""Array.from(document.querySelectorAll('input[type=datetime-local]')).every(e=>e.getBoundingClientRect().right<=innerWidth+1)""")
            assert not errors,errors
            print(f"QA {engine} 390px: 10-round Count Up practice -> unified detail, stats, history; date input bounds verified",flush=True)
        browser.close()

@pytest.mark.parametrize("engine",["chromium","webkit"])
def test_interactive_analytics_graphs(tmp_path,engine):
    with sync_playwright() as pw:
        browser=getattr(pw,engine).launch(**({"args":["--no-sandbox"]} if engine=="chromium" else {}))
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        errors=[];requests=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        with server(tmp_path/"charts.sqlite3") as base:
            page.goto(base+"/register")
            page.locator('[name=username]').fill("graphqa")
            page.locator('[name=display_name]').fill("Graph QA")
            page.locator('[name=password]').fill("a")
            page.get_by_role("button",name="Register",exact=True).click()
            page.wait_for_url(base+"/")
            page.goto(base+"/stats?game=x01&tab=graphs")
            expect(page.get_by_text("Advanced X01 filters",exact=True)).to_be_visible()
            csrf=page.locator("#stats-hub").get_attribute("data-csrf")
            headers={"X-CSRF-Token":csrf}
            for i,darts in enumerate([["D20"],["MISS","D20"]]):
                r=page.request.post(base+"/api/matches",headers=headers,data={"key":f"chart-create-{i:08}","start":40,"dart_type":"bar"})
                assert r.status==201,r.text()
                m=r.json()
                r=page.request.post(base+f"/api/matches/{m['id']}/visits",headers=headers,data={"key":f"chart-visit-{i:08}","revision":0,"player":0,"mode":"dart","darts":darts})
                assert r.status==200,r.text()
            page.get_by_text("Advanced X01 filters",exact=True).click()
            page.locator("#stats-filter [name=start]").fill("40")
            page.locator("#stats-filter button").click()
            expect(page.locator("#graph-0 .chart-values")).to_contain_text("Career 80")
            expect(page.locator("#graph-0 .chart-values")).to_contain_text("Individual 60")
            no_overflow(page)
            before=len(requests)
            slider=page.locator("#graph-0 input[type=range]")
            slider.fill("0")
            expect(page.locator("#graph-0 .chart-values")).to_contain_text("Individual 120")
            page.locator('[data-chart-group="scoring"]').click()
            expect(page.get_by_role("img",name="Turns",exact=True)).to_be_visible()
            expect(page.get_by_role("heading",name="Scoring consistency · rolling 10")).to_be_visible()
            no_overflow(page)
            page.locator('[data-chart-group="finishing"]').click()
            expect(page.get_by_role("heading",name="Checkout analysis",exact=True)).to_be_visible()
            expect(page.get_by_role("heading",name="Finishing segment frequency")).to_be_visible()
            expect(page.get_by_role("heading",name="Checkout efficiency by remaining score")).to_be_visible()
            expect(page.get_by_text("No declared per-dart X01 targets",exact=True)).to_be_visible()
            expect(page.get_by_role("heading",name="Recent checkout history")).to_be_visible()
            expect(page.get_by_role("heading",name="Checkout success · rolling 10")).to_be_visible()
            expect(page.get_by_role("img",name="Known checkouts",exact=True)).to_be_visible()
            no_overflow(page)
            assert len(requests)==before
            assert not errors,errors
            print(f"QA {engine}: weighted career and individual averages, interactive slider, graph categories, no extra network and mobile bounds verified",flush=True)
        browser.close()

@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_dartboard_and_equipment_mobile(tmp_path, engine):
    with sync_playwright() as pw:
        browser = getattr(pw,engine).launch(**({"args":["--no-sandbox"]} if engine=="chromium" else {}))
        page = browser.new_page(viewport={"width":390,"height":844}, is_mobile=True, has_touch=True)
        errors, requests = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append(r.url))
        with server(tmp_path/"dartboard.sqlite3") as base:
            page.goto(base+"/register")
            page.locator('[name=username]').fill("dartboardqa")
            page.locator('[name=display_name]').fill("Dartboard QA")
            page.locator('[name=password]').fill("a")
            page.get_by_role("button", name="Register", exact=True).click()
            page.wait_for_url(base+"/")
            page.goto(base+"/stats?game=x01&tab=graphs")
            filters = page.get_by_text("Advanced X01 filters", exact=True)
            expect(filters).to_be_visible()
            headers = {"X-CSRF-Token": page.locator("#stats-hub").get_attribute("data-csrf")}
            for kind, darts in (("bar",["MISS","D20"]), ("metal",["D20"])):
                r = page.request.post(base+"/api/matches", headers=headers,
                    data=dict(key=f"board-create-{kind}", start=40, dart_type=kind))
                assert r.status == 201, r.text()
                r = page.request.post(base+f"/api/matches/{r.json()['id']}/visits", headers=headers,
                    data=dict(key=f"board-visit-{kind}-01", revision=0, player=0, mode="dart",
                              darts=darts, checkout_attempts=len(darts)))
                assert r.status == 200, r.text()
            filters.click()
            page.locator("#stats-filter [name=start]").fill("40")
            page.locator("#stats-filter button").click()
            expect(page.locator("#graph-0 .chart-values")).to_contain_text("Career 80")
            count = len(requests)
            page.get_by_role("button", name="Dartboard", exact=True).tap()
            expect(page.get_by_text("3 recorded individual darts, including misses.")).to_be_visible()
            no_overflow(page)
            expect(page.get_by_role("row",name="Double 2 66.67%")).to_be_visible()
            detail = page.locator("[data-segment-detail]")
            page.get_by_role("button", name="Miss", exact=True).tap()
            expect(detail).to_have_text("Miss · 1 throw · 33.33%")
            page.locator('[data-segment="BULL"]').tap()
            expect(detail).to_have_text("Inner bull · 0 throws · 0%")
            bull = page.locator('[data-segment="BULL"]')
            bull.focus()
            bull.press("ArrowLeft")
            expect(detail).to_have_text("Outer bull · 0 throws · 0%")
            page.get_by_role("button", name="Equipment", exact=True).tap()
            expect(page.get_by_role("heading", name="Equipment comparison")).to_be_visible()
            expect(page.get_by_role("row", name="3-dart average 60 · 2 known darts 120 · 1 known dart", exact=True)).to_be_visible()
            expect(page.get_by_role("row", name="Checkout % (declared attempts) 50% · 2 attempts 100% · 1 attempt")).to_be_visible()
            no_overflow(page)
            assert len(requests) == count
            assert not errors, errors
            page.get_by_role("button",name="Improvement",exact=True).tap()
            expect(page.get_by_role("heading",name="Personal improvement")).to_be_visible()
            expect(page.get_by_role("heading",name="Last 100 recorded darts vs previous 100")).to_be_visible()
            expect(page.locator("#comparison-board")).to_contain_text("3 recorded individual darts")
            page.get_by_role("button",name="Previous sample",exact=True).tap()
            expect(page.locator("#comparison-board")).to_contain_text("No individual darts recorded")
            page.get_by_role("button",name="Latest sample",exact=True).tap()
            expect(page.locator("#comparison-board")).to_contain_text("3 recorded individual darts")
            no_overflow(page)
            assert len(requests)==count
            assert not errors,errors
            print(f"QA {engine} 390px: exact-dart board, equipment, improvement and local sample switching verified with zero extra requests",flush=True)
        browser.close()


@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_practice_progression_mobile(tmp_path, engine):
    with sync_playwright() as pw:
        browser=getattr(pw,engine).launch(**({"args":["--no-sandbox"]} if engine=="chromium" else {}))
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        errors=[];requests=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        with server(tmp_path/"progression.sqlite3") as base:
            page.goto(base+"/register")
            page.locator('[name=username]').fill("practiceqa")
            page.locator('[name=display_name]').fill("Practice QA")
            page.locator('[name=password]').fill("a")
            page.get_by_role("button",name="Register",exact=True).click()
            page.wait_for_url(base+"/")
            page.goto(base+"/stats?game=practice")
            headers={"X-CSRF-Token":page.locator("#stats-hub").get_attribute("data-csrf")}
            for kind,total in (("bar",60),("metal",90)):
                r=page.request.post(base+"/api/practice/attempts",headers=headers,data=dict(key=f"practice-create-{kind}",drill="P02",dart_type=kind))
                assert r.status==201,r.text()
                a=r.json()
                for i in range(10):
                    r=page.request.post(base+f"/api/practice/attempts/{a['id']}/throw",headers=headers,data=dict(key=f"practice-throw-{i:08}",revision=a["revision"],mode="total",total=total))
                    assert r.status==200,r.text()
                    a=r.json()
            page.goto(base+"/stats?game=practice&tab=graphs")
            expect(page.get_by_role("heading",name="Practice progression")).to_be_visible()
            expect(page.locator("#practice-trend .chart-values")).to_contain_text("Rolling 10 75")
            expect(page.locator("#practice-trend .chart-values")).to_contain_text("Recorded individual darts: 0")
            before=len(requests)
            expect(page.get_by_role("heading",name="Personal practice goal")).to_be_visible()
            page.locator("#practice-goal input").fill("70")
            page.get_by_role("button",name="Save goal",exact=True).click()
            expect(page.locator("#practice-goal-status")).to_have_text("Goal reached.")
            page.locator("#practice-trend input").fill("0")
            expect(page.locator("#practice-trend .chart-values")).to_contain_text("Session 60")
            assert len(requests)==before
            no_overflow(page)
            page.locator(".hub-filters summary").click()
            page.locator('[data-group="equipment"][data-value="bar"]').click()
            expect(page.locator("#practice-trend .chart-values")).to_contain_text("Rolling 10 60")
            expect(page.locator("#practice-goal-status")).to_have_text("No goal set.")
            page.locator("#practice-goal input").fill("70")
            page.get_by_role("button",name="Save goal",exact=True).click()
            expect(page.locator("#practice-goal-status")).to_have_text("Goal in progress.")
            page.reload()
            expect(page.locator("#practice-goal-status")).to_have_text("Goal in progress.")
            page.get_by_role("button",name="Clear goal",exact=True).click()
            expect(page.locator("#practice-goal-status")).to_have_text("No goal set.")
            page.get_by_role("button",name="Count Up",exact=True).click()
            expect(page.get_by_role("heading",name="3-dart average by game")).to_be_visible()
            expect(page.locator(".stat-value").first).to_have_text("1")
            no_overflow(page)
            assert not errors,errors
            print(f"QA {engine}: practice trend, aggregate coverage, local inspection, equipment filter, Count Up separation and mobile bounds verified",flush=True)
        browser.close()


@pytest.mark.parametrize("engine", ["chromium","webkit"])
def test_profile_progression_mobile(tmp_path,engine):
    with sync_playwright() as pw:
        browser=getattr(pw,engine).launch(**({"args":["--no-sandbox"]} if engine=="chromium" else {}))
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        errors=[];requests=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        with server(tmp_path/"profile.sqlite3") as base:
            page.goto(base+"/register")
            page.locator('[name=username]').fill("profileqa")
            page.locator('[name=display_name]').fill("Profile QA")
            page.locator('[name=password]').fill("a")
            page.get_by_role("button",name="Register",exact=True).click()
            page.wait_for_url(base+"/")
            page.goto(base+"/more")
            headers={"X-CSRF-Token":page.locator("#community").get_attribute("data-csrf")}
            for k in range(2):
                r=page.request.post(base+"/api/matches",headers=headers,data=dict(key=f"profile-create-{k:08}",start=501,dart_type="metal"))
                assert r.status==201,r.text()
                m=r.json()
                for i,darts in enumerate([["T20"]*3,["T20"]*3,["T20","T19","D12"]]):
                    r=page.request.post(base+f"/api/matches/{m['id']}/visits",headers=headers,data=dict(key=f"profile-visit-{i:08}",revision=i,player=0,mode="dart",darts=darts))
                    assert r.status==200,r.text()
            page.get_by_text("Profile filters",exact=True).click()
            page.locator("#profile-filter [name=scope]").select_option("solo")
            page.locator("#profile-filter [name=dart_type]").select_option("metal")
            page.locator("#profile-filter button").click()
            expect(page.locator("#profile-trend .chart-values")).to_contain_text("Rolling 50 167")
            expect(page.get_by_role("heading",name="Personal records")).to_be_visible()
            before=len(requests)
            page.locator("#profile-trend input").fill("0")
            expect(page.locator("#profile-trend .chart-values")).to_contain_text("Sample 1")
            assert len(requests)==before
            assert not page.locator("#privacy [name=public_profile]").is_checked()
            no_overflow(page)
            assert not errors,errors
            print(f"QA {engine}: private profile, comparable equipment/rules, career records, interactive local graph and mobile layout verified",flush=True)
        browser.close()


@pytest.mark.parametrize("engine", ["chromium","webkit"])
def test_release_stats_navigation_and_request_scope(tmp_path,engine):
    with sync_playwright() as pw:
        browser=getattr(pw,engine).launch(**({"args":["--no-sandbox"]} if engine=="chromium" else {}))
        page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        errors=[];requests=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        with server(tmp_path/"release-nav.sqlite3") as base:
            page.goto(base+"/register")
            page.locator('[name=username]').fill("releasenav")
            page.locator('[name=display_name]').fill("Release QA")
            page.locator('[name=password]').fill("a")
            page.get_by_role("button",name="Register",exact=True).click()
            page.wait_for_url(base+"/")
            page.goto(base+"/stats?tab=graphs")
            expect(page.locator('[data-group="game"][data-value="x01"]')).to_have_attribute("aria-pressed","true")
            assert page.locator(".hub-filters").count()==0
            page.get_by_text("Advanced X01 filters",exact=True).click()
            page.locator('[data-x01-equipment="bar"]').click()
            expect(page.get_by_text("X01 · 501 · straight in / double out · Bar Darts",exact=True)).to_be_visible()
            expect(page.locator('[data-x01-equipment="bar"]')).to_have_attribute("aria-pressed","true")
            page.locator("#stats-filter [name=start]").fill("40")
            page.locator("#stats-filter [name=dart_type]").select_option("metal")
            page.locator("#stats-filter button").click()
            expect(page.get_by_text("X01 · 40 · straight in / double out · Metal Darts",exact=True)).to_be_visible()
            headers={"X-CSRF-Token":page.locator("#stats-hub").get_attribute("data-csrf")}
            m=page.request.post(base+"/api/matches",headers=headers,data=dict(key="release-nav-create-0001",start=40,dart_type="metal")).json()
            r=page.request.post(base+f"/api/matches/{m['id']}/visits",headers=headers,data=dict(key="release-nav-visit-000001",revision=0,player=0,mode="dart",darts=["D20"],checkout_attempts=1))
            assert r.status==200,r.text()
            page.locator('[data-group="view"][data-value="overview"]').click()
            expect(page.get_by_role("heading",name="Performance trend")).to_be_visible()
            expect(page.locator("#stats-filter [name=start]")).to_have_value("40")
            expect(page.locator("#stats-filter [name=dart_type]")).to_have_value("metal")
            page.locator('[data-group="period"][data-value="20"]').click()
            expect(page.get_by_role("heading",name="Performance trend")).to_be_visible()
            expect(page.locator("#stats-filter [name=n]")).to_have_value("20")
            expect(page.locator("#stats-filter [name=start]")).to_have_value("40")
            page.get_by_text("More stats",exact=True).click()
            expect(page.get_by_role("heading",name="Personal records · lifetime")).to_be_visible()
            page.get_by_role("button",name="Checkout analysis",exact=True).click()
            expect(page.locator('[data-chart-group="finishing"]')).to_have_attribute("aria-pressed","true")
            expect(page.get_by_text("X01 · 40 · straight in / double out · Metal Darts",exact=True)).to_be_visible()
            before=len(requests)
            page.locator('[data-group="game"][data-value="count_up"]').click()
            expect(page.get_by_role("heading",name="Count Up",exact=True)).to_be_visible()
            assert not any("/api/game-stats?" in x for x in requests[before:])
            no_overflow(page)
            assert not errors,errors
            print(f"QA {engine}: truthful graph scope, retained X01 filters, no duplicate filter or unused Count Up graph request, mobile bounds verified",flush=True)
        browser.close()


@pytest.mark.parametrize("engine", ["chromium","webkit"])
def test_linked_match_review_mobile(tmp_path,engine):
    with sync_playwright() as pw:
        browser=getattr(pw,engine).launch(**({"args":["--no-sandbox"]} if engine=="chromium" else {}))
        a=browser.new_page(viewport={"width":390,"height":844})
        b=browser.new_page(viewport={"width":390,"height":844})
        errors=[]
        for p in (a,b):p.on("pageerror",lambda e:errors.append(str(e)))
        with server(tmp_path/"linked.sqlite3") as base:
            ids=[];headers=[]
            for p,name in ((a,"linkedhost"),(b,"linkedguest")):
                p.goto(base+"/register")
                p.locator('[name=username]').fill(name)
                p.locator('[name=display_name]').fill(name)
                p.locator('[name=password]').fill(PASSWORD)
                p.get_by_role("button",name="Register",exact=True).click()
                p.wait_for_url(base+"/")
                p.goto(base+"/more")
                h={"X-CSRF-Token":p.locator("#community").get_attribute("data-csrf")}
                headers.append(h)
                ids.append(p.request.get(base+"/api/me").json()["id"])
                assert p.request.post(base+"/api/community/privacy",headers=h,data=dict(public_profile=True,leaderboard_opt_in=False)).ok
            a.goto(base+"/play?opponent="+str(ids[1]))
            expect(a.get_by_text("Invite linkedguest (@linkedguest)",exact=True)).to_be_visible()
            expect(a.locator('[name=opponent_id]')).to_have_attribute("type","hidden")
            a.locator('[name=start]').fill("40")
            a.locator('[name=dart_type][value=bar]').check()
            a.get_by_role("button",name="Send invitation",exact=True).click()
            expect(a.get_by_role("heading",name="Invitation pending")).to_be_visible()
            m=a.request.get(base+"/api/matches").json()[0]
            b.goto(base+"/more?tab=linked")
            b.get_by_role("button",name="Review invitation",exact=True).click()
            b.locator("#linked-equipment").select_option("metal")
            b.get_by_role("button",name="Accept invitation").click()
            expect(b.get_by_text("linkedhost · accepted · 40 straight in / double out",exact=True)).to_be_visible()
            r=a.request.post(base+f"/api/matches/{m['id']}/visits",headers=headers[0],data=dict(key="linked-browser-finish",revision=0,player=0,mode="dart",darts=["D20"]))
            assert r.status==200,r.text()
            for p in (a,b):
                p.goto(base+"/more?tab=linked")
                p.get_by_role("button",name="Review result",exact=True).click()
                p.get_by_role("button",name="Confirm result").click()
                expect(p.get_by_role("button",name="Confirm result")).to_have_count(0)
                no_overflow(p)
            b.get_by_role("button",name="Head-to-head · same rules").click()
            expect(b.get_by_text("Career: 0 wins / 1 losses · Recent: 0 / 1",exact=True)).to_be_visible()
            b.get_by_role("button",name="Back to linked matches").click()
            delayed=[]
            pattern="**/api/community/linked/"+str(m["id"])+"?page=1"
            b.route(pattern,lambda route:delayed.append(route))
            with b.expect_request(lambda req:"/api/community/linked/"+str(m["id"])+"?page=1" in req.url):
                b.get_by_role("button",name="Review",exact=True).click()
            b.get_by_role("button",name="Players",exact=True).click()
            expect(b.get_by_role("heading",name="Discover players")).to_be_visible()
            assert len(delayed)==1
            with b.expect_response(lambda res:"/api/community/linked/"+str(m["id"])+"?page=1" in res.url):
                delayed[0].fulfill(response=delayed[0].fetch())
            b.unroute(pattern)
            expect(b.get_by_role("heading",name="Discover players")).to_be_visible()
            b.get_by_role("button",name="Linked matches",exact=True).click()
            b.get_by_text("Seasons and competitions",exact=True).click()
            b.get_by_role("button",name="Competitive seasons",exact=True).click()
            expect(b.get_by_text("Season ratings are not set up yet.",exact=True)).to_be_visible()
            expect(b.get_by_text("No seasons defined.",exact=True)).to_be_visible()
            b.get_by_role("button",name="Back to linked matches").click()
            b.get_by_text("Seasons and competitions",exact=True).click()
            b.get_by_role("button",name="Tournaments and leagues",exact=True).click()
            expect(b.get_by_text("Tournament rules are not set up yet.",exact=True)).to_be_visible()
            expect(b.get_by_text("No competition invitations.",exact=True)).to_be_visible()
            no_overflow(b)
            assert not errors,errors
        browser.close()
