"""Tests of 3.0's retreat farming (app/box_retreat.py) on a fake game: a stage that drops one of
three units' shards, drawn anew at each Go; the battle's pause menu, its Retreat and the question;
the stage's window coming back over the map. No game, no mod.

    python tests/retreat_test.py
"""
import json
import os
import pathlib
import sys
import tempfile
import traceback

os.environ.setdefault("TACMONKEY_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import box_play_test as B  # noqa: E402  (the fake event list, team screen, battle and results)
from flow_test import FakeGame, el  # noqa: E402

import box_farm  # noqa: E402
import box_play  # noqa: E402
import box_retreat  # noqa: E402
import genesis_farm  # noqa: E402
import stats  # noqa: E402

box_retreat.DROPS_WAIT = box_retreat.PAUSE_WAIT = 0.6   # these wait in real time

PAUSE = "BattleUI(Clone)/CanvasBoundsPanel/top/pause"
MENU = "QuestMenu(Clone)/CanvasBoundsPanel/root/window/"
RETREAT = MENU + "contents/menu/giveup"
ASK = "UICanvas(Clone)/Win_Btn_DecideCancel_Flx_C(Clone)/layout/Btn/"
STAGE_OK = "AdvanceQuestConfirm(Clone)/CanvasBoundsPanel/window/ok"


def battle(g):
    els = B.battle(g) if g.unpaused else [el("BattleUI(Clone)/auto", "Auto")]
    g.unpaused = True
    return els + [el(PAUSE, "")]


SCREENS = {**B.SCREENS, "battle": battle,
           "menu": [el("BattleUI(Clone)/auto", "Auto"), el(MENU + "close", ""), el(RETREAT, "Retreat")],
           "ask": [el(ASK + "Btn_Cancel", "Cancel"), el(ASK + "Btn_Decide", "Confirm")],
           "map": [el("AdvanceQuestEventMap(Clone)/node", ""), el(STAGE_OK, "OK")]}
MOVES = {**B.MOVES, ("battle", "/top/pause"): "menu", ("menu", "/menu/giveup"): "ask",
         ("menu", "/window/close"): "battle", ("ask", "/Btn_Decide"): "map",
         ("ask", "/Btn_Cancel"): "menu", ("map", "/window/ok"): "team"}
UNITS = ("Kuza", "Zain", "Orion")


def data(units=UNITS, tab=None):
    q = {"title": "Box Quest", "max": 3, "ap": 40,
         "loot": [{"name": f"{u} Soul Shard", "type": "UnitPiece", "iname": "IT_" + u} for u in units]}
    return {"format": 1, "events": {"ev1": {"name": "Box Event",
                                            "quests": [{**q, "tab": tab} if tab else q]}}}


class Farm(B.Farm):
    question = "Would you really like to retreat?"
    pong = "pong 1.3.6 1280x720"
    unreadable = False

    def send(self, cmd, timeout=8.0):
        g = self.g
        if cmd == "ping":
            return self.pong
        if cmd == "drops":
            assert self.pong >= "pong 1.3.6", "asked an old mod for the drops (it closes the line)"
            if self.unreadable:
                return "err TypeLoadException: gone"
            if not g.battles:
                return "none no battle scene"
            if g.at == "team" and g.pending:
                return 'ok {"quest":"","btlid":0,"units":[]}'    # loading
            return "ok " + json.dumps({"quest": "Q", "btlid": 100 + g.battles, "units": [
                {"i": 0, "side": "Player", "items": []},
                {"i": 4, "side": "Enemy", "items": [{"name": "Zeni", "num": 9}] + (
                    [{"name": f"{g.drop} Soul Shard", "num": 3}] if g.drop else [])}]})
        if cmd.startswith("texts Win_Btn_DecideCancel"):
            return "ok " + json.dumps(self.question)
        if cmd.startswith("itemsof") and g.at == "result":
            return (f"ok 1 ||| #1 name={g.drop} Soul Shard,type=UnitPiece "
                    "[text:3, text:(Owned: 40)]")
        return super().send(cmd, timeout)


def farm(drops, ticked=("Kuza",), units=UNITS, tab=None, moves=None, **kw):
    """drops: what each battle in turn has in it."""
    g = FakeGame(SCREENS, "list", {**MOVES, **(moves or {})}, delay=1)
    g.runs = g.used = g.battles = 0
    g.lose_on, g.drop, g.unpaused = set(), None, False
    todo, tap = list(drops), g.tap

    def go(p):
        tap(p)
        if g.taps[-1].endswith("/go") and g.pending and g.pending[0] == "battle":
            g.battles += 1
            g.drop, g.unpaused, g.battle_reads = todo.pop(0), False, 0
    g.tap = go
    f = Farm(g, retreat=set(ticked), **{"play": False, **kw})
    f.data = data(units, tab)
    f.skipped = []
    f.skip_stage = lambda name: (f.skipped.append(name), ({"Kuza": 3}, True))[1]
    return f, g


def n(g, end):
    return sum(t.endswith(end) for t in g.taps)


def t_wanted():
    w = box_retreat.wanted
    assert w(UNITS, {"Kuza", "Mira"}) == {"Kuza"}
    assert w(UNITS, UNITS) == set(), "every unit ticked: nothing to retreat for"
    assert w(UNITS, {"Mira"}) == set() and w(["Kuza"], {"Kuza"}) == set() and w([], []) == set()
    assert [box_retreat.most(v) for v in (None, "", "x", 0, "12", 999)] == [30, 30, 30, 1, 12, 200]


def t_mod_and_replies():
    r = box_retreat.mod_ready
    assert r("pong 1.3.6 1x1") and r("pong 1.10.0 1x1") and not r("pong 1.3.5 1x1") and not r(None)
    p = box_retreat.parse_battle
    assert p(None) is None and p("none no battle yet") is None and p("ok {broken") is None
    assert p('ok {"btlid":0,"units":[]}') is None
    assert p('ok {"btlid":7,"units":[{"items":[{"name":"Eins\'s Soul Shard","num":2}]},'
             '{"items":[{"name":"Eins\'s Soul Shard","num":1},{"name":"Zeni","num":5}]}]}') == (7, {"Eins": 3})


def t_names_with_tags_and_hard_spaces():
    """3.1.3: the game's own name can hold a tag or non-breaking spaces."""
    for name in ("Ais Wallenstein Soul Shard <br>", "Ais\xa0Wallenstein Soul\xa0Shard",
                 "Ais Wallenstein's Soul Shard"):
        got = box_retreat.parse_battle("ok " + json.dumps(
            {"btlid": 7, "units": [{"items": [{"name": name, "num": 1}, {"num": 2}]}]}))
        assert got == (7, {"Ais Wallenstein": 1}), (name, got)


def t_retreats_until_the_ticked_unit_drops():
    f, g = farm(["Zain", "Orion", "Kuza", "Kuza", "Zain", "Kuza"])
    assert f.run(["Kuza"]) == "Finished.", f.logs
    assert g.runs == 3 and g.used == 3, (g.runs, g.used)       # only the battles played out count
    assert f.shards == {"Kuza": 9}, f.shards
    assert n(g, "/menu/giveup") == n(g, "/Btn_Decide") == n(g, "/window/ok") == 3, g.taps
    assert n(g, "/go") == 6 and not f.skipped, g.taps
    text = "\n".join(f.logs)
    assert "leaving each battle without Kuza" in text and "Kuza x9, 3 retreats" in text, text
    assert "after 2 retreats (Zain, Orion)" in text and "right away" in text, text
    assert "after 1 retreat (Zain)" in text and "(3 retreats)" in text, text


def t_stages_with_nothing_to_wait_for_run_as_before():
    f, g = farm([], ticked=UNITS)                    # all three ticked
    assert f.run(list(UNITS)) == "Finished." and f.skipped == ["Box Quest"] and not g.battles
    f, g = farm([], units=("Kuza",))                 # only the ticked unit drops there
    assert f.run(["Kuza"]) == "Finished." and f.skipped == ["Box Quest"] and not g.battles
    f, g = farm([], tab="Extra")                     # EX stages: skip tickets only
    assert f.run([], ex={"ev1"}) == "Finished." and len(f.skipped) == 1 and not g.battles
    f, g = farm(["Zain"] * 3, ticked=UNITS, play=True)   # on auto: played, never left
    assert f.run(list(UNITS)) == "Finished." and g.runs == 3 and not n(g, "/top/pause")


def t_the_limit_is_per_run():
    f, g = farm(["Zain"] * 3 + ["Orion"] * 3 + ["Kuza"], retreat_most=2)
    assert f.run(["Kuza"]) == "Finished.", f.logs
    assert n(g, "/menu/giveup") == 4 and g.runs == 3, (g.taps, g.runs)
    assert f.shards == {"Zain": 3, "Orion": 3, "Kuza": 3}, f.shards
    assert sum("that's the limit" in m for m in f.logs) == 2, f.logs


def t_unreadable_drops_never_retreat():
    f, g = farm(["Zain"] * 3)
    f.unreadable = True
    assert f.run(["Kuza"]) == "Finished." and g.runs == 3 and not n(g, "/top/pause"), g.taps
    assert sum("couldn't read which shard" in m for m in f.logs) == 3, f.logs
    f, g = farm([None] * 3)     # read, but no shard in it: the same
    assert f.run(["Kuza"]) == "Finished." and g.runs == 3 and not n(g, "/top/pause"), g.taps


def t_old_mod_farms_as_before():
    f, g = farm([])
    f.pong = "pong 1.3.5 1280x720"
    assert f.run(["Kuza"]) == "Finished." and f.skipped == ["Box Quest"], f.logs
    assert any("1.3.6" in m for m in f.logs), f.logs


def t_another_question_is_cancelled():
    f, g = farm(["Zain"] * 3)
    f.question = "Use 10 Gems to continue?"
    assert f.run(["Kuza"]) == "Finished.", f.logs
    assert not n(g, "/Btn_Decide") and n(g, "/Btn_Cancel") == 3, g.taps
    assert n(g, "/window/close") == 3 and g.runs == 3, g.taps      # the menu closed, played out


def t_pause_button_that_never_comes():
    global SCREENS
    keep, SCREENS = SCREENS, {**SCREENS, "battle": B.battle}
    try:
        f, g = farm(["Zain"] * 3)
        assert f.run(["Kuza"]) == "Finished." and g.runs == 3, f.logs
        assert sum("couldn't leave the battle" in m for m in f.logs) == 3, f.logs
    finally:
        SCREENS = keep


def t_back_on_the_list_opens_the_stage_again():
    """An event whose stage has no window to come back: the farm opens the stage once more, and
    the retreats so far still count towards the limit."""
    f, g = farm(["Zain", "Orion", "Zain", "Kuza", "Kuza"], retreat_most=2,
                moves={("ask", "/Btn_Decide"): "list"})
    f.lag = 0.05
    assert f.run(["Kuza"]) == "Finished.", f.logs
    assert n(g, "/menu/giveup") == 2 and g.runs == 3, (g.taps, g.runs, f.logs)
    assert f.shards == {"Zain": 3, "Kuza": 6}, f.shards


def t_out_of_ap_after_a_retreat():
    f, g = farm(["Zain"], leaves={"per": 1, "most": 0, "floor": None},
                moves={("map", "/window/ok"): "apwindow"})
    assert "Leaf limit" in f.run(["Kuza"]), f.logs
    assert g.runs == 0 and n(g, "/menu/giveup") == 1, g.taps


def t_lost_after_a_retreat_stops():
    f, g = farm(["Zain", "Kuza"])
    g.lose_on = {1}
    assert f.run(["Kuza"]) == "Lost a battle on auto - stopped.", f.logs
    assert B.CONTINUE not in g.taps and not any(t.endswith("btn_giveup") for t in g.taps), g.taps


def t_battle_menu_is_not_a_lost_battle():
    f, g = farm([])
    p = box_play.BoxPlayer(f)
    g.at = "menu"
    assert p.state()[0] == "battle"
    g.at = "lost"
    try:
        p.state()
    except box_play.BattleLost:
        return
    raise AssertionError("the lost screen wasn't seen")


def t_stats_say_how_many():
    lines, real = [], stats.event
    stats.event = lambda kind, **k: lines.append((kind, k))
    try:
        f, g = farm(["Zain", "Kuza", "Kuza", "Kuza"])
        f.run(["Kuza"])
    finally:
        stats.event = real
    st = [k for kind, k in lines if kind == "stage"]
    assert len(st) == 1 and st[0]["retreats"] == 1 and st[0]["auto"] and st[0]["runs"] == 3, lines


def t_genesis_hard():
    f = genesis_farm.GenesisFarm(mode="hard", counter=box_farm.DayCounter(), retreat={"Mira"})
    st = {"stage": "19-1", "hard": 1, "chapter": 19, "chapter_name": "X"}
    seen = {}
    f.set_mode = lambda: None
    f.tap = f.sleep = lambda p: None
    f.popup_title, f.popup_attempts, f.on_team = lambda: "Hard 1", lambda: (0, 3), lambda: True
    f.back_after_play = f.back_to_map = lambda *a: None

    class P:
        got, parties, on_parties, want, stage_retreats = {}, [], None, None, {}

        def play_stage(self, name, runs, back_here, party):
            seen.update(want=set(self.want), runs=runs)
            return {"Mira": 3}, runs
    f._player = P()
    f.title_re, f.skip_stage = "Hard", lambda key: (seen.update(skipped=key), ({"Mira": 1}, True))[1]
    f.stage_units = {"19-1": {"Mira", "Nyx"}}
    f.farm_stage(st)
    assert seen == {"want": {"Mira"}, "runs": 3}, seen
    seen.clear()
    f.stage_units = {"19-1": {"Mira"}}
    f.farm_stage(st)
    assert seen == {"skipped": "19-1"}, seen
    ex = genesis_farm.GenesisFarm(mode="extra", retreat={"Mira"})
    assert ex.retreat is None, "Ex Genesis is only ever skip-ticketed"


def main():
    tests = [(k, f) for k, f in globals().items() if k.startswith("t_") and callable(f)]
    bad = 0
    for name, fn in tests:
        try:
            fn()
            print(f"pass  {name}")
        except Exception:
            bad += 1
            print(f"FAIL  {name}")
            traceback.print_exc()
    print(f"\n{len(tests) - bad} of {len(tests)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
