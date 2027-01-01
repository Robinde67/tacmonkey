"""Box event farm: skip-ticket the box event quests that drop the units you pick.

The events and their quests come from the live data (live_data.py: published from the Dev page,
downloaded by every TACMonkey). Needs the TAC Auto Tap mod; everything is pressed and read
through it. For each quest that drops a picked unit, not done yet today:
    Quest > Event list -> the event -> (its tab, e.g. Hard) -> the quest row -> team screen
    -> skip (as many as attempts are left) -> rewards -> back to the event's quest list
The skip, AP refill, popups, grace period and pause work as in the Genesis farm.

Play stages on auto (play=True): instead of the skip, each stage is played on auto from
its team screen, as many times as attempts are left today (box_play.py, the Daily page's loop),
and each results screen's shards are counted like a skip's. A lost battle stops the farm.

Daily counter: quests done today are remembered (box_done.json) until the game's reset at 00:00
GMT, so after a stop the farm goes straight to the ones left. The quest row's own "used / max"
is read before anything is pressed, so quests played by hand count too and nothing is spent twice.
"""
import datetime
import json
import time

import app_config
import box_play
import genesis_farm
import live_data
import map_scan
import stats
import unattended
from event_scan import EventScanner, clean, parse_quest_text, QUEST_LIST, EVENT_SCREEN
import shard_day
from shard_day import game_day

DONE_FILE = app_config.APP_DIR / "box_done.json"
# {event id: its name in the Event Archives}: the scanned list that ships with TACMonkey
# (data/archive_names.json), and names this PC found by id since (an archive event added later)
TABLE_FILES = (app_config.RES_DIR / "archive_names.json",
               app_config.RES_DIR.parent / "data" / "archive_names.json")   # run from source
NAMES_FILE = app_config.APP_DIR / "archive_names_found.json"
SPENT_FILE = app_config.APP_DIR / "archive_spent.json"   # Archive Accesses the farm spent today
SPEND_MAX = 99
OPENS_FILE = app_config.APP_DIR / "archive_opens.json"   # when the farm unlocked what (ArchiveOpens)
FREE_UNLOCKS = 3                # a game day
UNLOCK_SECS = 24 * 3600         # an unlock lasts 24 hours from its own time: it can cover two game days
NO_UNLOCK = "\"Unlock it when it's locked\" is off for it on the Box events page"


