"""Tests of app/battle.py, app/pictures.py and the pictures of stuck scripts and unknown popups
(3.0). No game, no mod.

    python tests/battle_test.py
"""
import json
import os
import pathlib
import sys
import tempfile
import time
import traceback
import types

APP = pathlib.Path(__file__).resolve().parents[1] / "app"
os.environ.setdefault("TACMONKEY_DATA", tempfile.mkdtemp(prefix="tacmonkey_battle_"))
sys.path.insert(0, str(APP))

import battle  # noqa: E402
import farm  # noqa: E402
import gamewin  # noqa: E402
import genesis_farm  # noqa: E402
import pictures  # noqa: E402
import popup_watch  # noqa: E402
import way_back  # noqa: E402

AUTO = {"path": "BattleUI(Clone)/CanvasBoundsPanel/top/toggle_autobattle", "text": "", "x": 0.9,
        "y": 0.1, "top": True, "on": True}


class Game:
    """A battle whose auto button works after `lag` s."""

    def __init__(self, auto=False, lag=0, works=True, **more):
        self.b = {"btlid": 7, "started": True, "over": False, "auto": auto, "multi": False,
                  "shown": auto, "asked": auto, **more}
        self.lag, self.works, self.presses, self.said, self.now = lag, works, 0, [], 1000.0
        self.due, self.buttons, self.sent = None, [AUTO], []

    def send(self, cmd):
        self.sent.append(cmd)
        if self.due and self.now >= self.due:
            self.b["auto"], self.due = self.b["asked"], None
        return "ok " + json.dumps(self.b)

    def press(self, e):
        assert e is AUTO
        self.presses += 1
        if self.works:
            self.b["asked"] = not self.b["asked"]
            self.due = self.now + self.lag

    def play(self, fight, secs):
        for _ in range(int(secs * 2)):
            self.now += 0.5
            fight.keep_auto()

    def fight(self, pong="pong 1.3.6 64x64"):
        battle.time = types.SimpleNamespace(time=lambda: self.now)
        return battle.Battle(self.send, lambda: self.buttons, self.press, self.said.append, pong)


def _settings(**kw):
    battle.SETTINGS_FILE.write_text(json.dumps(kw), encoding="utf-8")


def t_auto_is_turned_on_once():
    _settings(keep_auto=True)
    for lag in (0, 2, 12):                    # a slow switch isn't pressed a second time
        g = Game(lag=lag)
        f = g.fight()
        g.play(f, 60)
        assert g.presses == 1 and g.b["auto"], (lag, g.presses, g.b)
        assert g.said == ["  Auto was off in this battle - turned it on"], g.said
        g.b["auto"] = g.b["asked"] = False    # by hand: stays off for this battle
        g.play(f, 60)
        assert g.presses == 1
        g.b["btlid"] = 8                      # the next one
        g.play(f, 60)
        assert g.presses == 2 and g.b["auto"]
    g = Game(auto=True)                       # on already, then off by hand: hands off
    f = g.fight()
    g.play(f, 10)
    g.b["auto"] = g.b["asked"] = False
    g.play(f, 60)
    assert g.presses == 0 and not g.said


def t_auto_is_left_alone():
    _settings(keep_auto=True)
    for more in ({"multi": True}, {"started": False}, {"over": True}, {"btlid": 0}):
        g = Game(**more)
        g.play(g.fight(), 60)
        assert g.presses == 0, more
    g = Game()                                # an older mod never gets the command
    g.play(g.fight("pong 1.3.5 64x64"), 60)
    assert not g.sent and not g.presses
    g = Game(works=False)                     # a button that does nothing: three tries, then said
    g.play(g.fight(), 120)
    assert g.presses == battle.TRIES and "Couldn't turn auto on" in g.said[-1], (g.presses, g.said)
    _settings()
    g = Game()
    g.play(g.fight(), 60)
    assert g.presses == 0 and not g.sent      # off by default


def t_a_battle_on_auto_is_not_stuck():
    g = Game(auto=True)
    f = g.fight()
    assert f.on_auto() and not f.too_long()
    began = g.now
    g.now += battle.LONG + 5
    assert not f.on_auto() and f.too_long() == began       # half an hour: something is wrong
    g.b["btlid"] = 8
    g.now += 5
    assert f.on_auto() and not f.too_long()
    g.b["over"] = True
    g.now += 5
    assert not f.on_auto() and not f.too_long()
    g = Game()
    assert not g.fight().on_auto()                         # not on auto: waits for the player


def t_a_farm_keeps_auto_on():
    _settings(keep_auto=True)
    g = Game()
    g.fight()
    f = genesis_farm.GenesisFarm.__new__(genesis_farm.GenesisFarm)
    f.send = lambda c: "pong 1.3.6 64x64" if c == "ping" else g.send(c)
    f.elements, f.log = lambda: g.buttons, g.said.append
    f.tap = lambda p: g.press(AUTO)
    for _ in range(60):
        g.now += 0.5
        f.keep_auto()
    assert g.presses == 1 and g.b["auto"]


def t_the_setting_in_minutes():
    assert [battle.minutes(v) for v in (None, "", "x", 0, 3, "8", 999)] == [5, 5, 5, 1, 3, 8, 120]
    _settings(picture_after=2)
    assert battle.picture_after() == 120
    battle.SETTINGS_FILE.write_text("not json", encoding="utf-8")
    assert battle.picture_after() == 300 and not battle.keep_on()


