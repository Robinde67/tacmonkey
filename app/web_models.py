"""The pages' state without any window: settings, Daily stages, Leaves (Box events: box_setup.py). The pages (app/web) get it through api.py; it's kept in ui_settings.json.
"""
import json

import app_config
import box_farm
import daily_farm
import daily_log
import daily_model
import genesis_farm
from box_setup import KIND_NAMES, Box, chapter_title, fmt_wait
from party import KEEP

SETTINGS = app_config.APP_DIR / "ui_settings.json"


# ---------- settings ----------
class Settings(dict):
    """ui_settings.json as a dict. save() writes it back, keeping keys it doesn't know."""

    def __init__(self, path=None):
        super().__init__()
        self.path = path or SETTINGS
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                self.update(d)
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            self.path.write_text(json.dumps(dict(self), indent=2),   # ASCII: the 1.9 window reads it too
                                 encoding="utf-8")
        except OSError:
            pass

    def flag(self, key, default=False):
        return bool(self.get(key, default))


def leaf_settings(s):
    return genesis_farm.leaf_settings(s.get("leaf_per"), s.get("leaf_most"), s.get("leaf_floor"),
                                      s.get("leaf_item"))


# ---------- Daily ----------
class Daily:
    """Daily stages: the built-in ones and the player's own, ticks, parties, today's counts."""

    def __init__(self, settings):
        self.s = settings

    def _d(self):
        d = self.s.get("daily")
        if not isinstance(d, dict):
            d = self.s["daily"] = {}
        return d

    def specs(self):
        d = self._d()
        custom = [daily_farm.custom_spec(c) for c in d.get("custom") or []
                  if isinstance(c, dict) and c.get("id") and c.get("title")]
        return daily_farm.builtin_specs() + custom

    def ticked(self):
        d, keys = self._d(), [s["key"] for s in self.specs()]
        if not isinstance(d.get("ticked"), list):
            return set(keys)
        known = d.get("known") if isinstance(d.get("known"), list) else keys
        return {k for k in keys if k in d["ticked"] or k not in known}   # new built-ins: on

    def party(self, key):
        return (self._d().get("party") or {}).get(key, KEEP)
    
    def retreat_items(self, key):
        raw = (self._d().get("retreat_items") or {}).get(key)
        return [str(x).strip() for x in raw if isinstance(x, str) and x.strip()] if isinstance(raw, list) else []

    def set_retreat_items(self, key, items):
        r = self._d().setdefault("retreat_items", {})
        clean = list(dict.fromkeys(str(x).strip()[:80] for x in (items or []) if str(x).strip()))
        if clean:
            r[key] = clean
        else:
            r.pop(key, None)
        self.s.save()

    RUNS_MAX = 99

    def runs(self, key):
        """The player's own runs a day for a stage (None: the game's count)."""
        n = (self._d().get("runs") or {}).get(key)
        return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else None

    def set_runs(self, key, n):
        r = self._d().setdefault("runs", {})
        try:
            n = int(n) if n not in (None, "") else 0
        except (TypeError, ValueError):
            n = 0
        if n <= 0:
            r.pop(key, None)                    # blank / 0: back to the game's count
        else:
            r[key] = min(n, self.RUNS_MAX)
        self.s.save()

    CUSTOM_KEYS = ("id", "list", "title", "ap", "per_day", "nth", "banner", "sub")

    def custom(self):
        return [daily_farm.custom_spec(c) for c in self._d().get("custom") or []
                if isinstance(c, dict) and c.get("id") and c.get("title")]

    def _save_custom(self, specs):
        self._d()["custom"] = [{x: s.get(x) for x in self.CUSTOM_KEYS} for s in specs]
        self.s.save()

    def add(self, specs):
        """New stages from the "+ Add stages" picker, each after its own banner's (ticked)."""
        self._save_custom(daily_model.insert_specs(self.custom(), specs))

    def remove(self, keys):
        keys = set(keys)
        gone = [s for s in self.custom() if s["key"] in keys]
        self._save_custom([s for s in self.custom() if s["key"] not in keys])
        party, runs = self._d().get("party") or {}, self._d().get("runs") or {}
        retreat = self._d().get("retreat_items") or {}
        for s in gone:
            party.pop(s["key"], None)
            runs.pop(s["key"], None)
            retreat.pop(s["key"], None)
        self.s.save()
        return gone

    def counts(self):
        c = self._d().get("counts") or {}
        return c.get("c", {}) if c.get("day") == box_farm.game_day() else {}

    def rows(self):
        on = self.ticked()
        return [{**spec, "party": self.party(spec["key"]), "runs": self.runs(spec["key"]),
                 "retreat_items": self.retreat_items(spec["key"])}
                for spec in self.specs() if spec["key"] in on]

    def set_tick(self, key, on):
        d, keys = self._d(), [s["key"] for s in self.specs()]
        t = self.ticked()
        (t.add if on else t.discard)(key)
        d["ticked"], d["known"] = [k for k in keys if k in t], keys
        self.s.save()

    def set_party(self, key, name):
        p = self._d().setdefault("party", {})
        if name == KEEP:
            p.pop(key, None)
        else:
            p[key] = name
        self.s.save()

    def set_counts(self, counts):
        d, day = self._d(), box_farm.game_day()
        c = d.get("counts") if isinstance(d.get("counts"), dict) else {}
        if c.get("day") != day:
            c = {"day": day, "c": {}}
        c["c"].update({k: list(v) for k, v in counts.items()})
        d["counts"] = c
        self.s.save()

    def view(self):
        on, c, log = self.ticked(), self.counts(), daily_log.RunLog()
        rows, ap_day, runs_day, left = [], 0, 0, 0
        for spec in self.specs():
            k, ap = spec["key"], spec.get("ap") or 0
            used, limit = c.get(k, (None, spec.get("per_day")))
            runs, seen = self.runs(k), log.seen(k)
            total = None
            if seen:
                limit = seen.get("limit")      # what its row really has (a scan before 2.7.2 took
                #                                the stars for a daily limit)
                if not seen.get("daily"):
                    total = seen["used"] if limit else None
            if runs and seen and not (seen.get("daily") and limit):
                # 2.7.2: not a daily count: Runs a day goes by the runs played here today
                used, a, more = daily_farm.plan_runs(runs, total, limit, False, log.mine(k))
                full = not more
            else:
                a = daily_farm.goal_of(limit, runs)
                full = bool(a) and used is not None and used >= a
                a = a or 1
            if log.closed(k):                  # the game: "No attempts left for today."
                full = True
                if runs or not used:
                    used = max(log.mine(k), a)
            if k in on:
                ap_day += ap * a
                runs_day += a
                left += not full
            group = "My stages" if spec.get("custom") else (
                "Event Quest" if spec.get("list") == "event" else "Daily Quests")
            rows.append({"key": k, "title": (spec.get("name") if spec.get("custom") else None) or spec.get("title") or k, "ap": ap, "a": a,
                         "runs": runs, "limit": limit, "custom": bool(spec.get("custom")),
                         "used": used, "on": k in on, "full": full, "group": group,
                         "total": total, "out": total is not None and total >= limit,
                         "party": self.party(k), "retreat_items": self.retreat_items(k)})
        d = self._d()
        return {"rows": rows, "ticked": len(on), "ap": ap_day, "runs": runs_day, "left": left,
                "read": bool(c), "home": d.get("home", True), "restore": d.get("restore", True),
                "leaves": d.get("leaves", False), "reset": fmt_wait(box_farm.until_reset()),
                "parties": [KEEP] + [p for p in self.s.get("parties") or [] if isinstance(p, str)]}


__all__ = ["Settings", "Box", "Daily", "leaf_settings", "chapter_title", "fmt_wait", "KIND_NAMES"]
