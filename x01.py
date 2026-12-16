"""Version 1 X01 rules. Pure, immutable and independent of HTTP/storage.

An aggregate visit is validated by existence of a legal route. Such a route
is never returned as a played dart or persisted as an observation.
"""
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Literal

RULE_VERSION = 1
STARTS = (101, 170, 201, 301, 501, 701, 901)
SEGMENTS = {"MISS": 0, "25": 25, "BULL": 50}
SEGMENTS.update({f"{ring}{n}": n * m for ring, m in (("S", 1), ("D", 2), ("T", 3)) for n in range(1, 21)})
DOUBLES = frozenset([f"D{n}" for n in range(1, 21)] + ["BULL"])
TRIPLES = frozenset(f"T{n}" for n in range(1, 21))
# Targets and suggestions use these. Singles can also be recorded by side (SI inner, SO outer).
BOARD = tuple(SEGMENTS)
SEGMENTS.update({f"S{side}{n}": n for side in "IO" for n in range(1, 21)})


def base(segment):
    """The scoring segment: an inner or outer single is still that single."""
    return "S" + segment[2:] if segment[:2] in ("SI", "SO") else segment


SCORES = frozenset(SEGMENTS.values())


class RuleError(ValueError):
    pass


def integer(n, low, high, label):
    if type(n) is not int or not low <= n <= high:
        raise RuleError(f"Invalid {label}")
    return n


def required_wins(value, mode):
    integer(value, 1, 99, "match length")
    if mode == "first_to":
        return value
    if mode == "best_of" and value % 2:
        return value // 2 + 1
    raise RuleError("Best-of length must be odd")


@dataclass(frozen=True)
class Rules:
    start: int = 501
    in_rule: Literal["straight", "double"] = "straight"
    out_rule: Literal["straight", "double", "master"] = "double"

    def __post_init__(self):
        integer(self.start, 2, 10001, "starting score")
        if self.in_rule not in ("straight", "double") or self.out_rule not in ("straight", "double", "master"):
            raise RuleError("Invalid X01 rules")


@dataclass(frozen=True)
class LegState:
    remaining: int
    opened: bool

    def __post_init__(self):
        integer(self.remaining, 0, 10001, "remaining score")
        if type(self.opened) is not bool:
            raise RuleError("Invalid opened state")


@dataclass(frozen=True)
class Visit:
    before: LegState
    after: LegState
    raw_score: int | None
    credited: int
    dart_count: int | None
    bust: bool
    checkout: bool
    darts: tuple[str, ...] | None
    source: Literal["dart", "total"]
    checkout_attempts: int | None = None
    opening_double: str | None = None
    finishing_segment: str | None = None


def initial(rules):
    return LegState(rules.start, rules.in_rule == "straight")


def _validate_state(rules, state):
    if state.remaining == 0:
        raise RuleError("Leg already completed")
    if state.remaining > rules.start or (not state.opened and
        (rules.in_rule == "straight" or state.remaining != rules.start)):
        raise RuleError("Invalid leg state")
    if state.remaining == 1 and rules.out_rule != "straight":
        raise RuleError("Invalid remainder for out rule")


def _step(rules, state, segment):
    """Return tentative state, bust and checkout for one legal board hit."""
    if segment not in SEGMENTS:
        raise RuleError("Invalid dart segment")
    if not state.opened and segment not in DOUBLES:
        return state, False, False
    remaining = state.remaining - SEGMENTS[segment]
    legal_out = (rules.out_rule == "straight" or segment in DOUBLES or
                 (rules.out_rule == "master" and segment in TRIPLES))
    if remaining < 0 or (remaining == 1 and rules.out_rule != "straight") or (remaining == 0 and not legal_out):
        return state, True, False
    return LegState(remaining, True), False, remaining == 0


def _eligible(rules, state):
    """One dart could legally finish from this exact state."""
    return any(_step(rules, state, s)[2] for s in SEGMENTS if SEGMENTS[s] == state.remaining)


def _attempts(value, count, won, eligible):
    if value is None:
        return
    integer(value, int(won), count, "checkout attempts")
    if value > eligible:
        raise RuleError("More checkout attempts than possible finishing opportunities")


def score_darts(rules, state, darts, *, checkout_attempts=None):
    _validate_state(rules, state)
    darts = tuple(darts)
    integer(len(darts), 1, 3, "dart count")
    current = state
    raw = opportunities = 0
    opening = None
    bust = won = False
    for i, segment in enumerate(darts):
        if bust or won:
            raise RuleError("Cannot throw after bust or checkout")
        if segment not in SEGMENTS:
            raise RuleError("Invalid dart segment")
        opportunities += _eligible(rules, current)
        raw += SEGMENTS[segment]
        previous = current
        current, bust, won = _step(rules, current, segment)
        if not previous.opened and segment in DOUBLES:
            opening = segment
    if len(darts) != 3 and not (bust or won):
        raise RuleError("A normal visit requires three darts")
    _attempts(checkout_attempts, len(darts), won, opportunities)
    after = state if bust else current
    return Visit(state, after, raw, state.remaining-after.remaining, len(darts),
                 bust, won, darts, "dart", checkout_attempts, opening,
                 darts[-1] if won else None)


