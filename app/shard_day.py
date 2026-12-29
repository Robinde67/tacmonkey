"""Today's box farm shards (2.2): every stage's shards with the event or Genesis chapter they came
from, kept for the game's day (it changes at 00:00 GMT) and the one before. The Box events page's Shards
popup reads it; a new day starts empty.

    {"day": "2026-12-13", "rows": {"<source>": {"<unit>": shards}}, "last": {"day", "rows"}}
"""
import datetime
import json
import threading

import app_config

FILE = app_config.APP_DIR / "box_shards.json"
_lock = threading.Lock()


def game_day(now=None):
    """The game's day: it changes at 00:00 GMT, whatever the PC's time zone."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return now.strftime("%Y-%m-%d")


def day_before(day):
    """The game day before "2026-12-13"."""
    return (datetime.date.fromisoformat(day) - datetime.timedelta(days=1)).isoformat()


def load(path=None):
    """Today's {"day", "rows"}, with "last": the same of the day before."""
    d, day = app_config.read_dict(path or FILE), game_day()
    rows = lambda x, of: x["rows"] if isinstance(x, dict) and x.get("day") == of \
        and isinstance(x.get("rows"), dict) else {}  # noqa: E731
    before = day_before(day)
    return {"day": day, "rows": rows(d, day),
            "last": {"day": before, "rows": rows(d, before) or rows(d.get("last"), before)}}


def add(source, got, path=None):
    """Add a stage's {unit: shards} under source (an event's name, "Genesis ch19 ...")."""
    got = {u: n for u, n in (got or {}).items() if isinstance(n, int) and n > 0}
    if not got:
        return
    path = path or FILE
    with _lock:
        d = load(path)
        row = d["rows"].setdefault(source or "Other", {})
        for u, n in got.items():
            row[u] = row.get(u, 0) + n
        try:
            path.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
