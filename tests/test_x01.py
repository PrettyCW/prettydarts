import pytest
from x01 import (Rules, LegState, MatchRules, RuleError, STARTS, initial,
                 achievable_scores, checkout_routes, score_darts, score_total,
                 start_match, play_darts, play_total, required_wins)


@pytest.mark.parametrize("start", [*STARTS, 1234])
def test_start(start):
    r = Rules(start)
    assert initial(r) == LegState(start, True)
    assert initial(Rules(start, "double")) == LegState(start, False)


@pytest.mark.parametrize("invalid", [0, 1, -1, True, 1.5, 10002])
def test_invalid_start(invalid):
    with pytest.raises(RuleError):
        Rules(invalid)


@pytest.mark.parametrize("n", [179,178,176,175,173,172,169,166,163])
def test_impossible_scores(n):
    assert n not in achievable_scores()
    with pytest.raises(RuleError):
        score_total(Rules(), LegState(501,True), n)


@pytest.mark.parametrize("n", [0,1,26,41,45,60,81,85,100,140,171,177,180])
def test_legal_totals(n):
    v = score_total(Rules(), LegState(501,True), n)
    assert (v.credited,v.raw_score,v.dart_count,v.darts,v.source) == (n,n,3,None,"total")
    assert v.after.remaining == 501-n


def test_exact_dart_values():
    v = score_darts(Rules(),LegState(501,True),["25","BULL","MISS"])
    assert (v.raw_score,v.credited,v.dart_count,v.darts) == (75,75,3,("25","BULL","MISS"))
    assert score_darts(Rules(),LegState(501,True),["T20"]*3).credited == 180


@pytest.mark.parametrize("darts", [[],["T20"],["T20"]*4,["T25","S20","MISS"],["S0","S1","S2"]])
def test_bad_exact_visit(darts):
    with pytest.raises(RuleError):
        score_darts(Rules(),LegState(501,True),darts)


@pytest.mark.parametrize("before,darts,raw", [(40,["T20"],60),(40,["S20","T20"],80),(41,["D20"],40),(20,["S20"],20)])
def test_bust(before,darts,raw):
    state=LegState(before,True)
    v=score_darts(Rules(),state,darts)
    assert v.bust and v.after==state and v.credited==0 and v.raw_score==raw and v.dart_count==len(darts)
    with pytest.raises(RuleError):
        score_darts(Rules(),state,darts+["MISS"])


def test_double_in():
    r=Rules(101,"double")
    v=score_darts(r,initial(r),["T20","D20","S20"])
    assert v.raw_score==120 and v.credited==60 and v.after==LegState(41,True)
    assert v.opening_double=="D20"
    v=score_darts(r,initial(r),["D20","T20"])
    assert v.bust and v.after==initial(r)
    v=score_darts(r,initial(r),["25","T20","MISS"])
    assert v.credited==0 and v.raw_score==85 and not v.after.opened


def test_aggregate_double_in():
    r=Rules(101,"double")
    v=score_total(r,initial(r),60,raw_score=120,opening_double="D20")
    assert v.after==LegState(41,True) and v.darts is None
    assert score_total(r,initial(r),60).raw_score is None
    v=score_total(r,initial(r),bust=True,dart_count=2,raw_score=100,opening_double="D20")
    assert v.after==initial(r) and v.credited==0
    with pytest.raises(RuleError):
        score_total(r,initial(r),1)
    assert score_total(r,initial(r),60,raw_score=60,opening_double="D19").credited == 60
    with pytest.raises(RuleError):
        score_total(r,initial(r),60,raw_score=59,opening_double="D19")


@pytest.mark.parametrize("out,remaining,darts,won", [
    ("straight",1,["S1"],True),("straight",2,["S1","MISS","MISS"],False),
    ("double",40,["D20"],True),("double",50,["BULL"],True),
    ("double",60,["S20","D20"],True),("double",170,["T20","T20","BULL"],True),
    ("master",60,["T20"],True),("master",50,["BULL"],True)])
def test_checkout(out,remaining,darts,won):
    r=Rules(out_rule=out)
    v=score_darts(r,LegState(remaining,True),darts)
    assert v.checkout==won and not v.bust and v.dart_count==len(darts)
    if won:
        assert v.after.remaining==0
        with pytest.raises(RuleError):
            score_darts(r,LegState(remaining,True),darts+["MISS"])
        total=score_total(r,LegState(remaining,True),remaining,checkout=True,
                          dart_count=len(darts),finishing_segment=darts[-1])
        assert total.checkout and total.dart_count==len(darts) and total.darts is None


