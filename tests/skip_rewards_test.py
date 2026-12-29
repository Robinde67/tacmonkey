"""Tests of the skip's rewards screen (genesis_farm.reward_shards) on a fake drop list that makes
only the rows near its view, as the game's does, and of the runs a skip counts for the stats.

    python tests/skip_rewards_test.py
"""
import os
import pathlib
import sys
import tempfile
import traceback

os.environ.setdefault("TACMONKEY_DATA", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))

import genesis_farm  # noqa: E402

LIST = "CanvasBoundsPanel/window_result/result/itemlist/itemlist_new/viewport/content/"
WINDOW = "RaidResultWindow(Clone)/CanvasBoundsPanel/window_result/result/"
VIEW, SPARE = 7, 3   # rows in view, and made beyond it (read off the game: 7 shown, 10 there)


def loot(n, **shards):
    """n kinds of loot, the shards last (where the farm missed them)."""
    return [(f"Thing {i} Piece", "ItemPiecePiece", 2) for i in range(n - len(shards))] + \
           [(f"{u.replace('_', ' ')} Soul Shard", "UnitPiece", c) for u, c in shards.items()]


class Farm(genesis_farm.GenesisFarm):
    def __init__(self, drops, mode="hard", popup_at=None, dead_after=None, index=True):
        super().__init__(mode=mode, log=lambda m, tag=None: self.logs.append(m))
        self.logs, self.drops, self.at, self.index = [], drops, 0, index
        self.popup_at, self.popup, self.dead_after = popup_at, False, dead_after
        self.scrolls, self.reads = [], 0

    def sleep(self, s):
        pass

    def settled(self, timeout=4.0, hold=0.3):
        return self.elements()

    def elements(self, usable=False):
        el = lambda path, x, y: {"path": path, "text": "", "x": x, "y": y, "w": .08,  # noqa: E731
                                 "h": .1, "top": not self.popup, "on": True}
        first = self.first()
        return [el(f"{LIST}Node_{i}/dropitem", 0.221 + 0.09 * (i - first), 0.723)
                for i in range(first, min(len(self.drops), first + VIEW))] + \
            [el(WINDOW + "btn_ok", 0.5, 0.906)]

    def first(self):
        return round(self.at * max(0, len(self.drops) - VIEW))

    def dismiss_popup(self, els=None):
        was, self.popup = self.popup, False
        return was

    def send(self, cmd, timeout=8.0):
        word, *at = cmd.split()
        if word == "scroll":
            assert abs(float(at[1]) - 0.723) < .001, cmd
            if self.popup:
                return "notfound no list at Popup"
            self.at = float(at[2])
            self.scrolls.append(round(self.at, 2))
            if self.popup_at is not None and len(self.scrolls) == self.popup_at:
                self.popup = True
            return "ok"
        assert word == "items", cmd
        self.reads += 1
        if self.popup or (self.dead_after is not None and self.reads > self.dead_after):
            return "notfound no list at Popup"
        first, out = self.first(), []
        for i in range(max(0, first - 1), min(len(self.drops), first + VIEW + SPARE - 1)):
            name, kind, n = self.drops[i]
            idx = f"m_Index={i}," if i and self.index else ""   # the mod leaves a 0 out
            out.append(f"#{i % 10 + 1} QuestResultNode{{{idx}m_ViewIn=True}} ItemIcon{{mParam=ItemParam"
                       f"<iname=IT_{i},name={name},type={kind}>}} "
                       f"pics=[a, text:*, text:{n}, text:(Owned: {40 + i})]")
        return " ||| ".join([f"ok {LIST} entries={len(out) + 1}", *out])


def total(got):
    out = {}
    for u, n in got:
        out[u] = out.get(u, 0) + n
    return out


def t_a_short_list_is_read_once():
    f = Farm(loot(6, Eins=3))
    assert f.reward_shards(f.elements()) == [("Eins", 3)]
    assert f.scrolls == [] and f.reads == 1, (f.scrolls, f.reads)


def t_shards_at_the_end_are_counted():
    for n in range(7, 27):
        f = Farm(loot(n, Shahel=2, Helene=1))
        assert total(f.reward_shards(f.elements())) == {"Shahel": 2, "Helene": 1}, (n, f.scrolls)
        assert len(f.scrolls) <= 3


def t_shards_anywhere_are_counted_once():
    for n in (9, 12, 15, 20, 26):
        for at in range(n - 1):
            drops = loot(n - 2)
            drops.insert(at, ("Shahel Soul Shard", "UnitPiece", 2))
            drops.append(("Helene Soul Shard", "UnitPiece", 1))
            f = Farm(drops)
            assert total(f.reward_shards(f.elements())) == {"Shahel": 2, "Helene": 1}, (n, at)


def t_two_rows_of_one_unit_are_added():
    """The same unit in two rows with the same count, near each other and far apart."""
    for at in (3, 10):
        drops = loot(12) + [("Eins Soul Shard", "UnitPiece", 3)]
        drops.insert(at, ("Eins Soul Shard", "UnitPiece", 3))
        f = Farm(drops)
        assert total(f.reward_shards(f.elements())) == {"Eins": 6}, at


