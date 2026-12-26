"""The battle on screen (3.0), read through the mod's "battle" command (1.3.6): is one on, and is
auto on in it?

- A script waiting while a battle plays on auto isn't stuck: no warning and no picture (on_auto),
  until one battle has gone on for LONG - then something is wrong after all.
- "Keep auto on in battles" (Settings, off by default): once a battle, when auto is off, the
  battle's own auto button is pressed (keep_auto). Turned off by hand later, it stays off for that
  battle. Multiplayer battles are left alone: switching there may be sent to the other players.

The two settings here are read from ui_settings.json when they're needed (as engine.py does), so
every script and farm follows them, and a change counts at once.
"""
import json
import time

import app_config

SETTINGS_FILE = app_config.APP_DIR / "ui_settings.json"
NEEDS_MOD = (1, 3, 6)
AUTO_END = "/top/toggle_autobattle"
LONG = 1800            # s one battle may play on auto before it counts as stuck
EVERY = 3.0            # s between looks
TAKES = 4.0            # s a press of the auto button gets to show
TRIES = 3
PICTURE_AFTER, PICTURE_MAX = 5, 120    # minutes of nothing recognised before a picture is saved


def _setting(key):
    try:
        d = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return d.get(key) if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def keep_on():
    return bool(_setting("keep_auto"))


def minutes(value):
    """"Save an error picture after N minutes" as a number (blank or odd: the default)."""
    try:
        return max(1, min(PICTURE_MAX, int(value)))
    except (TypeError, ValueError):
        return PICTURE_AFTER


def picture_after():
    """The same, in seconds."""
    return minutes(_setting("picture_after")) * 60


def mod_ready(pong, needs=NEEDS_MOD):
    """The mod that answered this ping is new enough. (An unknown command makes an older mod
    close the connection, so it's never sent one.)"""
    try:
        return tuple(int(x) for x in (pong or "").split()[1].split(".")) >= needs
    except (IndexError, ValueError):
        return False


def parse(reply):
    """{"btlid", "auto", "asked", "multi", "started", "over"} of the battle on screen, or None."""
    if not reply or not reply.startswith("ok "):
        return None
    try:
        b = json.loads(reply[3:])
        return b if isinstance(b, dict) and b.get("btlid") and not b.get("over") else None
    except ValueError:
        return None


class Battle:
    """One script's or farm's view of the battles. send(command) -> reply; elements() -> the mod's
    list; press(element); say(text)."""

    def __init__(self, send, elements, press, say, pong):
        self.send, self.elements, self.press, self.say = send, elements, press, say
        self.ready = mod_ready(pong)
        self.next = self.looked = 0.0
        self.settled = self.off = None     # battle ids: nothing more to do / seen with auto off
        self.tries = 0
        self.id, self.since, self.was_auto = None, 0.0, False

    def read(self):
        return parse(self.send("battle")) if self.ready else None

    def on_auto(self):
        """A battle is playing on auto, and hasn't for longer than LONG."""
        now = time.time()
        if self.ready and now - self.looked >= EVERY:
            self.looked = now
            b = self.read()
            if b and b["btlid"] != self.id:
                self.id, self.since = b["btlid"], now
            self.was_auto = bool(b and b.get("auto"))
        return self.was_auto and now - self.since < LONG

    def too_long(self):
        """When the battle that is still playing on auto after LONG began, or 0."""
        return self.since if self.was_auto and time.time() - self.since >= LONG else 0.0

    def keep_auto(self):
        """Turn auto on when the setting says so and this battle has it off. Call it often."""
        now = time.time()
        if not self.ready or now < self.next:
            return
        self.next = now + EVERY
        if not keep_on():
            return
        b = self.read()
        if not b or not b.get("started") or b.get("multi") or b["btlid"] == self.settled:
            return
        pressed = self.tries and self.off == b["btlid"]
        if b.get("auto"):
            if pressed:
                self.say("  Auto was off in this battle - turned it on")
            self.settled, self.tries = b["btlid"], 0
            return
        if self.off != b["btlid"]:      # seen off once: the battle may still be setting itself up
            self.off, self.tries = b["btlid"], 0
            return
        if b.get("asked") is True:       # switched, and the battle takes it on its next turn: a
            return                       # second press would turn it off again
        if self.tries >= TRIES:
            self.settled, self.tries = b["btlid"], 0
            self.say("  Couldn't turn auto on in this battle")
            return
        btn = next((e for e in self.elements() if e.get("top") and e.get("on")
                    and e["path"].endswith(AUTO_END)), None)
        if btn:                          # not pressable during a skill or a talk: next look
            self.tries += 1
            self.press(btn)
            self.next = now + TAKES
