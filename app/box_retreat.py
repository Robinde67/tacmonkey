"""3.0: retreat farming for the box events and Genesis (Hard) - "Retreat until a ticked unit drops".

On a stage that also drops units the player hasn't ticked, each battle is started, the mod reads
what it will drop ("drops", mod 1.3.6), and when no ticked unit's Soul Shard is in it the battle is
left at once (Retreat) and started again. The game draws the drops anew each time. A retreat costs
10% of the AP and no attempt; a win gives its shards as always.
"""
import collections
import json
import re

import battle
from genesis_farm import Moved

SHARD_RE = re.compile(r"^(.+?)(?:'s|’s)?\s+Soul Shard$")

MOST = 30       # retreats a run, then the battle is played out (9 units on a stage need 8 on average)
MOST_MAX = 200


def most(value):
    """The "Retreats a run, at most" setting as a number (blank or odd: the default)."""
    try:
        return max(1, min(MOST_MAX, int(value)))
    except (TypeError, ValueError):
        return MOST


def wanted(stage_units, ticked):
    """The ticked units a retreat waits for on a stage, or an empty set when retreating is no use:
    every unit that drops there is ticked, or none is."""
    here = set(stage_units or ())
    mine = here & set(ticked or ())
    return mine if mine and mine != here else set()


# ---------- the farm's side ----------
PAUSE_END = "/top/pause"   # the battle's pause button; it takes presses about 6 s after Go
MENU = "QuestMenu(Clone)"  # what it opens
RETREAT_END = "/menu/giveup"
MENU_CLOSE_END = "/window/close"
QUESTION = "Win_Btn_DecideCancel"       # "Would you really like to retreat?" Cancel / Confirm
YES_END, NO_END = "/Btn_Decide", "/Btn_Cancel"
STAGE_WINDOW, STAGE_OK_END = "QuestConfirm", "/ok"   # the stage's window over the map: it reopens
DROPS_WAIT = 30.0          # s for a battle to load after Go
PAUSE_WAIT = 30.0          # s for its pause button to take presses
SETTLE = 0.6               # s a window needs before its button takes a press


def mod_ready(pong):
    """True when the mod that answered this ping can read a battle's drops."""
    return battle.mod_ready(pong)


def plain(name):
    """An item's name as the event scan and the results screen have it: the game's own can hold a
    tag and non-breaking spaces ("Ais Wallenstein Soul Shard <br>")."""
    return " ".join(re.sub(r"<[^>]*>", " ", str(name or "")).split())


def parse_battle(reply):
    """(battle id, {unit: shards}) from the mod's "drops" reply, or None while no battle's units
    are there yet. Shards of an unreadable reply are {}."""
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
                m = SHARD_RE.match(plain(i.get("name")))
                if m:
                    out[m.group(1)] = out.get(m.group(1), 0) + int(i.get("num") or 1)
        return btlid, out
    except (ValueError, TypeError, AttributeError):
        return None


def tally(seen):
    """"Zain x5, Orion x2, Seida" from the drops of the battles left."""
    return ", ".join(f"{u} x{n}" if n > 1 else u for u, n in collections.Counter(seen).most_common())