@lru_cache(maxsize=256)
def achievable_scores(count=3):
    integer(count, 1, 3, "dart count")
    values = {0}
    for _ in range(count):
        values = {a+b for a in values for b in SCORES}
    return frozenset(values)


def _route_exists(rules, before, credited, count, bust, won, raw_score,
                  opening_double, finishing_segment, attempts):
    """Memoized feasibility search. No hypothetical hits escape this function."""
    @lru_cache(maxsize=None)
    def visit(current, raw, depth, opening, eligible):
        if raw_score is not None and (raw > raw_score or raw + 60*(count-depth) < raw_score):
            return False
        if not bust and current.remaining < before.remaining-credited:
            return False
        if not bust and current.remaining - 60*(count-depth) > before.remaining-credited:
            return False
        for segment, points in ((s, SEGMENTS[s]) for s in BOARD):
            next_raw = raw + points
            if raw_score is not None and next_raw > raw_score:
                continue
            opened = opening
            if not current.opened and segment in DOUBLES:
                if opening_double is not None and segment != opening_double:
                    continue
                opened = True
            after, broke, finished = _step(rules, current, segment)
            next_eligible = eligible + _eligible(rules, current) if attempts is not None else 0
            final = depth + 1 == count
            if not final:
                if not broke and not finished and visit(after, next_raw, depth+1, opened, next_eligible):
                    return True
                continue
            if broke != bust or finished != won:
                continue
            if raw_score is not None and next_raw != raw_score:
                continue
            if opening_double is not None and not opened:
                continue
            if finishing_segment is not None and segment != finishing_segment:
                continue
            if attempts is not None and next_eligible < attempts:
                continue
            if (0 if broke else before.remaining-after.remaining) == credited:
                return True
        return False
    return visit(before, 0, 0, False, 0)


def score_total(rules, state, total=None, *, dart_count=None, bust=False,
                checkout=False, finishing_segment=None, opening_double=None,
                raw_score=None, checkout_attempts=None):
    """Accept credited total, not a fabricated list of segments.

    Normal visits use three darts. Explicit busts can retain unknown count/raw
    score. Checkout requires actual count and a declared finishing segment for
    double/master out. For unopened double-in visits the raw score can be
    supplied separately; credited points are always the entered total.
    """
    _validate_state(rules, state)
    if type(bust) is not bool or type(checkout) is not bool or (bust and checkout):
        raise RuleError("Invalid visit outcome")
    if bust:
        if total is not None:
            integer(total, 0, 0, "credited bust total")
        total = 0
    else:
        integer(total, 0, 180, "credited total")
        if checkout != (total == state.remaining):
            raise RuleError("Checkout must be explicitly confirmed")
    if dart_count is not None:
        integer(dart_count, 1, 3, "dart count")
    if checkout and dart_count is None:
        raise RuleError("Checkout requires actual dart count")
    if not bust and not checkout:
        if dart_count is not None and dart_count != 3:
            raise RuleError("A normal visit requires three darts")
        dart_count = 3
    if raw_score is not None:
        integer(raw_score, 0, 180, "raw score")
    if not bust and state.opened:
        if raw_score is not None and raw_score != total:
            raise RuleError("Raw and credited score disagree")
        raw_score = total
    if opening_double is not None and (state.opened or opening_double not in DOUBLES):
        raise RuleError("Invalid opening double")
    if finishing_segment is not None and (not checkout or finishing_segment not in SEGMENTS or finishing_segment == "MISS"):
        raise RuleError("Invalid finishing segment")
    if checkout and rules.out_rule != "straight" and finishing_segment is None:
        raise RuleError("Finishing segment required")
    if checkout_attempts is not None:
        integer(checkout_attempts, int(checkout), dart_count or 3, "checkout attempts")
    counts = (dart_count,) if dart_count is not None else (1, 2, 3)
    if not any((raw_score is None or raw_score in achievable_scores(n)) and
               (checkout_attempts is None or checkout_attempts <= n) and
               _route_exists(rules, state, total, n, bust, checkout, raw_score,
                             opening_double, finishing_segment, checkout_attempts)
               for n in counts):
        raise RuleError("No legal visit matches the entered information")
    after = state if bust else LegState(state.remaining-total, state.opened or total > 0)
    return Visit(state, after, raw_score, total, dart_count, bust, checkout, None,
                 "total", checkout_attempts, opening_double, finishing_segment)


