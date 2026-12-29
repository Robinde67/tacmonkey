"""Tests of the team scan (app/team_scan.py, Api's "team_scan" run) on a fake team screen: a
scrolling team list, a stage with its own team, another screen. No game, no mod.

    python tests/team_scan_test.py
"""
import os
import pathlib
import shutil
import sys
import tempfile
import time
import traceback

DATA = pathlib.Path(os.environ.setdefault("TACMONKEY_DATA", tempfile.mkdtemp()))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))

import api  # noqa: E402
import team_scan  # noqa: E402
import web_models  # noqa: E402

TOP = "EventQuest/PartyEditor2(Clone)/CanvasBoundsPanel/main/"
LIST = TOP + "Team/bg/Pulldown_bg/Scroll_View/Viewport/Pulldown_contents/"
SHOW = 8   # rows the list shows at once


class Game:
    """The team screen: a button with the picked team's name, a list of all of them when open."""

    def __init__(self, names, picked=0, screen="team", opens=True, shuts=True):
        self.names, self.picked, self.screen = names, picked, screen
        self.opens, self.shuts = opens, shuts   # the button opens it, and closes it again
        self.open, self.at, self.sent, self.picks = False, 0, [], []

    def elements(self, usable=False):
        el = lambda path, text, x, y: {"path": path, "text": text, "x": x, "y": y,  # noqa: E731
                                       "top": True, "on": True}
        if self.screen == "home":
            return [el("HomeBG/quest", "Quest", 0.5, 0.5)]
        go = el(TOP + "w/go", "Go", 0.9, 0.9)
        if self.screen == "fixed":
            return [go]
        now = self.names[self.picked]
        if not self.open:
            return [go, el(TOP + "Team", now, 0.25, 0.2)]
        # the picked name first, each name once: as the mod joins the button's texts
        every = " | ".join(dict.fromkeys([now, *self.names]))
        rows = [el(f"{LIST}Item_{i}", n, 0.25, round(0.3 + 0.07 * (i - self.at), 3))
                for i, n in enumerate(self.names) if self.at <= i < self.at + SHOW]
        return [go, el(TOP + "Team", every, 0.25, 0.2), *rows]

    def send(self, cmd, timeout=8.0):
        self.sent.append(cmd)
        word, x, y, *v = cmd.split()
        if word == "scroll":
            assert self.open, "scrolled with the list closed"
            self.at = round((1 - float(v[0])) * max(0, len(self.names) - SHOW))
            return "ok"
        assert word == "tap", cmd
        hit = next((e for e in self.elements() if abs(e["x"] - float(x)) < .001 and
                    abs(e["y"] - float(y)) < .001), None)
        if hit and "Item_" in hit["path"]:
            self.picked = int(hit["path"].rsplit("_", 1)[1])
            self.picks.append(self.picked)
            self.open = False
        elif hit and hit["path"].endswith("/Team"):
            self.open = self.opens if not self.open else not self.shuts
        else:
            raise AssertionError(f"pressed {hit['path'] if hit else 'beside everything'}")
        return "ok"


def scanner(game):
    logs = []
    s = team_scan.TeamScan(log=lambda m, tag=None: logs.append((m, tag)))
    s.elements, s.send, s.logs = game.elements, game.send, logs
    s.sleep = lambda t: time.sleep(0.001)
    s.wait_for = lambda fn, timeout=0, every=0: next((v for v in (fn() for _ in range(3)) if v), None)
    return s


NAMES = ["General", "Boss", "VCR"] + [f"Team {i}" for i in range(4, 21)]


def t_all_in_order():
    """All 20 in the game's order, though the picked one is first in the button's text; the list
    is closed again and the team is still the one it was."""
    for picked in (0, 1, 13, 19):
        g = Game(NAMES, picked)
        s = scanner(g)
        assert s.scan() == NAMES
        assert g.picked == picked and not g.open and s.logs == [], (picked, g.picked, s.logs)
        assert g.picks == []   # closed with its button: no team pressed
        g = Game(NAMES, picked, shuts=False)   # the button doesn't: the team it had is pressed
        assert scanner(g).scan() == NAMES and g.picks == [picked] and not g.open


def t_list_open_already():
    g = Game(NAMES, 5)
    g.open = True
    assert scanner(g).scan() == NAMES and g.picked == 5 and not g.open and g.picks == []


