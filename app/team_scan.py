"""Team scan (3.1.1): the names of all your teams, read off the team screen that's open in the game,
for the team menus on Box events and Daily. It only opens the team list, scrolls through it and
closes it again on the team that was picked: it never goes to another screen and never changes the
team. On any other screen it says so and stops.
"""
import re

from genesis_farm import GenesisFarm
from party import PULL_ITEM, PULL_LIST, PartyMixin

OPEN_ONE = "Open a team screen in the game first (tap any stage), then press Scan teams again."
FIXED = "This stage brings its own team, so there's no team list here. Open another stage and scan again."
SHUT = "The team list didn't open. Press Scan teams again, or try it on another stage."
STEPS = 6   # scrolls from the top of the list to its end


class CantScan(RuntimeError):
    """The scan can't be done here: the text says what to do."""


class TeamScan(PartyMixin, GenesisFarm):
    def rows(self):
        """{place in the list: name} for the rows the game shows now."""
        out = {}
        for e in self.elements():
            m = PULL_ITEM.search(e["path"])
            if m and e["text"].strip():
                out[int(m.group(1))] = e["text"].strip()
        return out

    def read_rows(self):
        """Every row of the open list, scrolled from its top to its end."""
        seen = self.rows()
        anchor = next((e for e in self.elements() if e["top"] and PULL_LIST in e["path"]), None)
        for step in range(STEPS + 1 if anchor else 0):
            self.send(f"scroll {anchor['x']:.4f} {anchor['y']:.4f} {1 - step / STEPS:.3f}")
            self.sleep(0.4)
            seen.update(self.rows())
        return [seen[i] for i in sorted(seen)]

    def close(self, now, names):
        """Close the list with its own button (tested 2026-12-28): no team is pressed. If it stays
        open, press the team it had - unless two have that name, where that could change it."""
        if self.pulldown_items():
            self.press(self.team_el(), "Team")
            self.wait_for(lambda: not self.pulldown_items(), 3)
        if now and names.count(now) == 1:
            self.close_pulldown(now)   # (nothing to do once it's closed)
        if self.pulldown_items():
            self.say("The team list is still open in the game: close it by hand", "warn")
        elif now and self.party_now() != now:
            self.say(f"Check your team in the game: it was {now} before the scan", "warn")

    def scan(self):
        """All the team names, in the game's order. CantScan when there's no team list here."""
        if not self.on_team():
            raise CantScan(OPEN_ONE)
        if not self.party_button():
            raise CantScan(FIXED)
        now = self.party_now()
        self.status("reading your teams")
        if not self.open_pulldown() and not self.open_pulldown():
            raise CantScan(SHUT)
        names = []
        try:
            names = self.read_rows()
            # the open button's own text has every name too, the picked one maybe first: it fills
            # in what the rows didn't show
            e = self.team_el()
            parts = {p.strip() for n in names for p in [n, *n.split(" | ")]}
            names += [n for n in re.split(r"\s\|\s", e["text"].strip() if e else "")
                      if n and n not in parts]
        finally:
            if not self.stop.is_set():
                self.close(now, names)
        if not names:
            raise CantScan(SHUT)
        for n in sorted({n for n in names if names.count(n) > 1}):
            self.say(f"{names.count(n)} teams are called {n}: TACMonkey always takes the first. "
                     "Rename one in the game to tell them apart", "warn")
        return list(dict.fromkeys(names))


__all__ = ["TeamScan", "CantScan", "OPEN_ONE", "FIXED", "SHUT"]