def checkout_routes(rules, state, limit=5, max_darts=3):
    """Suggest legal routes, never observations; shortest first."""
    _validate_state(rules, state)
    integer(limit, 1, 50, "route limit")
    integer(max_darts, 1, 3, "dart limit")
    if state.remaining > max_darts*60:
        return ()
    finals = ("D20","D16","D18","D12","D10","D8","BULL","D4","D2","D1")
    finish_order = tuple(dict.fromkeys(finals + tuple(sorted(BOARD, key=lambda s: (-SEGMENTS[s], s)))))
    scoring_order = tuple(sorted((s for s in BOARD if s != "MISS"), key=lambda s: (-SEGMENTS[s], s)))
    routes = []
    def walk(current, path, left):
        if len(routes) >= limit or current.remaining > left*60:
            return
        for s in (finish_order if left == 1 else scoring_order):
            after, bust, won = _step(rules, current, s)
            if bust:
                continue
            if won and left == 1:
                routes.append(path+(s,))
            elif not won and left > 1:
                walk(after, path+(s,), left-1)
            if len(routes) >= limit:
                return
    for n in range(1,max_darts+1):
        walk(state, (), n)
        if len(routes) >= limit:
            break
    return tuple(routes)


@dataclass(frozen=True)
class MatchRules:
    x01: Rules = Rules()
    players: int = 1
    legs: int = 1
    legs_format: Literal["first_to","best_of"] = "first_to"
    sets: int | None = None
    sets_format: Literal["first_to","best_of"] = "first_to"
    starting_player: int = 0

    def __post_init__(self):
        integer(self.players, 1, 16, "player count")
        integer(self.starting_player, 0, self.players-1, "starter")
        required_wins(self.legs, self.legs_format)
        if self.sets is not None:
            required_wins(self.sets, self.sets_format)
        if (self.players > 2 and (self.legs_format == "best_of" or
             self.sets is not None and self.sets_format == "best_of")):
            raise RuleError("Best-of is limited to solo or two players")


@dataclass(frozen=True)
class MatchState:
    rules: MatchRules
    states: tuple[LegState, ...]
    active: int
    starter: int
    leg_wins: tuple[int, ...]
    set_leg_wins: tuple[int, ...]
    set_wins: tuple[int, ...]
    completed_legs: int = 0
    winner: int | None = None


@dataclass(frozen=True)
class Turn:
    player: int
    visit: Visit
    leg_winner: int | None
    set_winner: int | None
    match_winner: int | None
    state: MatchState


def start_match(rules=MatchRules()):
    zeros = (0,)*rules.players
    return MatchState(rules, (initial(rules.x01),)*rules.players,
                      rules.starting_player, rules.starting_player, zeros, zeros, zeros)


def _increment(values, index):
    return tuple(v+int(i==index) for i,v in enumerate(values))


def _apply(state, player, visit):
    rules = state.rules
    states = tuple(visit.after if i==player else s for i,s in enumerate(state.states))
    if not visit.checkout:
        return Turn(player, visit, None, None, None,
                    replace(state, states=states, active=(player+1)%rules.players))
    leg_wins = _increment(state.leg_wins, player)
    set_legs = _increment(state.set_leg_wins, player)
    sets = state.set_wins
    set_winner = winner = None
    if set_legs[player] >= required_wins(rules.legs, rules.legs_format):
        if rules.sets is None:
            winner = player
        else:
            set_winner = player
            sets = _increment(sets, player)
            if sets[player] >= required_wins(rules.sets, rules.sets_format):
                winner = player
            else:
                set_legs = (0,)*rules.players
    starter = (state.starter+1)%rules.players if winner is None else state.starter
    new_state = replace(state, states=(initial(rules.x01),)*rules.players if winner is None else states,
                        active=starter if winner is None else player, starter=starter,
                        leg_wins=leg_wins, set_leg_wins=set_legs, set_wins=sets,
                        completed_legs=state.completed_legs+1, winner=winner)
    return Turn(player, visit, player, set_winner, winner, new_state)


def _check_turn(state, player):
    if state.winner is not None:
        raise RuleError("Match already completed")
    integer(player, 0, state.rules.players-1, "player")
    if player != state.active:
        raise RuleError("Not this player's turn")


def play_darts(state, player, darts, **details):
    _check_turn(state, player)
    return _apply(state, player, score_darts(state.rules.x01, state.states[player], darts, **details))


def play_total(state, player, total=None, **details):
    _check_turn(state, player)
    return _apply(state, player, score_total(state.rules.x01, state.states[player], total, **details))