def t_same_names():
    """Two teams of one name: the second one stays picked, and it's said."""
    names = ["Farm", "Boss", "Farm"]
    g = Game(names, 2)
    s = scanner(g)
    assert s.scan() == ["Farm", "Boss"]
    assert g.picked == 2 and g.picks == [] and not g.open
    assert len(s.logs) == 1 and "2 teams are called Farm" in s.logs[0][0], s.logs
    g = Game(names, 2, shuts=False)   # its button doesn't close it: say so, press no team
    s = scanner(g)
    s.scan()
    assert any("still open" in m for m, _ in s.logs) and g.picked == 2


def t_odd_names():
    names = ["A | B", "One", "Item_3"]
    assert scanner(Game(names, 0)).scan() == names
    assert scanner(Game(["Only"], 0)).scan() == ["Only"]


def t_rows_not_scrolling():
    """The list can't be scrolled: the button's text fills in the rest."""
    g = Game(NAMES, 0)
    s = scanner(g)
    send = s.send
    s.send = lambda cmd, timeout=8: "notfound" if cmd.startswith("scroll") else send(cmd)
    assert s.scan() == NAMES


def t_cant():
    for g, why in ((Game(NAMES, screen="home"), team_scan.OPEN_ONE),
                   (Game(NAMES, screen="fixed"), team_scan.FIXED),
                   (Game(NAMES, opens=False), team_scan.SHUT)):
        try:
            scanner(g).scan()
            raise AssertionError("scanned: " + why)
        except team_scan.CantScan as e:
            assert str(e) == why
        if g.screen != "team":
            assert g.sent == []   # nothing pressed on another screen


def t_pick_every_team():
    """The picker (party.py) gets every team, wherever it is in the list: the last two used to be
    out of reach, as it never looked again after its scroll to the end."""
    for n in (3, 8, 9, 20, 30):
        names = NAMES[:n] + [f"Team {i}" for i in range(21, n + 1)]
        for want in range(n):
            g = Game(names, 1 if want == 0 else 0)
            s = scanner(g)
            s.parties = list(names)
            try:
                s.set_party(names[want])
            except RuntimeError as e:
                raise AssertionError(f"{n} teams, {names[want]}: {e}") from e
            assert g.picks == [want] and not g.open and s.party_set == names[want], (n, want, g.picks)


def run(a, game):
    """Api.run("team_scan") on this game (None: no game at all) -> its last line."""
    keep = team_scan.TeamScan.elements, team_scan.TeamScan.send

    def none(*_a, **_k):
        raise RuntimeError("TAC Auto Tap mod not reachable - is the game running with the mod?")
    team_scan.TeamScan.elements = lambda self, usable=False: game.elements() if game else none()
    team_scan.TeamScan.send = lambda self, cmd, timeout=8: game.send(cmd) if game else none()
    try:
        assert a.run("team_scan")
        a._runner.worker.join(20)
        assert not a._runner.busy()
    finally:
        team_scan.TeamScan.elements, team_scan.TeamScan.send = keep
    return [e for e in a._runner.events if e["kind"] == "done"][-1]["reason"]


def t_app():
    """The names go to every team menu; a failed scan keeps the old ones; a picked team that's
    gone is named."""
    p = DATA / "ui_settings.json"
    p.unlink(missing_ok=True)
    a = api.Api(web_models.Settings(p))
    assert run(a, Game(NAMES, 3)) == "20 teams read."
    want = ["Keep current"] + NAMES
    assert a.box_view()["parties"] == want and a.daily_view()["parties"] == want
    assert a.settings_view()["parties"] == want
    assert run(a, Game(NAMES, screen="home")) == team_scan.OPEN_ONE
    assert "not reachable" in run(a, None)
    assert a.box_view()["parties"] == want
    assert web_models.Settings(p).get("parties") == NAMES   # saved
    key = a._daily.specs()[0]["key"]
    a.box_party("VCR")
    a.box_genesis_party("VCR")
    a.daily_party(key, "Boss")
    new = ["General", "Boss", "Mementos"]
    assert run(a, Game(new, 0)) == "3 teams read, 1 new."
    said = [e["text"] for e in a._runner.events if e["kind"] == "log" and "any more" in e["text"]]
    assert len(said) == 1 and said[0].startswith("VCR isn't") and "Box events, Genesis Hard" in said[0], said
    assert a.box_view()["party"] == "VCR"   # the pick itself is the player's to change


def main():
    tests = [(n, f) for n, f in globals().items() if n.startswith("t_") and callable(f)]
    bad = 0
    for name, fn in tests:
        try:
            fn()
            print(f"pass  {name}")
        except Exception:
            bad += 1
            print(f"FAIL  {name}")
            traceback.print_exc()
    shutil.rmtree(DATA, ignore_errors=True)
    print(f"\n{len(tests) - bad} of {len(tests)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