class RetreatMixin:
    """For box_play.BoxPlayer: after each Go the battle's drops are read once; a battle without a
    wanted unit is left and the team screen brought back. Nothing is pressed unless the drops were
    read, and Confirm only on a question that says "retreat"."""
    want = frozenset()     # the units this stage is played for; empty: never retreat
    most_retreats = MOST

    def init_retreats(self):
        self.seen = {}       # stage -> what the battles left since its last finished run dropped
        self.stage_retreats = {}   # stage -> retreats this session
        self.retreats = 0
        self.looked, self.old_battle = True, None

    def before_go(self):
        """Right before Go: the battle still loaded (the last one), so it isn't read again."""
        self.looked = not self.want
        if self.want:
            old = parse_battle(self.send("drops"))
            self.old_battle = old and old[0]

    def run_text(self, name, done, runs):
        seen = self.seen.get(name)
        return f"{name}: run {done + 1} of {runs}" + \
            (f" · retreat {len(seen)} ({seen[-1]} dropped)" if seen else "")

    def battle_shards(self):
        """{unit: shards} of the battle that just started, or None if it can't be read."""
        def fresh():
            b = parse_battle(self.send("drops"))
            return b if b and b[0] != self.old_battle else None
        got = self.wait_for(fresh, DROPS_WAIT)
        return got[1] if got else None

    def left_battle(self, name, done, runs):
        """A battle is on. True: it dropped nothing wanted, was left, and the team screen is back.
        False: play it out."""
        if self.looked:
            return False
        self.looked = True
        who = " or ".join(sorted(self.want))
        shards = self.battle_shards()
        if not shards:   # unreadable, or no shard in it at all: never retreat blind
            self.say(f"  {name}: couldn't read which shard this battle drops - playing it out", "bad")
            return False
        seen = self.seen.setdefault(name, [])
        n = len(seen)
        after = f"after {n} retreat{'s' * (n != 1)} ({tally(seen)})" if n else "right away"
        hit = [u for u in shards if u.casefold() in {w.casefold() for w in self.want}]
        if hit:
            self.log(f"  {name}: {' and '.join(hit)} drop{'s' * (len(hit) == 1)} {after} - playing it out")
            return False
        if n >= self.most_retreats:
            self.say(f"  {name}: no {who} {after} - that's the limit, playing this one out "
                     f"({tally(shards)})", "bad")
            return False
        if not self.leave_battle(name):
            self.close_menu()
            self.say(f"  {name}: couldn't leave the battle - playing it out ({tally(shards)})", "bad")
            return False
        seen.append(" + ".join(shards))
        self.retreats += 1
        self.stage_retreats[name] = self.stage_retreats.get(name, 0) + 1
        self.status(self.run_text(name, done, runs))
        self.back_to_team(name)
        return True

    # ---------- the presses ----------
    def on_top(self, end, part=""):
        return next((e for e in self.elements(usable=True)
                     if e["path"].endswith(end) and part in e["path"]), None)

    def leave_battle(self, name):
        """Pause, Retreat, Confirm. False (nothing left) when a step isn't there."""
        for _ in range(2):
            btn = self.wait_for(lambda: self.on_top(PAUSE_END) or self.on_top(RETREAT_END, MENU),
                                PAUSE_WAIT)
            if not btn:
                return False
            if btn["path"].endswith(PAUSE_END):
                self.press(btn, "Pause")
            out = self.wait_for(lambda: self.on_top(RETREAT_END, MENU), 5)
            if out:
                break
        else:
            return False
        self.sleep(SETTLE / 2)
        self.press(out, "Retreat")
        yes = self.wait_for(lambda: self.on_top(YES_END, QUESTION), 5)
        if not yes:
            return False
        self.sleep(SETTLE / 2)
        box = next(p for p in yes["path"].split("/") if QUESTION in p)
        asked = (self.send(f"texts {box}") or "").lower()
        if "retreat" not in asked or "gem" in asked:
            self.say(f"  {name}: another question than expected ({asked[:120]}) - Cancel", "bad")
            no = self.on_top(NO_END, QUESTION)
            if no:
                self.press(no, "Cancel")
                self.gone(no, 3)
            return False
        self.press(yes, "Confirm")
        if not self.gone(yes, 5):      # it didn't take: once more
            again = self.on_top(YES_END, QUESTION)
            if again:
                self.press(again, "Confirm")
                self.gone(again, 5)
        return True

    def close_menu(self):
        """The battle's menu, if it's open: closed, so the battle goes on."""
        btn = self.on_top(MENU_CLOSE_END, MENU)
        if btn:
            self.press(btn, "close the battle's menu")
            self.gone(btn, 3)

    def back_to_team(self, name):
        """After a retreat the map comes back with the stage's window open: its OK, until the team
        screen is up. Anything else: Moved - the farm opens the stage again."""
        for _ in range(int(60 * self.lag)):
            els = self.elements(usable=True)
            if any("PartyEditor2" in e["path"] and e["path"].endswith("/go") for e in els):
                return
            if any("HealAPItemList" in e["path"] for e in els):
                self.refill()
                continue
            ok = next((e for e in els if STAGE_WINDOW in e["path"]
                       and e["path"].endswith(STAGE_OK_END)), None)
            if ok:
                self.sleep(SETTLE)     # pressed at once it doesn't take
                self.press(ok, "the stage's OK")
                self.wait_for(lambda: any("PartyEditor2" in e["path"] and e["path"].endswith("/go") for e in self.elements(usable=True)) or not self.on_top(STAGE_OK_END, STAGE_WINDOW), 4)
            elif not self.dismiss_popup():
                self.sleep(0.5)
        raise Moved(f"{name}: its window didn't come back after the retreat - opening the stage again")