def _stuck(minutes, after=None, since=0.0):
    """A script that recognises nothing for that long: its pictures' times, in seconds."""
    _settings(**({"picture_after": after} if after else {}))
    clock, said, shots = [1000.0], [], []
    keep = farm.time, gamewin.mod_send, popup_watch.mod_shot, pictures.save
    farm.time = types.SimpleNamespace(time=lambda: clock[0], strftime=time.strftime)
    gamewin.mod_send = lambda c, **k: json.dumps([{"path": "Shop(Clone)/x", "top": True, "on": True}])
    popup_watch.mod_shot = lambda: b"jpg"
    pictures.save = lambda d, n, b: shots.append(clock[0] - 1000 + farm.STALL_WARNING) or d / "x.jpg"
    try:
        s = farm.Stuck(said.append)
        while clock[0] < 1000 + minutes * 60 - farm.STALL_WARNING:
            s.look(since)
            clock[0] += 1
    finally:
        farm.time, gamewin.mod_send, popup_watch.mod_shot, pictures.save = keep
    return shots, said


def t_the_picture_comes_after_the_wait():
    shots, said = _stuck(4.5)
    assert not shots and len(said) == 1           # the log line still comes at once
    shots, said = _stuck(30)
    assert len(shots) == 1 and 300 <= shots[0] <= 390, shots
    shots, _ = _stuck(30, after=1)
    assert len(shots) == 1 and 60 <= shots[0] <= 150, shots
    shots, _ = _stuck(1, since=-900.0)            # a battle on auto for half an hour: at once
    assert len(shots) == 1 and shots[0] <= 60, shots


def t_old_pictures_go():
    d = pathlib.Path(tempfile.mkdtemp(prefix="tacmonkey_pics_"))
    now = time.mktime(time.strptime("20261226-120000", "%Y%m%d-%H%M%S"))

    def put(days, what, *ends):
        t = time.strftime("%Y%m%d-%H%M%S", time.localtime(now - days * 86400))
        for e in ends:
            (d / f"{t}_{what}{e}").write_bytes(b"x")
    put(15, "09_end_quest", ".png")
    put(13, "FriendWindow", ".jpg", ".json")
    put(40, "Old", ".jpg", ".json")
    for f in ("mine.png", "notes.txt", "20261101-120000_mine.txt"):
        (d / f).write_bytes(b"x")
    assert pictures.tidy(d, now) == 3
    left = {f.name for f in d.iterdir()}
    assert {"mine.png", "notes.txt", "20261101-120000_mine.txt"} < left and len(left) == 5, left
    for n in range(25):
        put(n / 24, "p", ".jpg", ".json")
    assert pictures.tidy(d, now) == 12            # 26 popups: the newest 20 stay
    names = sorted(f.stem for f in d.iterdir() if f.suffix == ".jpg")
    assert len(names) == 20 and not any("Friend" in n for n in names)
    assert {f.stem for f in d.iterdir() if f.suffix == ".json"} == set(names)
    assert pictures.tidy(d / "none") == 0


def t_a_popup_is_saved_once():
    for f in popup_watch.POPUP_DIR.glob("*") if popup_watch.POPUP_DIR.exists() else ():
        f.unlink()
    says, logs, tick = [""], [], [0]
    keep = way_back.root_text, popup_watch.time
    way_back.root_text = lambda root, send=None: says[0]

    def stamp(*a):
        tick[0] += 1
        return f"20261226-12{tick[0] // 60:02}{tick[0] % 60:02}"
    popup_watch.time = types.SimpleNamespace(strftime=stamp, time=time.time)

    def meet(root, text, new_session=True):
        if new_session:
            popup_watch.seen.clear()
        els = [{"path": f"UICanvas(Clone)/{root}(Clone)/w/Btn_{k}", "text": t, "x": .5, "y": .5,
                "top": True, "on": True} for k, t in (("Cancel", "Cancel"), ("Go", "Yes"))]
        says[0] = text
        popup_watch.handle(els, lambda e: None, lambda m, tag=None: logs.append(m),
                           shot=lambda: b"jpg", known=set())
        return len(list(popup_watch.POPUP_DIR.glob("*.jpg")))
    try:
        assert meet("FriendWindow", "") == 1
        assert meet("FriendWindow", "other words") == 1 and "its picture is in" in logs[-2], logs
        import send_report
        old = time.time() - 9 * 86400
        for f in popup_watch.POPUP_DIR.iterdir():
            os.utime(f, (old, old))
        recent = lambda: send_report._newest(popup_watch.POPUP_DIR, ["*.jpg"], time.time() - 86400)
        assert not recent()
        assert meet("FriendWindow", "") == 1 and len(recent()) == 1     # in a report about today
        assert meet("Win_Btn_YN_Flx", "Use 3 of 12 tickets?") == 2
        assert meet("Win_Btn_YN_Flx", "Use 1 of 9 tickets?") == 2
        assert meet("Win_Btn_YN_Flx", "Leave the room?", new_session=False) == 3
        assert meet("Win_Btn_YN_Flx", "Leave the room?") == 3
    finally:
        way_back.root_text, popup_watch.time = keep


def main():
    bad = 0
    for name, fn in list(globals().items()):
        if name.startswith("t_") and callable(fn):
            try:
                fn()
                print("ok  ", name[2:])
            except Exception:
                bad += 1
                print("FAIL", name[2:])
                traceback.print_exc()
            finally:
                battle.time = time
    print("all passed" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
