"""Retreat farming for user scripts (farm.py): reads a battle's drops through the mod (1.3.6+)
and retreats (Pause -> Retreat -> Confirm) when none of the script's named Item goals is in it,
so the script starts the quest again."""

import collections
import json
import time

import battle

MOST = 30
PAUSE_END = "/top/pause"
MENU = "QuestMenu(Clone)"
RETREAT_END = "/menu/giveup"
MENU_CLOSE_END = "/window/close"
QUESTION = "Win_Btn_DecideCancel"
YES_END, NO_END = "/Btn_Decide", "/Btn_Cancel"
PAUSE_WAIT = 30.0
SETTLE = 0.6


def mod_ready(pong):
    """True when the mod that answered this ping can read a battle's drops."""
    return battle.mod_ready(pong)


def parse_battle_items(reply):
    """(battle id, {item_name: count}) from the mod's 'drops' reply, or None while no battle's
    units are there yet."""
    if not reply or not reply.startswith("ok "):
        return None
    try:
        d = json.loads(reply[3:])
        units, btlid = d.get("units") or [], d.get("btlid")
        if not units or not btlid:
            return None
        out = {}
        for u in units:
            for i in u.get("items") or []:
                name = (i.get("name") or "").strip()
                if name:
                    out[name] = out.get(name, 0) + int(i.get("num") or 1)
        return btlid, out
    except (ValueError, TypeError, AttributeError):
        return None


def tally(seen):
    """Format seen drop combinations as 'Item A x2, Item B'."""
    return ", ".join(f"{u} x{n}" if n > 1 else u for u, n in collections.Counter(seen).most_common())


class FarmRetreat:
    """Checks each new battle's drops against the script's named item goals and leaves the
    battle if none drop."""

    def __init__(self, mod_send, list_fn, say, stop, most_retreats=MOST):
        self._send = mod_send
        self._list_fn = list_fn
        self._say = say
        self._stop = stop
        self.most_retreats = most_retreats
        self.old_battle = None
        self.seen = []
        self.retreats = 0
        self.found = 0
        self.found_items = {}

    def _elements(self, usable=False):
        els = self._list_fn()
        return [e for e in els if e.get("top") and e.get("on")] if usable else els

    def _on_top(self, end, part=""):
        return next((e for e in self._elements(usable=True)
                     if e["path"].endswith(end) and part in e["path"]), None)

    def _press(self, e):
        if e:
            self._send(f"tap {e['x']:.4f} {e['y']:.4f}", timeout=4.0)

    def _sleep(self, secs):
        end = time.time() + secs
        while time.time() < end and not self._stop.is_set():
            time.sleep(min(0.05, end - time.time()))

    def _wait_for(self, cond, timeout):
        end = time.time() + timeout
        while time.time() < end and not self._stop.is_set():
            val = cond()
            if val:
                return val
            time.sleep(0.12)
        return None

    def _gone(self, el, timeout=3.0):
        return bool(self._wait_for(
            lambda: not any(e["path"] == el["path"] and abs(e["x"] - el["x"]) < 0.01
                            and abs(e["y"] - el["y"]) < 0.01 for e in self._elements()), timeout))

    def _close_menu(self):
        btn = self._on_top(MENU_CLOSE_END, MENU)
        if btn:
            self._press(btn)
            self._gone(btn, 3.0)

    def _leave_battle(self):
        """Pause -> Retreat -> Confirm. False if a step isn't found or a gem dialog appears."""
        for _ in range(2):
            btn = self._wait_for(lambda: self._on_top(PAUSE_END) or self._on_top(RETREAT_END, MENU),
                                 PAUSE_WAIT)
            if not btn:
                return False
            if btn["path"].endswith(PAUSE_END):
                self._press(btn)
            out = self._wait_for(lambda: self._on_top(RETREAT_END, MENU), 5.0)
            if out:
                break
        else:
            return False
        self._sleep(SETTLE / 2)
        self._press(out)
        yes = self._wait_for(lambda: self._on_top(YES_END, QUESTION), 5.0)
        if not yes:
            return False
        self._sleep(SETTLE / 2)
        box = next(p for p in yes["path"].split("/") if QUESTION in p)
        asked = (self._send(f"texts {box}") or "").lower()
        if "retreat" not in asked or "gem" in asked:
            self._say(f"Retreat check: unexpected dialog ({asked[:120]}) - Cancel")
            no = self._on_top(NO_END, QUESTION)
            if no:
                self._press(no)
                self._gone(no, 3.0)
            return False
        self._press(yes)
        if not self._gone(yes, 5.0):
            again = self._on_top(YES_END, QUESTION)
            if again:
                self._press(again)
                self._gone(again, 5.0)
        return True

    def check(self, want_names):
        """Check drops once a battle loads; retreat if none of want_names is in it.
        Returns True if it retreated."""
        if not want_names:
            return False
        parsed = parse_battle_items(self._send("drops"))
        if not parsed:
            return False
        btlid, items = parsed
        if btlid == self.old_battle:
            return False
        self.old_battle = btlid
        if not items:
            return False
        n = len(self.seen)
        after = f"on attempt {n + 1}" if n else "on the first attempt"
        want_cf = {w.casefold() for w in want_names}
        hit = [k for k in items if k.casefold() in want_cf]
        if hit:
            got = sum(items[k] for k in hit)
            self.found += got
            for k in hit:
                self.found_items[k] = self.found_items.get(k, 0) + items[k]
            summary = ", ".join(f"{k} x{items[k]}" if items[k] > 1 else k for k in hit)
            self._say(f"Retreat check: {summary} drops {after} - playing it out")
            self.seen.clear()
            return False
        if n >= self.most_retreats:
            self._say(f"Retreat check: no target drop after {n + 1} attempts - limit reached, playing out")
            self.seen.clear()
            return False
        if not self._leave_battle():
            self._close_menu()
            self._say("Retreat check: couldn't leave the battle - playing it out")
            return False
        self.seen.append(1)
        self.retreats += 1
        return True