def t_without_row_numbers_nothing_counts_twice():
    f = Farm(loot(15, Shahel=2, Helene=1)[::-1], index=False)
    assert total(f.reward_shards(f.elements())) == {"Shahel": 2, "Helene": 1}
    f = Farm(loot(9, Shahel=2, Helene=1), index=False)
    assert total(f.reward_shards(f.elements())) == {"Shahel": 2, "Helene": 1}


def t_a_popup_in_between_is_closed():
    f = Farm(loot(15, Shahel=2, Helene=1), popup_at=1)
    assert total(f.reward_shards(f.elements())) == {"Shahel": 2, "Helene": 1}


def t_an_unreadable_end_is_said():
    f = Farm([("Shahel Soul Shard", "UnitPiece", 2), *loot(15, Helene=1)], dead_after=1)
    assert total(f.reward_shards(f.elements())) == {"Shahel": 2}
    assert any("shards may be missing" in m for m in f.logs), f.logs


def t_no_list_yet_and_a_covered_one():
    f = Farm(loot(15, Shahel=2))
    assert f.reward_shards([e for e in f.elements() if "dropitem" not in e["path"]]) is None
    f.popup = True
    assert f.reward_shards(f.elements()) == []   # skip_stage closes the popup and reads again


def t_ex_diagram_pieces_and_elements():
    f = Farm([*loot(12), ("Thunder Soul Shard", "UnitPiece", 4),
              ("Gloves Diagram Piece", "ItemPiecePiece", 1)], mode="extra")
    assert total(f.reward_shards(f.elements())) == {"Thunder Soul Shard": 4, "Gloves Diagram Piece": 1}


# ---------- the runs a skip counts ----------
class Stage(genesis_farm.GenesisFarm):
    """farm_stage up to its skip: the stage popup's attempts, then the skip dialog's count."""

    def __init__(self, mode, attempts, dialog):
        super().__init__(mode=mode, log=lambda m, tag=None: None)
        self.attempts, self.dialog, self.screen, self.stats = attempts, dialog, "team", []
        title = f"Stage {'Hard' if mode == 'hard' else 'Extra'} 1"
        self.open_node = lambda spot, wait=8: title
        self.popup_attempts = lambda: self.attempts
        self.tap = lambda p: "ok"
        self.on_team = lambda: True
        self.slider_value = lambda: self.dialog
        self.set_mode = self.back_to_map = self.gone = self.state_left = lambda *a, **k: True
        self.settled = lambda *a, **k: self.elements()
        self.reward_shards = lambda els: [("Eins", 1)]

    def set_slider(self, n):
        self.dialog = min(n, self.attempts[1] - self.attempts[0]) if self.attempts else self.dialog

    def sleep(self, s):
        pass

    def elements(self, usable=False):
        path = {"team": "PartyEditor2/ticket/btn", "skip": "RaidSettings/bg/ok",
                "result": WINDOW + "btn_ok"}[self.screen]
        return [{"path": path, "text": "", "x": .5, "y": .5, "top": True, "on": True}]

    def press(self, e, what=""):
        self.screen = {"team": "skip", "skip": "result", "result": "team"}[self.screen]

    def stat_stage(self, key, outcome, got=None):
        self.stats.append((outcome, self.skips))


def t_a_skip_counts_its_real_runs():
    st = {"stage": "19-1", "chapter": 19, "hard": 1, "chapter_iname": "G", "chapter_name": "Final"}
    for mode, attempts, dialog, runs in (("hard", (0, 3), 3, 3), ("hard", (1, 3), 1, 2),
                                         ("hard", None, 3, 3), ("extra", (0, 1), 1, 1),
                                         ("extra", None, None, 1), ("extra", (0, 1), None, 1)):
        f = Stage(mode, attempts, dialog)
        f.farm_stage(st)
        assert f.stats == [("done", runs)], (mode, attempts, dialog, f.stats)


def t_the_next_stage_starts_afresh():
    st = {"stage": "19-1", "chapter": 19, "hard": 1, "chapter_iname": "G", "chapter_name": "Final"}
    f = Stage("hard", (2, 3), 1)
    f.farm_stage(st)
    f.attempts, f.dialog, f.screen = (0, 3), 3, "team"
    f.farm_stage(st)
    assert f.stats == [("done", 1), ("done", 3)], f.stats


if __name__ == "__main__":
    bad = 0
    for name, fn in [(k, v) for k, v in list(globals().items()) if k.startswith("t_")]:
        try:
            fn()
            print("ok  ", name[2:].replace("_", " "))
        except Exception:
            bad += 1
            print("FAIL", name)
            traceback.print_exc()
    print(f"\n{'all passed' if not bad else f'{bad} FAILED'}")
    sys.exit(bool(bad))
