"""The Box events page's state: every box event and Genesis Hard set up on its own (3.1).

For each event: the units wanted from it, what to do with stages that also drop other units (farm
them, leave them out, or retreat until a wanted unit drops), its EX stages, single stages ticked or
unticked by hand, a team, and whether it may use one of the day's free archive unlocks. The list's
order is the order they're farmed in: favourites first, hidden events not at all.

Kept in ui_settings.json: "box_events" {event id: setup}, "box_look" {event id: own name, favourite,
hidden}, "box_sort" / "box_mine" (the order), "box_gone" (events taken off the list). An event
without a setup is new: it isn't farmed until the player sets it up.
"""
import json
import re

import app_config
import box_farm
import box_retreat
import genesis_farm
import live_data
import shard_day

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


class Box:
    """The live box events and Genesis Hard, with the player's setup from the settings."""

    def __init__(self, settings, live=None):
        self.s = settings
        self.reload(live)

    def reload(self, live=None, fetched=False):
        """fetched: these are the events published right now, not a file on this PC."""
        self.live = live if live is not None else live_data.load()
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
        if self.gdata:
            self._stages[GENESIS] = self._genesis_stages()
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

    def _genesis_stages(self):
        owners = genesis_farm.shared_owners(self.gdata)
        order = {u: k for k, u in enumerate(self.gdata)}
        return [{"key": f"genesis|{st['stage']}", "title": f"{st['stage']} · {chapter_title(st['chapter_name'])}",
                 "short": st["stage"], "tab": "Hard", "ap": None, "max": genesis_farm.SKIPS, "ex": False,
                 "units": sorted(owners[st["stage"]], key=order.get)}
                for st in genesis_farm.plan(self.gdata, list(self.gdata))]

    # ---------- the setup of one event ----------
    def events(self):
        """Every event on the list (and "genesis"), in the live file's order."""
        gone = set(_names(self.s.get("box_gone")))
        return [e for e in self._stages if e not in gone]

    def units_of(self, eid):
        """The event's units: its main units first, then as its stages drop them."""
        seen = list(dict.fromkeys(u for st in self._stages.get(eid, ()) for u in st["units"]))
        mains = self.mains(eid)
        return sorted(seen, key=lambda u: u not in mains)

    def mains(self, eid):
        return set() if eid == GENESIS else set(live_data.main_units(self.live["events"][eid]))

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

    def plan(self, eid, d=None):
        """What a run does with each stage: the stage, "want" (the wanted units it drops), "others"
        (how many it also drops), "auto" (what the units and the shared stages' setting say) and
        "on" (that, or the player's own tick)."""
        d = d or self.setup(eid)
        want, out = set(d["want"]), []
        for st in self._stages.get(eid, ()):
            mine = [u for u in d["want"] if u in st["units"]]
            others = len(set(st["units"]) - want)
            auto = d["ex"] if st["ex"] else bool(mine) and not (others and d["way"] == "leave")
            out.append({**st, "want": mine, "others": others, "auto": auto,
                        "on": d["pick"].get(st["key"], auto)})
        return out

    def keys(self, eid):
        """The stage keys a run farms in this event."""
        return {st["key"] for st in self.plan(eid) if st["on"]}

    def retreat_in(self, eid):
        """The units a retreat waits for in this event, or None: it doesn't retreat there."""
        d = self.setup(eid)
        if d["way"] != "retreat" or not any(
                st["on"] and box_retreat.wanted(st["units"], d["want"]) for st in self.plan(eid, d)):
            return None
        return set(d["want"])

    def unlocks(self, eid):
        """Whether the event may use one of the day's free unlocks when it's locked."""
        return self.kind(eid) == "archive" and bool(self.setup(eid)["unlock"])

    # ---------- changing it ----------
    def want(self, eid, unit, on, here=True):
        """Tick a unit in one event. here: ticked on the event's own page, which also lets it use a
        free unlock unless the player chose; ticked for every event at once, only an event whose
        main unit it is does (so Eins doesn't spend the day's 3 on Acht's and Zehn's events)."""
        if unit not in self.units_of(eid):
            return
        d = self.setup(eid)
        had = bool(d["want"] or d["ex"])
        d["want"] = [u for u in d["want"] if u != unit] + ([unit] if on else [])
        if on:
            d["on"] = True
            self._first_unlock(eid, d, here or unit in self.mains(eid))
        elif had and not d["want"] and not d["ex"]:
            d["on"] = False
        self._put(eid, d)

    def _first_unlock(self, eid, d, wanted):
        if d["unlock"] is None and wanted and self.kind(eid) == "archive":
            d["unlock"] = self.s.flag("archive_unlock", True)

    def want_everywhere(self, unit, on):
        for eid in self.in_events.get(unit, ()):
            if eid in self.events():
                self.want(eid, unit, on, here=False)

    def want_all(self, eid, on):
        """Every unit of the event, or none."""
        if eid in self._stages:
            d = self.setup(eid)
            d["want"] = self.units_of(eid) if on else []
            d["on"] = bool(on) or (d["on"] and d["ex"])
            if on:
                self._first_unlock(eid, d, True)
            self._put(eid, d)

    def set_ex_stages(self, eid, on):
        if any(st["ex"] for st in self._stages.get(eid, ())):
            d = self.setup(eid)
            d["ex"] = bool(on)
            d["on"] = bool(on) or (d["on"] and bool(d["want"]))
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
        """The event's tick in the list. One with nothing to farm can't be ticked."""
        if eid in self._stages and (not on or self.keys(eid)):
            self._put(eid, {**self.setup(eid), "on": bool(on)})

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
            d["on"] = True
            self._first_unlock(eid, d, True)
        self._put(eid, d)

    def forget_picks(self, eid):
        """Back from the stages ticked by hand to what the wanted units say."""
        if eid in self._stages:
            d = {**self.setup(eid), "pick": {}}
            d["on"] = d["on"] and any(st["on"] for st in self.plan(eid, d))
            self._put(eid, d)

    # ---------- the list: names, favourites, order ----------
    def kind(self, eid):
        return GENESIS if eid == GENESIS else live_data.event_kind(self.live["events"][eid])

    def game_name(self, eid):
        return "Genesis Hard" if eid == GENESIS else self.live["events"][eid].get("name") or eid

    def look(self, eid):
        d = _dict(_dict(self.s.get("box_look")).get(eid))
        name = d.get("name")
        return {"name": name if isinstance(name, str) else "", "fav": bool(d.get("fav")),
                "hide": bool(d.get("hide"))}

    def set_look(self, eid, **kw):
        if eid not in self._stages:
            return
        d = {k: v for k, v in {**self.look(eid), **kw}.items() if v}
        cur = {k: v for k, v in _dict(self.s.get("box_look")).items() if k != eid}
        self.s["box_look"] = {**cur, eid: d} if d else cur
        self.s.save()

    def rename(self, eid, name):
        name = " ".join(str(name or "").split())[:60]
        if eid in self._stages:
            self.set_look(eid, name="" if name == self.game_name(eid) else name)

    def name(self, eid):
        return self.look(eid)["name"] or self.game_name(eid)

    def remove(self, eid):
        """Off the list, its setup forgotten. Genesis stays: it isn't an event that ends."""
        if eid in self.live.get("events", {}):
            for key in ("box_events", "box_look"):
                self.s[key] = {k: v for k, v in _dict(self.s.get(key)).items() if k != eid}
            self.s["box_gone"] = [e for e in _names(self.s.get("box_gone")) if e != eid] + [eid]
            self.s.save()

    def bring_back(self):
        """"Check for new events": the events taken off the list that are still live come back, as
        new ones."""
        if self.s.get("box_gone"):
            self.s["box_gone"] = []
            self.s.save()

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
            c = box_farm.DayCounter()
            left = {e: sum(st["on"] and c.left(st["key"], st["max"]) > 0 for st in self.plan(e))
                    if self.farmed(e) else 0 for e in ids}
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
        return self.setup(eid)["on"] and not self.look(eid)["hide"]

    def who(self, eid):
        """What the event is farmed for, in words."""
        d = self.setup(eid)
        return d["want"] + (["EX stages"] if d["ex"] else []) or ["your own stages"]

    def jobs(self):
        """[(kind, event id or None, wanted units)] in the order they're farmed."""
        return [("genesis" if e == GENESIS else "box", None if e == GENESIS else e, self.setup(e)["want"])
                for e in self.order() if self.farmed(e) and self.keys(e)]

    def day_text(self):
        """My Day's line about it."""
        jobs = [eid or GENESIS for _k, eid, _u in self.jobs()]
        if not jobs:
            return "nothing ticked"
        n, back = sum(len(self.keys(e)) for e in jobs), sum(bool(self.retreat_in(e)) for e in jobs)
        plural = lambda k, w: f"{k} {w}{'s' * (k != 1)}"  # noqa: E731
        return (f"{plural(n, 'stage')} in {plural(len(jobs), 'event')}"
                + (" · played on auto" if self.s.flag("box_play") else "")
                + (f" · retreats in {back}" if back else ""))

    # the party played with on auto (2.2): one for every event, unless an event or a stage has its own
    def party(self):
        p = self.s.get("box_party")
        return p if isinstance(p, str) and p else "Keep current"

    def set_party(self, name):
        self.s["box_party"] = name if isinstance(name, str) and name and name != "Keep current" else None
        self.s.save()

    def party_for(self, key):
        """The party for a stage (its day key): its own, else its event's, else the one for all."""
        t = self.teams()
        return t.get(key) or t.get(str(key).split("|")[0]) or self.party()

    def party_text(self):
        p = self.party()
        return f"party {p}" if p != "Keep current" else "the party the game has"

    def teams(self):
        return {k: v for k, v in _dict(self.s.get("box_teams")).items() if isinstance(v, str) and v}

    def set_team(self, key, name):
        """The party for one stage (its key) or a whole event (its id); blank: as the rest."""
        t = self.teams()
        if isinstance(name, str) and name:
            t[str(key)] = name
        else:
            t.pop(str(key), None)
        self.s["box_teams"] = t
        self.s.save()

    # ---------- from the switches of 3.0.1 and before ----------
    def _carry_over(self, fetched):
        """Once: every live event gets a setup that farms the stages the old switches farmed. The
        file this PC starts with can be older than what's published, so an event that only comes
        with the first download after that is carried over too, not shown as new."""
        if self.s.get("box_carried") is True:
            return
        cur, did = _dict(self.s.get("box_events")), _names(self.s.get("box_carried"))
        for eid in self._stages:
            if eid not in cur and eid not in did:   # did: carried over, then taken off the list
                self._put(eid, self._old_setup(eid), save=False)
        kinds = self.s.get("box_order")
        if "box_sort" not in self.s and live_data.good_order(kinds):   # their own order of the kinds
            self.s["box_mine"], self.s["box_sort"] = self.dev_order(kinds), "mine"
        self.s["box_carried"] = True if fetched else sorted({*did, *self._stages})
        self.s.save()

    def _old_setup(self, eid):
        s, gen = self.s, eid == GENESIS
        ticked = _names(s.get("genesis_units" if gen else "box_units"))
        want = [u for u in dict.fromkeys(ticked) if u in self.units_of(eid)]
        saved = _dict(s.get("genesis_counts" if gen else "box_counts"))
        counts = {u: n for u, n in saved.items() if type(n) is int and n > 0}
        ex, own = eid in _names(s.get("box_ex")), None
        if gen:
            solo = s.flag("genesis_solo")
            keys = lambda solo: {f"genesis|{st['stage']}" for st in  # noqa: E731
                                 genesis_farm.plan(self.gdata, want, counts, solo)}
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
        if not gen and not s.flag("archive_unlock", True):
            d["unlock"] = False
        elif not gen and planned:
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

    def view(self):
        c = box_farm.DayCounter()
        teams, listed, line, events = self.teams(), set(self.events()), 0, []
        wants = {e: set(self.setup(e)["want"]) for e in listed}
        for eid in self.order():
            d, look, plan = self.setup(eid), self.look(eid), self.plan(eid)
            mains, pics = self.mains(eid), self.gpics if eid == GENESIS else self.pics
            for st in plan:
                st["left"] = c.left(st["key"], st["max"])
                st["picked"] = st["key"] in d["pick"]
                st["party"] = teams.get(st["key"], "")
            on, farmed = [st for st in plan if st["on"]], self.farmed(eid)
            todo = sum(st["left"] > 0 for st in on) if farmed else 0
            unlock = self.unlocks(eid)
            line += bool(unlock and todo)
            units = []
            for u in self.units_of(eid):
                home = [e for e in self.in_events[u] if e in listed]
                units.append({"unit": u, "on": u in wants[eid], "main": u in mains, "pic": pics.get(u),
                              "where": "" if eid == GENESIS else self._where(u, plan),
                              "stages": sum(u in st["units"] for st in plan),
                              "events": len(home), "wanted_in": sum(u in wants[e] for e in home)})
            events.append({
                "eid": eid, "kind": self.kind(eid), "group": KIND_NAMES[self.kind(eid)],
                "name": self.name(eid), "game_name": self.game_name(eid), "fav": look["fav"],
                "hidden": look["hide"], "new": self.is_new(eid), "on": d["on"], "farmed": farmed and bool(on),
                "want": d["want"], "units": units, "way": d["way"], "ex": d["ex"],
                "ex_stages": sum(st["ex"] for st in plan), "stages": plan, "picked": len(on), "todo": todo,
                "retreats": bool(self.retreat_in(eid)), "unlock": unlock,
                "line": line if unlock and todo else 0, "party": teams.get(eid, "")})
        return {"events": events, "left": sum(e["todo"] for e in events),
                "running": sum(e["farmed"] for e in events),
                "sort": self.sort(), "sorts": [list(x) for x in SORTS], "play": self.s.flag("box_play"),
                "retreat_most": box_retreat.most(self.s.get("retreat_most")), "party": self.party(),
                "parties": ["Keep current"] + _names(self.s.get("parties")),
                "shards_today": sum(sum(r.values()) for r in shard_day.load()["rows"].values()),
                "pics": self.s.get("box_pics") or "big",
                "reset": fmt_wait(box_farm.until_reset())}