def test_total_checkout_validation():
    s=LegState(170,True)
    r=Rules()
    with pytest.raises(RuleError): score_total(r,s,170)
    with pytest.raises(RuleError): score_total(r,s,170,checkout=True,dart_count=2,finishing_segment="BULL")
    with pytest.raises(RuleError): score_total(r,s,170,checkout=True,dart_count=3,finishing_segment="D20")
    with pytest.raises(RuleError): score_total(r,LegState(40,True),40,checkout=True,dart_count=1)
    with pytest.raises(RuleError): score_total(r,LegState(40,True),40,checkout=True,finishing_segment="D20")
    with pytest.raises(RuleError): score_total(r,LegState(40,True),39)
    with pytest.raises(RuleError): score_total(r,LegState(40,True),20,dart_count=2)
    with pytest.raises(RuleError): score_total(r,LegState(40,True),40,checkout=True,dart_count=1,finishing_segment="T20")


def test_explicit_bust():
    r=Rules()
    s=LegState(40,True)
    v=score_total(r,s,bust=True)
    assert v.dart_count is None and v.raw_score is None and v.darts is None and v.after==s
    assert score_total(r,s,bust=True,dart_count=1,raw_score=60).bust
    with pytest.raises(RuleError): score_total(r,s,bust=True,dart_count=1,raw_score=0)
    with pytest.raises(RuleError): score_total(r,LegState(501,True),bust=True)
    assert not score_total(r,s,0).bust


def test_checkout_intent():
    r=Rules()
    s=LegState(40,True)
    assert score_darts(r,s,["MISS","MISS","D20"],checkout_attempts=3).checkout_attempts==3
    assert score_darts(r,s,["MISS","MISS","MISS"]).checkout_attempts is None
    with pytest.raises(RuleError): score_darts(r,s,["D20"],checkout_attempts=0)
    with pytest.raises(RuleError): score_darts(r,LegState(501,True),["MISS"]*3,checkout_attempts=1)
    assert score_total(r,s,40,checkout=True,dart_count=3,finishing_segment="D20",checkout_attempts=3).checkout
    with pytest.raises(RuleError): score_total(r,LegState(170,True),170,checkout=True,dart_count=3,finishing_segment="BULL",checkout_attempts=2)


@pytest.mark.parametrize("out,remaining", [("double",2),("double",40),("double",170),("master",180),("straight",1),("straight",180)])
def test_suggestions(out,remaining):
    r=Rules(out_rule=out)
    s=LegState(remaining,True)
    routes=checkout_routes(r,s)
    assert routes and len(routes)<=5
    assert list(map(len,routes))==sorted(map(len,routes))
    for route in routes:
        assert score_darts(r,s,route).checkout


@pytest.mark.parametrize("remaining",[159,162,163,165,166,168,169,171,180,501])
def test_no_double_out_route(remaining):
    assert checkout_routes(Rules(),LegState(remaining,True))==()


def test_match_and_alternating_starter():
    s=start_match(MatchRules(Rules(40),players=2,legs=3,legs_format="best_of"))
    with pytest.raises(RuleError): play_darts(s,1,["D20"])
    t=play_total(s,0,0)
    assert t.state.active==1 and t.visit.darts is None
    t=play_darts(t.state,1,["D20"])
    assert t.leg_winner==1 and t.state.starter==1 and t.state.active==1
    assert t.state.leg_wins==(0,1) and t.state.states==(LegState(40,True),)*2
    t=play_total(t.state,1,40,checkout=True,dart_count=1,finishing_segment="D20")
    assert t.match_winner==1 and t.state.winner==1
    assert t.state.completed_legs==2
    with pytest.raises(RuleError): play_darts(t.state,1,["D20"])
    assert s.leg_wins==(0,0)


def test_set_progression():
    s=start_match(MatchRules(Rules(40),players=2,legs=1,sets=3,sets_format="best_of"))
    t=play_darts(s,0,["D20"])
    assert t.set_winner==0 and t.match_winner is None and t.state.set_wins==(1,0)
    assert t.state.set_leg_wins==(0,0) and t.state.active==1
    t=play_darts(t.state,1,["D20"])
    t=play_darts(t.state,0,["D20"])
    assert t.match_winner==0 and t.state.set_wins==(2,1) and t.state.leg_wins==(2,1)


def test_multiplayer_and_solo():
    s=start_match(MatchRules(Rules(40),players=3,legs=2,starting_player=2))
    assert play_darts(s,2,["T20"]).state.active==0
    solo=start_match(MatchRules(Rules(40),legs=2))
    t=play_darts(solo,0,["D20"])
    assert t.match_winner is None and t.state.active==0
    assert play_darts(t.state,0,["D20"]).match_winner==0
    with pytest.raises(RuleError): required_wins(4,"best_of")
    with pytest.raises(RuleError): MatchRules(players=3,legs=3,legs_format="best_of")