def _names(path, key=None):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        d = d.get(key, {}) if key else d
        return {k: v for k, v in d.items() if isinstance(k, str) and isinstance(v, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def archive_names():
    table = next((t for t in (_names(p, "events") for p in TABLE_FILES) if t), {})
    return {**table, **_names(NAMES_FILE)}


def remember_archive_name(event, name):
    try:
        NAMES_FILE.write_text(json.dumps({**_names(NAMES_FILE), event: name}, indent=1,
                                         ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


# ---------- daily counter ----------
def until_reset():
    """Whole seconds until the next 00:00 GMT."""
    return int(unattended.until_reset())


def quest_key(event, q):
    return f"{event}|{q.get('tab') or ''}|{q['title']}"


class DayCounter:
    """{quest key: {"used": n, "max": m}} for today; empty again after the reset."""

    def __init__(self, path=DONE_FILE):
        self.path = path
        self.day, self.done = game_day(), {}
        self.before = {}     # 3.1.3: the same of the day before, for the Shards window
        d = app_config.read_dict(path)
        counts = lambda v: {k: c for k, c in v.items() if isinstance(c, dict)} \
            if isinstance(v, dict) else {}  # noqa: E731
        if d.get("day") == self.day:
            self.done = counts(d.get("done"))
            last = d.get("last")
            if isinstance(last, dict) and last.get("day") == shard_day.day_before(self.day):
                self.before = counts(last.get("done"))
        elif d.get("day") == shard_day.day_before(self.day):
            self.before = counts(d.get("done"))

    @staticmethod
    def today():
        """The game's day, to give to note() when what it counts may end after the reset."""
        return game_day()

    def roll(self):
        now = game_day()
        if now != self.day:
            self.before = self.done if self.day == shard_day.day_before(now) else {}
            self.day, self.done = now, {}

    def save(self):
        try:
            self.path.write_text(json.dumps(
                {"day": self.day, "done": self.done,
                 "last": {"day": shard_day.day_before(self.day), "done": self.before}},
                indent=1, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def note(self, key, used, most, day=None):
        """day: the game day the attempts were used on. One that has ended since doesn't use up
        the new day's (3.1.3: a stage begun before 00:00 GMT and done after it)."""
        self.roll()
        if day in (None, self.day):
            done = self.done
        elif day == shard_day.day_before(self.day):
            done = self.before
        else:
            return
        done[key] = {"used": int(used), "max": int(most)}
        self.save()

    def left(self, key, most):
        """Attempts left today as far as we know (most if never seen today)."""
        self.roll()
        d = self.done.get(key)
        if not d:
            return most
        return max(0, int(d.get("max", most)) - int(d.get("used", 0)))

    def finished(self, key, most):
        return self.left(key, most) <= 0


# ---------- what to farm ----------
def quest_owners(data):
    """{(event id, tab, title): {units whose Soul Shard the quest drops}}."""
    out = {}
    for eid, ev in data.get("events", {}).items():
        for q in ev.get("quests", []):
            out[(eid, q.get("tab"), q["title"])] = set(live_data.quest_units(q))
    return out


def solo_events(data, solo):
    """The events Solo stages only is on for: solo is True (every event), False / None (none)
    or the event ids (it's ticked per event on the Box events tab)."""
    if solo is True:
        return set(data.get("events", {}))
    return set(solo or ())


def main_events(data):
    """{unit: {event ids it's a main unit of}} over the live events."""
    out = {}
    for eid, ev in data.get("events", {}).items():
        for u in live_data.main_units(ev):
            out.setdefault(u, set()).add(eid)
    return out


def off_main(data, eid, unit, mains=None):
    """True when "Main event only" leaves this unit out of event eid: it's a main unit of
    another live event but not of this one."""
    mains = mains if mains is not None else main_events(data)
    home = mains.get(unit)
    return bool(home) and eid not in home


def unit_quests(data, unit, picks=(), solo=False, by_unit=None, owners=None):
    """A unit's quests in order. solo (Solo stages only - True, or the events it's on for, see
    solo_events): in those events leave out quests that drop another unit's shard too, unless
    every unit on it is picked; a unit with only shared quests there keeps them - like Genesis."""
    by_unit = by_unit if by_unit is not None else live_data.units(data)
    qs = by_unit.get(unit, [])
    on = solo_events(data, solo)
    if not on:
        return qs
    owners = owners if owners is not None else quest_owners(data)
    key = lambda q: (q["event"], q.get("tab"), q["title"])
    if all(len(owners.get(key(q), ())) > 1 for q in qs if q["event"] in on):
        return qs   # only shared quests in the solo events: kept
    picked = set(picks) | {unit}
    return [q for q in qs if q["event"] not in on or owners.get(key(q), {unit}) <= picked]


def plan(data, units, counts=None, solo=False, ex=(), own=None):
    """[(event id, quest)] for the picked units, each unit's first counts[unit] quests (all if
    no count), a quest shared by units once, in the live file's order (event by event).
    solo: leave out shared quests - in every event (True) or in the given events (see
    unit_quests). ex: event ids whose EX stages are ticked (all of them, 2.2.1).
    own: {event id: {quest keys}} (2.7): the player picked these stages one by one - exactly
    those are farmed there, whatever the ticked units, the counts or Solo stages only say."""
    own = own or {}
    by_unit = live_data.units(data)
    owners = quest_owners(data) if solo else None
    wanted = set()
    for u in units:
        qs = unit_quests(data, u, units, solo, by_unit, owners)
        n = (counts or {}).get(u)
        if isinstance(n, int) and 0 < n < len(qs):
            qs = qs[:n]
        wanted |= {(q["event"], q.get("tab"), q["title"]) for q in qs}
    for eid in ex or ():
        ev = data.get("events", {}).get(eid)
        if ev:
            wanted |= {(eid, q.get("tab"), q["title"]) for q in live_data.ex_quests(ev)}
    out = []
    for eid, ev in data["events"].items():
        for q in ev["quests"]:
            if (quest_key(eid, q) in own[eid] if eid in own
                    else (eid, q.get("tab"), q["title"]) in wanted):
                out.append((eid, q))
    return out


def solo_left_out(data, units, counts=None, solo=False, ex=(), own=None):
    """The stages Solo stages only leaves out of this run: [(event id, quest)]."""
    if not solo:
        return []
    kept = {quest_key(e, q) for e, q in plan(data, units, counts, solo, ex, own)}
    return [(e, q) for e, q in plan(data, units, counts, False, ex, own)
            if quest_key(e, q) not in kept]


def unlock_reason(ev, units):
    """Why the day's free unlock isn't used on this archive event for these units, or "" (it may
    be): only an event whose main unit is ticked is unlocked, so a ticked unit that also drops in
    other units' events doesn't spend the 3 a day on them (Eins opened Acht's and Zehn's). An
    event already open is still farmed; one with no main units marked unlocks as before."""
    mains = live_data.main_units(ev)
    if not mains or any(u in mains for u in units):
        return ""
    return (f"not using a free unlock: its main unit{'s' if len(mains) > 1 else ''} "
            f"({', '.join(mains)}) {'are' if len(mains) > 1 else 'is'} not ticked")


class ArchiveSpend:
    """The owned Archive Accesses the farm may spend a day (the Dev page's switch), counted in a
    file until 00:00 GMT so a restart doesn't start over. Each is counted before OK is pressed:
    a crash in between can only make the farm spend fewer."""

    def __init__(self, most, path=None):
        self.most, self.path = max(0, min(SPEND_MAX, int(most or 0))), path or SPENT_FILE

    def names(self):
        """The events opened with one today; None if today's file is there but can't be read."""
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return [str(n) for n in d["names"]] if d["day"] == game_day() else []
        except FileNotFoundError:
            return []
        except (OSError, ValueError, KeyError, TypeError):
            try:
                saved = datetime.datetime.fromtimestamp(self.path.stat().st_mtime,
                                                        datetime.timezone.utc)
                return None if game_day(saved) == game_day() else []
            except OSError:
                return None

    def used(self):
        names = self.names()
        return self.most if names is None else len(names)

    def left(self):
        return max(0, self.most - self.used())

    def take(self, name):
        """Count one; False (don't spend it) if none is left or it can't be saved."""
        if self.left() <= 0:
            return False
        try:
            self.path.write_text(json.dumps({"day": game_day(), "names": self.names() + [name]},
                                            ensure_ascii=False), encoding="utf-8")
            return True
        except OSError:
            return False


def archive_access(settings):
    """"Archive Access to spend a day" (Options on Box events), 0 = never. Until it's set: what the
    Dev page's switch of 3.0 allowed on the PC that had it, else 0."""
    v = settings.get("archive_access")
    if v is None:
        if not (settings.flag("archive_spend") and live_data.DEV_FILE.exists()):
            return 0
        v = settings.get("archive_spend_max", 1)
    try:
        return max(0, min(SPEND_MAX, int(v)))
    except (TypeError, ValueError):
        return 0


class ArchiveOpens:
    """Which Event Archives events are open and until when, how many free unlocks the farm used
    today, and why an event couldn't be opened. Kept in a file, shown on the Box events page.

    "open": {event id: {"until": time, or None when someone else unlocked it, "seen": time}}
    "closed": {event id: {"why": "used" / "locked" / "gone", "day": game day}}
    "free": {"day": game day, "n": used}"""
    TEXTS = {"used": "no unlock left today", "locked": "locked in the archive",
             "gone": "couldn't be opened"}

    def __init__(self, path=None, now=time.time):
        self.path, self.now = path or OPENS_FILE, now
        d = app_config.read_dict(self.path)
        part = lambda k: {e: v for e, v in d[k].items() if isinstance(v, dict)} \
            if isinstance(d.get(k), dict) else {}   # noqa: E731
        num = lambda v: type(v) in (int, float)   # noqa: E731
        self.open = {e: v for e, v in part("open").items()
                     if num(v.get("seen")) and (v.get("until") is None or num(v["until"]))}
        self.closed = {e: v for e, v in part("closed").items() if v.get("why") in self.TEXTS}
        free = d.get("free")
        self.free = free if isinstance(free, dict) and type(free.get("n")) is int else {}

    def save(self):
        for e in [e for e in self.open if self.ends(e) + UNLOCK_SECS < self.now()]:
            del self.open[e]
        try:
            self.path.write_text(json.dumps({"open": self.open, "closed": self.closed,
                                             "free": self.free}, indent=1), encoding="utf-8")
        except OSError:
            pass

    def ends(self, eid):
        """When it closes at the latest (one unlocked by hand: 24 hours after it was seen open)."""
        v = self.open.get(eid)
        return 0 if not v else v["seen"] + UNLOCK_SECS if v["until"] is None else v["until"]

    def is_open(self, eid):
        return self.ends(eid) > self.now()

    def ran_out(self, eid):
        """It was open, and its 24 hours are over."""
        return eid in self.open and not self.is_open(eid)

    # ---------- what the farm tells ----------
    def unlocked(self, eid, paid):
        self.open[eid] = {"until": self.now() + UNLOCK_SECS, "seen": self.now()}
        self.closed.pop(eid, None)
        if not paid:
            self.free = {"day": game_day(), "n": min(FREE_UNLOCKS, self.free_used() + 1)}
        self.save()

    def no_free(self):
        """The game asks for an Archive Access: the day's free ones are used, by whomever."""
        self.free = {"day": game_day(), "n": FREE_UNLOCKS}
        self.save()

    def entered(self, eid, archive):
        """Its page opened."""
        self.closed.pop(eid, None)
        if archive:
            self.seen(eid, True)
        self.save()

    def seen(self, eid, is_open):
        """How the archive's list showed it."""
        if not is_open:
            self.open.pop(eid, None)
        elif not self.is_open(eid):
            self.open[eid] = {"until": None, "seen": self.now()}

    def shut(self, eid, why):
        self.closed[eid] = {"why": why, "day": game_day()}
        if why != "gone":
            self.open.pop(eid, None)
        self.save()

    # ---------- what's shown and planned ----------
    def free_used(self):
        return max(0, min(FREE_UNLOCKS, self.free["n"])) if self.free.get("day") == game_day() else 0

    def text(self, eid):
        """"open until 20:05" (this PC's time), "open", why it couldn't be opened, or ""."""
        if self.is_open(eid):
            until = self.open[eid]["until"]
            return "open" if until is None else time.strftime("open until %H:%M", time.localtime(until))
        c = self.closed.get(eid)
        # "gone" stays until a run gets in; the others are about today
        return self.TEXTS[c["why"]] if c and (c["why"] == "gone" or c.get("day") == game_day()) else ""

    def first(self, eids):
        """The still open ones first, the soonest to close on top (one unlocked by hand can close any
        time: before those); the rest stay in their order."""
        rank = lambda e: (2, 0) if not self.is_open(e) else \
            (0, 0) if self.open[e]["until"] is None else (1, self.open[e]["until"])   # noqa: E731
        return sorted(eids, key=rank)


def archive_states(data, entries):
    """{event id: open?} from the archive list's [(name, locked)], for the events found in it."""
    out, known = {}, archive_names()
    for eid, ev in data["events"].items():
        if live_data.event_kind(ev) != "archive":
            continue
        names = {map_scan.norm_name(n) for n in map_scan.event_names(ev.get("name"), ev.get("quests", ()))
                 + [ev.get("archive_name"), known.get(ev.get("chapter") or eid)] if n}
        rows = [(map_scan.norm_name(n), locked) for n, locked in entries]
        hit = [locked for n, locked in rows if n in names] or \
            [locked for n, locked in rows if map_scan.longer_name(n, names)]
        if hit:
            out[eid] = not hit[0]
    return out


class BoxFarm(genesis_farm.GenesisFarm):
    def __init__(self, data=None, counter=None, play=False, opens=None, **kw):
        super().__init__(mode="hard", play=play, record=kw.pop("record", True), **kw)
        self.label = "Box"
        self.data = data or live_data.load()
        self.counter = counter or DayCounter()
        self.nav = EventScanner(log=self.log, stop=self.stop)
        self.mapper = map_scan.MapScanner(self, log=self.log)   # Genesis-style event maps
        self.opens = opens or ArchiveOpens()
        self.mapper.on_free_out = self.opens.no_free
        self.here = None   # (event id, tab) whose quest list / map is open
        self.spots = {}    # quest id -> node spot on the open map

    def read_archive(self):
        """The Event Archives' Boss Battle Quest list, read once at the start of a run: which of
        these events are open, and their daily attempt counts. Nothing is pressed in it."""
        self.log("Reading the Event Archives: which events are still open")
        self.navigator.go("archive")   # ends on its Boss Battle Quest tab
        self.wait_for(lambda: any(e["top"] and "/viewport/list/" in e["path"] for e in self.elements()), 8)
        chs = self.chapters()
        if chs:
            entries = [(ch["name"], not ch.get("open", True)) for ch in chs if ch.get("name")]
            for eid, ev in self.data.get("events", {}).items():
                if live_data.event_kind(ev) == "archive":
                    self.sync_box_chapters(eid, chs)
        else:
            entries = self.mapper.archive_entries()
        states = archive_states(self.data, entries)
        for eid, is_open in states.items():
            self.opens.seen(eid, is_open)
        self.opens.save()
        names = [self.data["events"][e].get("name") or e for e, is_open in states.items() if is_open]
        self.log(f"  open now: {', '.join(names) or 'none'}")

    # ---------- finding the quest ----------
    def sync_box_chapters(self, eid, chs=None):
        """Sync daily used/limit from 'chapters' into self.counter for event eid."""
        ev = self.data.get("events", {}).get(eid)
        if not ev:
            return
        chs = chs if chs is not None else self.chapters()
        if not chs:
            return
        by_qid = {q.get("id"): q for ch in chs for q in (ch.get("quests") or ()) if q.get("id")}
        by_title = {(ch.get("row") or ch.get("id"), q.get("title")): q
                    for ch in chs for q in (ch.get("quests") or ()) if q.get("title")}
        for q in ev.get("quests", []):
            hit = (q.get("iname") and by_qid.get(q["iname"])) or by_title.get((eid, q["title"]))
            if hit and (hit.get("limit") or 0) > 0:
                self.counter.note(quest_key(eid, q), hit.get("used") or 0, hit["limit"])

    def open_quest_list(self, eid, tab):
        if self.here == (eid, tab) and self.nav.on_quest_list():
            return
        self.here = None
        self.go_event_list()
        self.sync_box_chapters(eid)
        self.nav.open_event(eid)
        if tab:
            self.switch_tab(tab)
        self.here = (eid, tab)

    def go_event_list(self):
        """To Quest > Event from any screen the menu map knows (navigator.py); if that fails,
        the old way (team screen, a popup, the quest list or home)."""
        if self.nav.on_event_list():
            return
        try:
            self.navigator.go("event list")
            if self.wait_for(self.nav.on_event_list, 6):
                return
        except RuntimeError as e:
            self.log(f"  (menu map: {e} - trying the usual way)")
        for _ in range(10):
            if self.nav.on_event_list():
                return
            if self.on_team():
                self.tap(genesis_farm.TEAM_BACK)
            elif self.nav.on_quest_list() or self.nav.detail_open():
                self.nav.back_to_event_list()
                continue
            elif "quest/event" in self.probe(genesis_farm.HOME_QUEST):
                self.tap(genesis_farm.HOME_QUEST)
                self.sleep(4)
                ev = self.find(path_end="OtherQuest/EventQuest")
                if ev:
                    self.press(ev)
            else:
                self.close_popups()
                ev = self.find(path_end="OtherQuest/EventQuest")
                if ev:
                    self.press(ev)
            self.sleep(2.5)
        raise RuntimeError("couldn't reach the Event quest list - start from the home screen "
                           "or Quest > Event")

    def switch_tab(self, tab):
        """Press the event screen's button labelled like the tab (e.g. "Hard")."""
        for _ in range(3):
            btn = next((e for e in self.elements() if e["top"] and e["on"]
                        and EVENT_SCREEN in e["path"] and QUEST_LIST + "/contents" not in e["path"]
                        and clean(e["text"]).lower() == tab.lower()), None)
            if not btn:
                return   # no such button: the list is probably already the right one
            self.press(btn, f"the {tab} tab")
            self.sleep(1.5)
            return

    def find_row(self, title):
        """(row element, parsed text) of the quest row with that title, scrolled into view."""
        for step in range(21):
            self.nav.scroll_list(QUEST_LIST, 1 - step / 20)
            for r, _ in self.nav.visible_quests():
                info = parse_quest_text(r["text"])
                if info.get("title") == title and 0.2 < r["y"] < 0.88:
                    return r, info
        return None, None

    # ---------- one quest ----------
    def farm_quest(self, eid, q):
        if q.get("kind") == "map":
            return self.farm_map_quest(eid, q)
        key = quest_key(eid, q)
        name = q["title"] + (f" ({q['tab']})" if q.get("tab") else "")
        self.open_quest_list(eid, q.get("tab"))
        if self.counter.finished(key, q.get("max") or 1):
            self.log(f"  {name}: already done today - skipped")
            return
        row, info = self.find_row(q["title"])
        if not row:
            raise RuntimeError(f"{name}: not in the event's quest list")
        most = info.get("max") or q.get("max") or 1
        used = info.get("used", 0)
        if used >= most:
            self.counter.note(key, used, most)
            self.log(f"  {name}: {used}/{most} done today - skipped")
            return
        self.skips, day = most - used, self.counter.today()
        self.press(row, name)
        # the team screen, maybe after a confirm popup with OK
        for _ in range(int(12 * self.lag)):
            self.sleep(1.0)
            if self.on_team():
                break
            ok = self.find_ok()
            if ok:
                self.press(ok)
                continue
            self.dismiss_popup()
        else:
            raise RuntimeError(f"{name}: team screen didn't open")
        self.sleep(1.0)
        want = self.wants(live_data.quest_units(q), live_data.is_ex(q))
        if (self.autoplay or want) and not live_data.is_ex(q):   # EX stages: skip tickets only
            self.play_stage(key, name, most, self.nav.on_quest_list, want=want)
            return
        got, skipped = self.skip_stage(name)
        self.note_skipped(key, used, most, skipped, day)
        self.done_quest(name, got, skipped)
        self.tap(genesis_farm.TEAM_BACK)
        if not self.wait_for(lambda: self.nav.on_quest_list() or self.on_team(), 15):
            self.close_popups()
        if self.on_team():
            self.tap(genesis_farm.TEAM_BACK)
            self.wait_for(self.nav.on_quest_list, 10)

    def farm_map_quest(self, eid, q):
        """A stage of a Genesis-style event: its map (opened through the list it was scanned
        in), its node, the popup's attempts, OK, skip, back to the map."""
        ev = self.data["events"][eid]
        key, name, ms = quest_key(eid, q), q["title"], self.mapper
        if self.here != (eid, q.get("tab")) or not ms.on_map():
            self.here = None
            chapter = ev.get("chapter") or eid
            # what the Event Archives call it, when that's another name: published, or found
            # by its id on an earlier run
            names = map_scan.event_names(ev.get("name"), ev["quests"]) + \
                [n for n in (ev.get("archive_name"), archive_names().get(chapter)) if n]
            ms.on_unlock = lambda paid: self.opens.unlocked(eid, paid)
            ms.open_event(chapter, ev.get("list") or "event list", self.navigator, names)
            self.sync_box_chapters(eid)
            self.opens.entered(eid, bool(ms.found_name))
            if self.counter.finished(key, q.get("max") or 1):
                self.log(f"  {name}: already done today - skipped")
                return
            if ms.found_name and map_scan.norm_name(ms.found_name) not in \
                    {map_scan.norm_name(n) for n in names}:
                remember_archive_name(chapter, ms.found_name)
                self.log(f"  (the Event Archives call it {ms.found_name} - remembered)")
            ms.close_popups()   # a stage popup left open over the map hides its Hard switch
            if q.get("tab") and not ms.set_tab(q["tab"]):
                raise RuntimeError(f"{name}: couldn't switch the map to {q['tab']}")
            self.spots = {}   # looked for only if a node isn't where the scan saw it
            self.here = (eid, q.get("tab"))
        node = {"iname": q.get("iname", ""), "title": q["title"], "name": q.get("name", "")}
        # the node where it was last seen (this run, else the scan's spot): the popup names the
        # stage, so a wrong spot is noticed; then the map is searched (it may have moved)
        spot = self.spots.get(node["iname"]) or (tuple(q["spot"]) if q.get("spot") else None)
        if not spot or not ms.open_stage(node, spot, wait=0.5):
            ms.close_popups()
            self.spots = ms.node_spots(step=0.045)
            spot = self.spots.get(node["iname"])
            if not spot or not ms.open_stage(node, spot):
                ms.close_popups()
                raise RuntimeError(f"{name}: stage popup didn't open")
        att = ms.popup_attempts()
        most = (att[1] if att else q.get("max")) or 1
        if att and att[0] >= att[1]:
            self.counter.note(key, att[0], att[1])
            self.log(f"  {name}: {att[0]}/{att[1]} done today - skipped")
            ms.close_popups()
            return
        used, day = att[0] if att else 0, self.counter.today()
        self.skips = most - used
        self.tap(map_scan.POPUP_OK)
        if not self.wait_for(self.on_team, 12):
            ms.close_popups()
            raise RuntimeError(f"{name}: team screen didn't open")
        self.sleep(genesis_farm.SETTLE)
        want = self.wants(live_data.quest_units(q), live_data.is_ex(q))
        if (self.autoplay or want) and not live_data.is_ex(q):   # EX stages: skip tickets only
            # End Quest comes back to the map with the stage's popup still open over it (seen
            # 2026-12-12): back only once that's closed too
            self.play_stage(key, name, most, lambda: ms.on_map() and not ms.popup_up(),
                            ms.close_popups, want=want)
            return
        got, skipped = self.skip_stage(name)
        self.note_skipped(key, used, most, skipped, day)
        self.done_quest(name, got, skipped)
        self.back_to_map(name, ms.on_map, ms.close_popups)

    def done_quest(self, name, got, skipped):
        if skipped:
            self.got_shards(name, got)
        else:
            self.miss(name, "couldn't skip",
                      f"  {name}: can't skip - no attempt left, or not cleared by hand yet")

    # ---------- run ----------
    def run(self, units, counts=None, solo=False, ex=(), own=None):
        """units: the ticked units; ex: the event ids whose EX stages are ticked (skip-ticketed
        even when playing on auto); own: {event id: {quest keys}}, stages picked one by one."""
        ex, own = set(ex or ()), own or {}
        order = plan(self.data, units, counts, solo, ex, own)
        todo = [(e, q) for e, q in order
                if not self.counter.finished(quest_key(e, q), q.get("max") or 1)]
        names = lambda lst: ", ".join(q["title"] for _, q in lst)
        unlock_on = self.mapper.free_unlock   # the event's "Unlock it when it's locked" switch
        who = list(units) + (["EX stages"] if ex else []) or ["your own stages"]
        self.log(f"Box farm{' (playing on auto)' if self.autoplay else ''}: {', '.join(who)} -> "
                 f"{len(order)} quest{'s' if len(order) != 1 else ''}"
                 + (f", {len(order) - len(todo)} already done today" if len(todo) < len(order) else "")
                 + (f": {names(todo)}" if todo else ""))
        out = solo_left_out(self.data, units, counts, solo, ex, own)
        if out:   # 2.7: a friend saw "every stage skipped" with it on - say what it left out
            self.log(f"  Solo stages only leaves out {len(out)} stage{'s' * (len(out) != 1)} that "
                     f"also drop{'s' * (len(out) == 1)} units you haven't ticked: {names(out)}")
        self.check_retreat()
        off = {}   # events that can't be opened this run (ended / locked): their quests skipped
        skipped_events = []
        for eid in dict.fromkeys(e for e, _ in todo):
            ev = self.data.get("events", {}).get(eid, {})
            why = "" if eid in ex or eid in own else unlock_reason(ev, units)
            if live_data.event_kind(ev) == "archive" and not self.opens.is_open(eid) and (not unlock_on or why):
                off[eid] = NO_UNLOCK if not unlock_on else why
                skipped_events.append((ev.get("name") or eid, "locked"))
        if skipped_events:
            self.log("Skipped:\n" + "\n".join(f"  {label} - {reason}" for label, reason in skipped_events))

        def farm():
            for eid, q in todo:
                if eid in off:
                    continue
                if self.wait_if_paused():
                    self.here = None
                st = {"stage": q["title"]}
                self.source = self.data["events"].get(eid, {}).get("name") or eid
                # own: the page decided about the unlock; else as before, only for a main unit
                why = "" if eid in ex or eid in own else unlock_reason(self.data["events"].get(eid, {}), units)
                self.mapper.free_unlock = unlock_on and not why
                self.mapper.no_unlock_note = why or ("" if unlock_on else NO_UNLOCK)
                while True:
                    try:
                        self.stage_from, self.playing = time.time(), False
                        if self.mind_reset():
                            self.here = None
                        if self.opens.ran_out(eid):   # its 24 hours ended: in through the list again
                            self.here, self.mapper.anew = None, True
                        self.farm_quest(eid, q)
                        break
                    except box_play.Moved as e:   # moved by hand while paused: from the top
                        self.say(f"  {e}", "muted")
                        self.here = None
                        continue
                    except map_scan.Unavailable as e:   # waiting won't open it
                        self.here = None
                        off[eid] = str(e)
                        self.opens.shut(eid, e.why)
                        stats.event("event_closed", source=self.source)
                        left = [q2["title"] for e2, q2 in todo if e2 == eid]
                        self.say(f"  {e} - skipping its {len(left)} "
                                 f"quest{'s' if len(left) != 1 else ''} this run", "bad")
                        self.misses += [(t, "event couldn't be opened") for t in left]
                        break
                    except RuntimeError as e:
                        self.here = None
                        if not self.grace(st, e):
                            raise
        return self.run_to_end("Box farm", farm)
