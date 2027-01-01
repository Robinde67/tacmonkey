"""The Box events page's state: every box event and Genesis chapter set up on its own (3.1).

For each: the units wanted from it, what to do with stages that also drop other units (farm them,
leave them out, or retreat until a wanted unit drops), its EX stages, single stages ticked or
unticked by hand, and whether it may be unlocked when it's locked in the Event Archives. The list's
order is the order they're farmed in: favourites first, hidden events not at all.

Genesis Hard is one entry of the list ("genesis") holding a "place" per chapter part ("gen1" to
"gen19"), each set up like an event; they're farmed together, in story order. An event is a place too.

Kept in ui_settings.json: "box_events" {place: setup}, "box_genesis" (Genesis Hard's own tick),
"box_look" {event id: own name, favourite, hidden}, "box_sort" / "box_mine" (the order), "box_teams"
{"genesis": party}. A place without a setup is new: it isn't farmed until the player sets it up. An
event that isn't published any more loses its setup: published again, it's new.
"""
import functools
import json
import re
import threading

import app_config
import box_farm
import box_retreat
import genesis_farm
import live_data
import shard_day
from party import KEEP

KIND_NAMES = {"event": "Events", "archive": "Archive", "genesis": "Genesis"}
GENESIS = "genesis"
WAYS = ("farm", "leave", "retreat")
SORTS = (("dev", "Developer's order"), ("left", "Most left today"), ("name", "Name"),
         ("mine", "My own order"))


def fmt_wait(secs):
    h, m = secs // 3600, secs // 60 % 60
    return f"{h} h {m:02d} m" if h else f"{m} min"


def chapter_title(name):
    """'Chapter 8, Part 2: Pride Illuminates the World' from the game's chapter name (as the 1.9
    window's Ex list)."""
    head = re.match(r"\s*(Final Chapter|Chapter\s*\d+)", name)
    title = re.search(r'"([^"]+)"', name)
    part = re.search(r"\((?:Part\s*)?(One|Two|Three|\d)\)", name)
    num = {"One": "1", "Two": "2", "Three": "3"}.get(part.group(1), part.group(1)) if part else None
    h = head.group(1) if head else ""
    t = title.group(1) if title else re.sub(r"\(.*?\)", "", name[len(h):]).strip(' :"')
    return (f"{h}, Part {num}: {t}" if num else f"{h}: {t}") if h else name


def short_title(title, name):
    """"A Roar and a Thunderclap - Hard (Hard Stage 1)" -> "Hard Stage 1": the event's name is
    above the list already."""
    if not title.startswith(name):
        return title
    m = re.search(r"\(([^()]+)\)\s*$", title)
    return m.group(1) if m else re.sub(r"^[\s:~\-–]+", "", title[len(name):]) or title


def _dict(v):
    return v if isinstance(v, dict) else {}


def _names(v):
    return [x for x in v if isinstance(x, str)] if isinstance(v, (list, tuple)) else []


def _one_at_a_time(cls):
    """Every public method holds the object's lock: a check for new events swaps the event list in
    another thread than the page reads it from (3.1.3: the page met a half-swapped list)."""
    def held(fn):
        @functools.wraps(fn)
        def call(self, *args, **kw):
            with self.lock:
                return fn(self, *args, **kw)
        return call
    for name, fn in list(vars(cls).items()):
        if callable(fn) and not name.startswith("_"):
            setattr(cls, name, held(fn))
    return cls


@_one_at_a_time
class Box:
    """The live box events and Genesis Hard, with the player's setup from the settings."""

    def __init__(self, settings, live=None):
        self.lock = threading.RLock()   # reload() comes from another thread than the page's calls
        self.s = settings
        self.reload(live)

    def reload(self, live=None, fetched=False):
        """fetched: these are the events published right now, not a file on this PC."""
        self.live = live if live is not None else live_data.load()
        fetched = fetched and not self.live.get("kept")   # nothing is forgotten over an old copy
        self.pics = live_data.portraits(self.live)
        try:
            self.gdata = genesis_farm.load_data("hard")      # {unit: {"stages": [...]}}
        except (OSError, ValueError):
            self.gdata = {}
        codes = live_data.portrait_codes()   # Genesis units: the portrait from the shard's id
        self.gpics = {u: live_data.guess_portrait(d.get("item", ""), codes)
                      for u, d in self.gdata.items()}
        try:
            ex = json.loads(app_config.RES_DIR.joinpath("genesis_extra.json")
                            .read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ex = {}
        self.exdata = dict(sorted(((k, v) for k, v in ex.items() if k.startswith("ch")),
                                  key=lambda kv: -int(kv[0][2:])))   # newest chapter first
        self._stages = {eid: self._event_stages(eid, ev)
                        for eid, ev in self.live.get("events", {}).items()}
        self.chapters = {}   # {"gen16": its name}, newest chapter first
        found = {}
        for st in genesis_farm.plan(self.gdata, list(self.gdata)):
            found.setdefault((st["chapter"], st["chapter_name"]), []).append(st)
        for (n, name), stages in sorted(found.items(), key=lambda kv: -kv[0][0]):
            self.chapters[f"gen{n}"] = chapter_title(name)
            self._stages[f"gen{n}"] = self._chapter_stages(stages)
        self.in_events = {}   # {unit: the events it drops in}
        for eid, stages in self._stages.items():
            for u in {u for st in stages for u in st["units"]}:
                self.in_events.setdefault(u, []).append(eid)
        self._carry_over(fetched)

    @staticmethod
    def _event_stages(eid, ev):
        out = []
        for q in ev.get("quests", []):
            ex = live_data.is_ex(q)
            out.append({"key": box_farm.quest_key(eid, q), "title": q["title"], "tab": q.get("tab") or "",
                        "short": short_title(q["title"], ev.get("name") or eid), "ap": q.get("ap"),
                        "max": q.get("max") or 1, "ex": ex,
                        "units": [] if ex else list(dict.fromkeys(live_data.quest_units(q)))})
        names = [s["short"] + "|" + s["tab"] for s in out]
        if len(set(names)) < len(names):
            for s in out:
                s["short"] = s["title"]
        return out

    def _chapter_stages(self, stages):
        owners = genesis_farm.shared_owners(self.gdata)
        order = {u: k for k, u in enumerate(self.gdata)}
        return [{"key": f"genesis|{st['stage']}", "title": f"{st['stage']} · {chapter_title(st['chapter_name'])}",
                 "short": st["stage"], "tab": "Hard", "ap": None, "max": genesis_farm.SKIPS, "ex": False,
                 "units": sorted(owners[st["stage"]], key=order.get)}
                for st in stages]

    # ---------- the setup of one place ----------
    def events(self):
        """Every entry of the list: the events in the live file's order, and "genesis"."""
        return [e for e in self._stages if e not in self.chapters] + [GENESIS] * bool(self.chapters)

    def places(self, eid):
        """What an entry of the list is set up as: itself, or Genesis Hard's chapters."""
        return list(self.chapters) if eid == GENESIS else [eid]

    def units_of(self, eid):
        """The event's units: its main units first, then as its stages drop them."""
        seen = list(dict.fromkeys(u for st in self._stages.get(eid, ()) for u in st["units"]))
        mains = self.mains(eid)
        return sorted(seen, key=lambda u: u not in mains)

    def mains(self, eid):
        return set() if self.kind(eid) == GENESIS else set(live_data.main_units(self.live["events"][eid]))

    def is_new(self, eid):
        return eid not in _dict(self.s.get("box_events"))

    def setup(self, eid):
        """{"on", "want": [units], "ex", "way", "unlock", "pick": {stage key: bool}} of an event,
        whatever the settings file holds."""
        d = _dict(_dict(self.s.get("box_events")).get(eid))
        units, keys = set(self.units_of(eid)), {st["key"] for st in self._stages.get(eid, ())}
        way = d.get("way")
        unlock = d.get("unlock")
        return {"on": bool(d.get("on")), "ex": bool(d.get("ex")),
                "want": [u for u in dict.fromkeys(_names(d.get("want"))) if u in units],
                "way": way if way in WAYS else "retreat" if self.s.flag("box_retreat") else "farm",
                "unlock": unlock if isinstance(unlock, bool) else None,   # None: never chosen
                "pick": {k: bool(v) for k, v in _dict(d.get("pick")).items() if k in keys}}

    def _put(self, eid, d, save=True):
        cur = dict(_dict(self.s.get("box_events")))
        d = dict(d)
        if d.get("unlock") is None:
            d.pop("unlock", None)
        cur[eid] = d
        self.s["box_events"] = cur
        if save:
            self.s.save()

    def _ch_active(self, ch, d=None):
        """A Genesis chapter runs when its chapter checkbox is ticked, or (for multi-unit chapters)
        when it has wanted units ticked."""
        d = d or self.setup(ch)
        if len(self.units_of(ch)) <= 1:
            return d["on"]
        return d["on"] or bool(d["want"])

    def plan(self, eid, d=None):
        """What a run does with each stage: the stage, "want" (the wanted units it drops), "others"
        (how many it also drops), "auto" (whether the stage is included by default) and "on"
        (that, or the player's own tick)."""
        d = d or self.setup(eid)
        solo_ch = eid in self.chapters and len(self.units_of(eid)) <= 1
        want = set() if solo_ch else set(d["want"])
        out = []
        ch_all = eid in self.chapters and d["on"]
        for st in self._stages.get(eid, ()):
            mine = [u for u in d["want"] if u in st["units"]] if not solo_ch else []
            others = len(set(st["units"]) - want)
            if ch_all:
                auto = not (mine and others and d["way"] == "leave")
            else:
                auto = d["ex"] if st["ex"] else bool(mine) and not (others and d["way"] == "leave")
            out.append({**st, "want": mine, "others": others, "auto": auto,
                        "on": d["pick"].get(st["key"], auto)})
        return out

    def keys(self, eid):
        """The stage keys a run farms in this event (or chapter; "genesis": its active chapters)."""
        if eid == GENESIS:
            return {k for ch in self.chapters if self._ch_active(ch) for k in self.keys(ch)}
        return {st["key"] for st in self.plan(eid) if st["on"]}

    def genesis_stages(self):
        """The Genesis stages a run farms ("16-1"), in story order."""
        return [st["short"] for ch in self.chapters if self._ch_active(ch)
                for st in self.plan(ch) if st["on"]]

    def retreat_in(self, eid):
        """The units a retreat waits for in this event, or None: it doesn't retreat there.
        For "genesis": {stage: its chapter's units}, as each chapter has its own setup."""
        if eid == GENESIS:
            return {st["short"]: back for ch in self.chapters if self._ch_active(ch)
                    for back in [self.retreat_in(ch)] if back
                    for st in self._stages[ch]} or None
        d = self.setup(eid)
        if d["way"] != "retreat" or not any(
                st["on"] and box_retreat.wanted(st["units"], d["want"]) for st in self.plan(eid, d)):
            return None
        return set(d["want"])

    def unlocks(self, eid):
        """Whether the event may be unlocked when it's locked in the archive. Never chosen (it
        was set up before it moved there): if a main unit of it is wanted."""
        if self.kind(eid) != "archive":
            return False
        d = self.setup(eid)
        if d["unlock"] is None:
            return self.s.flag("archive_unlock", True) and bool(self.mains(eid) & set(d["want"]))
        return d["unlock"]

    # ---------- changing it ----------
    def want(self, eid, unit, on, here=True):
        """Tick a unit in one place. here: ticked on the event's own page, which also lets it
        be unlocked unless the player chose; ticked for every event at once, only an event whose
        main unit it is does (so Eins doesn't spend the day's unlocks on Acht's and Zehn's)."""
        if unit not in self.units_of(eid):
            return
        d = self.setup(eid)
        had = bool(d["want"] or d["ex"])
        d["want"] = [u for u in d["want"] if u != unit] + ([unit] if on else [])
        if eid in self.chapters:
            if on and d["on"] and "way" not in _dict(_dict(self.s.get("box_events")).get(eid)):
                d["way"] = "retreat"
            if on and not any(self._ch_active(c) for c in self.chapters):
                self.s["box_genesis"] = True
        elif on:
            self._wake(eid, d)
            self._first_unlock(eid, d, here or unit in self.mains(eid))
        elif had and not d["want"] and not d["ex"]:
            d["on"] = self._still_on(eid, d)
        self._put(eid, d)

    def _still_on(self, eid, d):
        """Farmed until now, and a stage of it still is (one ticked by hand, say)."""
        return d["on"] and any(st["on"] for st in self.plan(eid, d))

    def _wake(self, eid, d):
        """Something was ticked in it: it's farmed. Genesis Hard, switched off in the list, comes on
        with its first chapter - not when others are ticked, which the player switched off with it."""
        if eid in self.chapters and not d["on"] and not any(self._ch_active(c) for c in self.chapters):
            self.s["box_genesis"] = True
        d["on"] = True

    def _first_unlock(self, eid, d, wanted):
        if d["unlock"] is None and wanted and self.kind(eid) == "archive":
            d["unlock"] = self.s.flag("archive_unlock", True)

    def want_everywhere(self, unit, on):
        for eid in self.in_events.get(unit, ()):
            self.want(eid, unit, on, here=False)

    def want_all(self, eid, on):
        """Every unit of the event, or none."""
        if eid in self._stages:
            d = self.setup(eid)
            d["want"] = self.units_of(eid) if on else []
            if eid in self.chapters:
                if on and not any(self._ch_active(c) for c in self.chapters):
                    self.s["box_genesis"] = True
            else:
                d["on"] = d["on"] if on else self._still_on(eid, d)
                if on:
                    self._wake(eid, d)
                    self._first_unlock(eid, d, True)
            self._put(eid, d)

    def set_ex_stages(self, eid, on):
        if any(st["ex"] for st in self._stages.get(eid, ())):
            d = self.setup(eid)
            d["ex"] = bool(on)
            d["on"] = bool(on) or (d["on"] and bool(d["want"])) or self._still_on(eid, d)
            if on:
                self._first_unlock(eid, d, True)
            self._put(eid, d)

    def set_way(self, eid, way):
        if eid in self._stages and way in WAYS:
            self._put(eid, {**self.setup(eid), "way": way})

    def set_unlock(self, eid, on):
        if eid in self._stages:
            self._put(eid, {**self.setup(eid), "unlock": bool(on)})

    def tick_event(self, eid, on):
        """The tick in the list. Genesis chapters can be ticked directly to farm all their
        stages; other events need something to farm."""
        if eid == GENESIS:
            if not on or self.keys(eid):
                self.s["box_genesis"] = bool(on)
                self.s.save()
        elif eid in self.chapters:
            d = self.setup(eid)
            if on:
                self._wake(eid, d)
                if d["want"] and "way" not in _dict(_dict(self.s.get("box_events")).get(eid)):
                    d["way"] = "retreat"
            self._put(eid, {**d, "on": bool(on)})
        elif eid in self._stages and (not on or self.keys(eid)):
            d = self.setup(eid)
            if on:
                self._wake(eid, d)
            self._put(eid, {**d, "on": bool(on)})

    def tick_stage(self, eid, key, on):
        """One stage by hand, whatever its units say."""
        d = self.setup(eid)
        st = next((s for s in self.plan(eid, d) if s["key"] == key), None)
        if not st:
            return
        d["pick"].pop(key, None)
        if bool(on) != st["auto"]:
            d["pick"][key] = bool(on)
        if on:
            self._wake(eid, d)
            self._first_unlock(eid, d, True)
        self._put(eid, d)

    def forget_picks(self, eid):
        """Back from the stages ticked by hand to what the wanted units say."""
        if eid in self._stages:
            d = {**self.setup(eid), "pick": {}}
            d["on"] = self._still_on(eid, d)
            self._put(eid, d)

    # ---------- the list: names, favourites, order ----------
    def kind(self, eid):
        return GENESIS if eid == GENESIS or eid in self.chapters else live_data.event_kind(self.live["events"][eid])

    def game_name(self, eid):
        return "Genesis Hard" if eid == GENESIS else self.chapters.get(eid) or self.live["events"][eid].get("name") or eid

    def look(self, eid):
        d = _dict(_dict(self.s.get("box_look")).get(eid))
        name = d.get("name")
        return {"name": name if isinstance(name, str) else "", "fav": bool(d.get("fav")),
                "hide": bool(d.get("hide"))}

    def set_look(self, eid, **kw):
        if eid not in self.events():
            return
        d = {k: v for k, v in {**self.look(eid), **kw}.items() if v}
        cur = {k: v for k, v in _dict(self.s.get("box_look")).items() if k != eid}
        self.s["box_look"] = {**cur, eid: d} if d else cur
        self.s.save()

    def rename(self, eid, name):
        name = " ".join(str(name or "").split())[:60]
        if eid in self.events():
            self.set_look(eid, name="" if name == self.game_name(eid) else name)

    def name(self, eid):
        return self.look(eid)["name"] or self.game_name(eid)

    def _forget_ended(self):
        """An event that's no longer published loses its setup, name, favourite and place in the
        order: published again it's a new one."""
        ids = set(self._stages) | {GENESIS}
        for key in ("box_events", "box_look"):
            cur = _dict(self.s.get(key))
            if set(cur) - ids:
                self.s[key] = {k: v for k, v in cur.items() if k in ids}
        if set(_names(self.s.get("box_mine"))) - ids:
            self.s["box_mine"] = [e for e in _names(self.s.get("box_mine")) if e in ids]

    def sort(self):
        s = self.s.get("box_sort")
        return s if isinstance(s, str) and s in dict(SORTS) else "dev"

    def set_sort(self, sort):
        if sort in dict(SORTS):
            if sort == "mine" and not _names(self.s.get("box_mine")):
                self.s["box_mine"] = self.order()   # starts as the list is now
            self.s["box_sort"] = sort
            self.s.save()

    def dev_order(self, kinds=None):
        """By kind as the developer publishes it (or the given order of kinds)."""
        rank = live_data.clear_order(self.live, kinds)
        return sorted(self.events(), key=lambda e: rank.index(self.kind(e)))

    def order(self):
        """The events in the order they're farmed: the picked order, favourites first."""
        ids, sort = self.dev_order(), self.sort()
        if sort == "left":
            left = {e: self.left_in(e) for e in ids}
            ids.sort(key=lambda e: -left[e])
        elif sort == "name":
            ids.sort(key=lambda e: self.name(e).lower())
        elif sort == "mine":
            mine = {e: k for k, e in enumerate(_names(self.s.get("box_mine")))}
            ids.sort(key=lambda e: mine.get(e, len(mine)))   # events since then: at the end
        return sorted(ids, key=lambda e: not self.look(e)["fav"])

    def move(self, eid, to, after):
        """Drop an event before / after another one: from then on it's the player's own order."""
        ids = self.order()
        if eid not in ids or to not in ids or eid == to:
            return
        ids.remove(eid)
        ids.insert(ids.index(to) + bool(after), eid)
        self.s["box_mine"], self.s["box_sort"] = ids, "mine"
        self.s.save()

    # ---------- the run ----------
    def farmed(self, eid):
        """Whether a run does it: ticked, not hidden, and a chapter only with Genesis Hard on."""
        if eid in self.chapters:
            return self._ch_active(eid) and self.genesis_on() and not self.look(GENESIS)["hide"]
        if eid == GENESIS:
            return any(self.farmed(ch) and self.keys(ch) for ch in self.chapters)
        return self.setup(eid)["on"] and not self.look(eid)["hide"]

    def genesis_on(self):
        return self.s.flag("box_genesis", True)

    def left_in(self, eid, counter=None):
        """How many of its stages a run would still do today."""
        c = counter or box_farm.DayCounter()
        return sum(st["on"] and c.left(st["key"], st["max"]) > 0
                   for p in self.places(eid) if self.farmed(p) for st in self.plan(p))

    def wanted(self, eid):
        """The units a run farms it for."""
        if eid != GENESIS:
            return self.setup(eid)["want"]
        return list(dict.fromkeys(u for ch in self.chapters if self._ch_active(ch)
                                  for u in self.setup(ch)["want"]))

    def who(self, eid):
        """What the event is farmed for, in words."""
        ex = eid != GENESIS and self.setup(eid)["ex"]
        return self.wanted(eid) + (["EX stages"] if ex else []) or ["your own stages"]

    def jobs(self, only=None):
        """[(kind, event id or None, wanted units)] in the order they're farmed. only: a test of an
        event's id ("genesis" for Genesis Hard), for a My Day task that does some of them."""
        return [("genesis" if e == GENESIS else "box", None if e == GENESIS else e, self.wanted(e))
                for e in self.order() if (only is None or only(e)) and self.farmed(e) and self.keys(e)]

    def new_text(self):
        """"1 new event not set up", or ""."""
        out = []
        for n, w in ((sum(self.is_new(e) and not self.look(e)["hide"]
                          for e in self.events() if e != GENESIS), "event"),
                     (0 if self.look(GENESIS)["hide"] else sum(map(self.is_new, self.chapters)),
                      "Genesis chapter")):
            if n:
                out.append(f"{n} new {w}{'s' * (n != 1)}")
        return f"{' and '.join(out)} not set up" if out else ""

    def day_text(self, only=None, own=False):
        """My Day's line about it (own: a set of picked events, which says nothing of new ones)."""
        jobs, new = [eid or GENESIS for _k, eid, _u in self.jobs(only)], "" if own else self.new_text()
        if not jobs:
            return "nothing ticked" + (f" · {new}" if new else "")
        n, back = sum(len(self.keys(e)) for e in jobs), sum(bool(self.retreat_in(e)) for e in jobs)
        plural = lambda k, w: f"{k} {w}{'s' * (k != 1)}"  # noqa: E731
        return (f"{plural(n, 'stage')} in {plural(len(jobs), 'event')}"
                + (" · played on auto" if self.s.flag("box_play") else "")
                + (f" · retreats in {back}" if back else "") + (f" · {new}" if new else ""))

    def pick_list(self):
        """The events a My Day set can hold, in the list's order."""
        return [{"eid": e, "name": self.name(e), "group": KIND_NAMES[self.kind(e)],
                 "on": self.farmed(e) and bool(self.keys(e)), "stages": sum(
                     len(self.keys(p)) for p in self.places(e) if self.farmed(p)) if self.farmed(e) else 0}
                for e in self.order() if not self.look(e)["hide"]]

    def day_done(self, before=False):
        """What the farm did in each event today (before: the game day before): [{"name", "done",
        "of"}], stages finished of the stages ticked now - an event it did nothing in is there too,
        when it's ticked. A stage counts once its attempts are used up."""
        c, out = box_farm.DayCounter(), []
        counts = c.before if before else c.done
        full = lambda k: k in counts and counts[k].get("used", 0) >= max(1, counts[k].get("max", 1))  # noqa: E731
        some = lambda k: counts.get(k, {}).get("used", 0) > 0  # noqa: E731
        for eid in self.order():
            stages = [st["key"] for p in self.places(eid) for st in self._stages[p]]
            want = {st["key"] for p in self.places(eid) if self.farmed(p) for st in self.plan(p) if st["on"]}
            want |= {k for k in stages if some(k)}   # done then, unticked since
            if want:
                out.append({"name": self.name(eid), "done": sum(map(full, want)), "of": len(want),
                            "some": any(map(some, want))})
        return out

    # the party played with on auto (2.2): one for every event, and maybe another for Genesis Hard
    def party(self):
        p = self.s.get("box_party")
        return p if isinstance(p, str) and p else KEEP

    def set_party(self, name):
        self.s["box_party"] = name if isinstance(name, str) and name and name != KEEP else None
        self.s.save()

    def party_for(self, key):
        """The party for a stage (its day key): Genesis Hard's own if it has one, else the one for all."""
        return str(key).startswith("genesis|") and self.genesis_party() or self.party()

    def party_text(self):
        say = lambda p: f"party {p}" if p != KEEP else "the party the game has"  # noqa: E731
        own = self.genesis_party()
        return say(self.party()) + (f", {say(own)} in Genesis" if own else "")

    def genesis_party(self):
        p = _dict(self.s.get("box_teams")).get(GENESIS)
        return p if isinstance(p, str) else ""

    def set_genesis_party(self, name):
        """Genesis Hard's own party; blank: the one for all."""
        self.s["box_teams"] = {GENESIS: name} if isinstance(name, str) and name else {}
        self.s.save()

    # ---------- from the switches of 3.0.1 and before ----------
    def _carry_over(self, fetched):
        """Once: every live event and Genesis chapter gets a setup that farms the stages the old
        switches farmed. The file this PC starts with can be older than what's published, so an event
        that only comes with the first download after that is carried over too, not shown as new."""
        cur = _dict(self.s.get("box_events"))
        if GENESIS in cur:
            self._split_genesis(cur)
        if self.s.get("box_carried") is not True:
            cur = _dict(self.s.get("box_events"))
            for eid in self._stages:
                if eid not in cur:
                    self._put(eid, self._old_setup(eid), save=False)
            if "box_genesis" not in self.s:
                self.s["box_genesis"] = GENESIS not in _names(self.s.get("box_off"))
            kinds = self.s.get("box_order")
            if "box_sort" not in self.s and live_data.good_order(kinds):   # their own order of the kinds
                self.s["box_mine"], self.s["box_sort"] = self.dev_order(kinds), "mine"
            if fetched:
                self.s["box_carried"] = True
            self.s.save()
        if fetched:
            before = [self.s.get(k) for k in ("box_events", "box_look", "box_mine")]
            self._forget_ended()
            if before != [self.s.get(k) for k in ("box_events", "box_look", "box_mine")]:
                self.s.save()

    def _split_genesis(self, cur):
        """A 3.1 test version had one setup for all of Genesis Hard, and one unit's old Retreat switch
        turned it on for every unit. Its ticks go to the chapters; how a chapter's shared stages are
        farmed comes from its own units' old switches again."""
        d, cur = _dict(cur[GENESIS]), {k: v for k, v in cur.items() if k != GENESIS}
        want, pick, way = _names(d.get("want")), _dict(d.get("pick")), d.get("way")
        off = set(_names(_dict(self.s.get("retreat_off")).get("hard")))
        for ch in self.chapters:
            if ch in cur:
                continue
            mine = [u for u in want if u in self.units_of(ch)]
            one = {"want": mine, "ex": False, "way": "farm" if way == "retreat" and mine and not set(mine) - off
                   else way if way in WAYS else "farm",
                   "pick": {st["key"]: bool(pick[st["key"]]) for st in self._stages[ch] if st["key"] in pick}}
            cur[ch] = {**one, "on": False}
            self.s["box_events"] = cur
            cur[ch]["on"] = bool(self.keys(ch))
        self.s["box_events"], self.s["box_genesis"] = cur, bool(d.get("on"))
        self.s.save()

    def _old_setup(self, eid):
        s, gen = self.s, eid in self.chapters
        ticked = _names(s.get("genesis_units" if gen else "box_units"))
        want = [u for u in dict.fromkeys(ticked) if u in self.units_of(eid)]
        saved = _dict(s.get("genesis_counts" if gen else "box_counts"))
        counts = {u: n for u, n in saved.items() if type(n) is int and n > 0}
        ex, own = eid in _names(s.get("box_ex")), None
        if gen:
            solo, here = s.flag("genesis_solo"), {st["key"] for st in self._stages[eid]}
            known = [u for u in dict.fromkeys(ticked) if u in self.gdata]   # "Do n of m" counts over all chapters
            keys = lambda solo: here & {f"genesis|{st['stage']}" for st in  # noqa: E731
                                        genesis_farm.plan(self.gdata, known, counts, solo)}
        else:
            ev = self.live["events"][eid]
            solo = s.flag("box_solo") or eid in _names(s.get("box_solo_events"))
            by_unit, owners = live_data.units(self.live), box_farm.quest_owners(self.live)
            solos = True if s.flag("box_solo") else frozenset(_names(s.get("box_solo_events")))
            # a unit was farmed here only if Solo stages only, over all its events, left it a stage
            here = [u for u in want if any(q["event"] == eid for q in box_farm.unit_quests(
                self.live, u, [t for t in ticked if t in by_unit], solos, by_unit, owners))]
            if s.flag("box_main_only"):
                homes = box_farm.main_events(self.live)
                want = [u for u in want if not box_farm.off_main(self.live, eid, u, homes)]
                here = [u for u in here if u in want]
            own = _dict(s.get("box_own")).get(eid)
            own = {eid: set(_names(own))} if isinstance(own, list) else None
            counts = {u: n for u, n in counts.items() if n < len(by_unit.get(u, ()))}   # of all its quests
            keys = lambda solo: {box_farm.quest_key(e, q) for e, q in box_farm.plan(  # noqa: E731
                {"events": {eid: ev}}, here, counts, solo, {eid} if ex else (), own)}
        planned = keys(solo)
        waits = set(want) - set(_names(_dict(s.get("retreat_off")).get("hard" if gen else "box")))
        d = {"want": want, "ex": ex, "pick": {}, "unlock": None,
             "way": "leave" if solo and keys(False) != planned else
             "retreat" if s.flag("box_retreat") and (waits or not want) else "farm",
             "on": bool(planned) and eid not in _names(s.get("box_off"))}
        d["pick"] = {st["key"]: st["key"] in planned for st in self.plan(eid, d)
                     if st["auto"] != (st["key"] in planned)}
        if gen or self.kind(eid) != "archive":
            return d   # nothing to unlock: decided if it moves to the archive (unlocks())
        if not s.flag("archive_unlock", True):
            d["unlock"] = False
        elif planned:
            d["unlock"] = bool(ex or own) or not box_farm.unlock_reason(ev, here)
        return d

    # ---------- Ex Genesis: one pick per chapter, skip-ticketing its Extra stages ----------
    def ex_picks(self):
        return [k for k in self.s.get("ex_units") or [] if k in self.exdata]

    def set_ex(self, key, on):
        if key == "*":   # all, or none when all are ticked already
            cur = [] if len(self.ex_picks()) == len(self.exdata) else list(self.exdata)
        else:
            cur = [k for k in self.ex_picks() if k != key] + ([key] if on else [])
        self.s["ex_units"] = [k for k in self.exdata if k in cur]
        self.s.save()

    def ex_view(self):
        picks = set(self.ex_picks())
        rows = []
        for k, d in self.exdata.items():
            ch = int(k[2:])
            units = sorted({u for u, g in self.gdata.items()
                            for st in g["stages"] if st["chapter"] == ch}, key=str.lower)
            rows.append({"key": k, "title": chapter_title(d.get("name", k)), "units": units,
                         "stages": len(d.get("stages") or []), "on": k in picks})
        on = [r for r in rows if r["on"]]
        return {"rows": rows, "ticked": len(on), "stages": sum(r["stages"] for r in on)}

    # ---------- what the page shows ----------
    def _where(self, unit, stages):
        """"Hard 1–4" / "5 stages": where in the event a unit drops."""
        at = [k for k, st in enumerate(stages) if unit in st["units"]]
        nums = [re.search(r"(\d+)\s*$", stages[k]["short"]) for k in at]
        if len(at) == 1:
            return stages[at[0]]["short"]
        if all(nums) and len({stages[k]["tab"] for k in at}) == 1 and stages[at[0]]["tab"]:
            n = [int(m.group(1)) for m in nums]
            run = n == list(range(n[0], n[0] + len(n)))
            if run or len(n) < 4:
                return f"{stages[at[0]]['tab']} " + (f"{n[0]}–{n[-1]}" if run else ", ".join(map(str, n)))
        return f"{len(at)} stages"

    def _place_view(self, eid, c, opens):
        """An event's or a Genesis chapter's setup, units and stages."""
        d, plan = self.setup(eid), self.plan(eid)
        mains, pics = self.mains(eid), self.gpics if self.kind(eid) == GENESIS else self.pics
        for st in plan:
            st["left"], st["picked"] = c.left(st["key"], st["max"]), st["key"] in d["pick"]
        on, farmed = [st for st in plan if st["on"]], self.farmed(eid)
        all_units = self.units_of(eid)
        retreat_u = self.retreat_in(eid) or set()
        units = []
        solo_ch = eid in self.chapters and len(all_units) <= 1
        for u in all_units:
            home = self.in_events[u]
            chapters = sum(e in self.chapters for e in home)
            u_stages = [st for st in plan if u in st["units"]]
            if solo_ch:
                lit = d["on"]
            elif eid in self.chapters:
                lit = (u in d["want"] and any(st["on"] for st in u_stages)) or (
                    d["on"] and any(
                        st["on"] and not (
                            bool(set(st["units"]) & retreat_u) and u not in retreat_u
                        ) for st in u_stages
                    )
                )
            else:
                lit = u in d["want"]
            units.append({"unit": u, "on": u in d["want"], "lit": lit, "main": u in mains, "pic": pics.get(u),
                          "where": self._where(u, plan), "stages": len(u_stages),
                          "solo": len(all_units) <= 1,
                          "events": len(home), "wanted_in": sum(u in self.setup(e)["want"] for e in home),
                          "word": "chapter" if chapters == len(home) else "place" if chapters else "event"})
        return {"eid": eid, "kind": self.kind(eid), "name": self.name(eid), "game_name": self.game_name(eid),
                "group": KIND_NAMES[self.kind(eid)], "chapter": eid in self.chapters, "new": self.is_new(eid),
                "on": d["on"], "active": self._ch_active(eid, d) if eid in self.chapters else d["on"],
                "farmed": farmed and bool(on), "want": d["want"], "units": units,
                "way": d["way"], "ex": d["ex"], "ex_stages": sum(st["ex"] for st in plan), "stages": plan,
                "picked": len(on), "todo": sum(st["left"] > 0 for st in on) if farmed else 0,
                "retreats": bool(self.retreat_in(eid)), "unlock": self.unlocks(eid),
                "state": "" if eid in self.chapters else opens.text(eid)}

    def _genesis_view(self, c, opens):
        """Genesis Hard's entry: its chapters, and all of them together."""
        chs = [self._place_view(ch, c, opens) for ch in self.chapters]
        units = {}
        for ch in chs:
            for u in ch["units"]:
                units.setdefault(u["unit"], u)
        total = lambda k: sum(ch[k] for ch in chs)  # noqa: E731
        return {"eid": GENESIS, "kind": GENESIS, "name": self.name(GENESIS), "game_name": "Genesis Hard",
                "group": KIND_NAMES[GENESIS], "chapter": False, "chapters": chs, "new": False,
                "on": self.genesis_on() and any(ch["active"] for ch in chs), "farmed": self.farmed(GENESIS),
                "want": self.wanted(GENESIS), "units": list(units.values()), "way": "farm", "ex": False,
                "ex_stages": 0, "stages": [], "picked": sum(ch["picked"] for ch in chs if ch["active"]),
                "todo": total("todo"), "retreats": any(ch["retreats"] and ch["active"] for ch in chs),
                "unlock": False, "state": "", "party": self.genesis_party()}

    def view(self):
        c, opens = box_farm.DayCounter(), box_farm.ArchiveOpens()
        line, events = 0, []
        for eid in self.order():
            e = self._genesis_view(c, opens) if eid == GENESIS else self._place_view(eid, c, opens)
            waits = e["unlock"] and e["todo"] and not opens.is_open(eid)
            line += bool(waits)
            look = self.look(eid)
            events.append({**e, "fav": look["fav"], "hidden": look["hide"], "line": line if waits else 0})
        most, free = box_farm.archive_access(self.s), opens.free_used()
        spent = box_farm.ArchiveSpend(box_farm.SPEND_MAX).used()
        return {"events": events, "left": sum(e["todo"] for e in events),
                "running": sum(e["farmed"] for e in events),
                "sort": self.sort(), "sorts": [list(x) for x in SORTS], "play": self.s.flag("box_play"),
                "retreat_most": box_retreat.most(self.s.get("retreat_most")), "party": self.party(),
                "parties": [KEEP] + _names(self.s.get("parties")),
                "shards_today": sum(sum(r.values()) for r in shard_day.load()["rows"].values()),
                "archive": any(e["kind"] == "archive" for e in events),
                "unlocks": {"free": free, "free_most": box_farm.FREE_UNLOCKS, "spent": spent, "most": most,
                            "left": max(0, box_farm.FREE_UNLOCKS - free) + max(0, most - spent)},
                "pics": self.s.get("box_pics") or "big",
                "reset": fmt_wait(box_farm.until_reset())}
