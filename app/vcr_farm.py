"""What a farm that plays battles needs: which screen of the play loop is up (team screen, battle,
Quest Missions, EXP count-up, results ...), pressing on from it, and refilling AP. The loop itself
is daily_farm.DailyFarm.play. (Until 2.5.3 this was also the VCR farm, hence the name.)
"""
import time

import gamewin
from genesis_farm import GenesisFarm, LeafLimit
from party import PartyMixin, KEEP

GO_END = "/w/go"                      # team screen: PartyEditor2(Clone)/.../main/w/go
RETRY_END = "/buttons/btn_retry"      # result screen: Try Again!
MISSIONS_END = "/CloseMissionDetail"  # Quest Missions panel after the battle
EXPSKIP_END = "/expskip"              # the EXP count-up
SHOP = "UnlockGuerrillaShopPopup"     # "Peddler Shop: Bazaar Found!" - View Later
EMPTY = (0.5, 0.95)                   # empty space under the missions panel / between buttons
CONFIRM_AFTER_GO = 15  # s after Go in which a Cancel / Confirm dialog is the open-slots one


class VcrFarm(PartyMixin, GenesisFarm):
    def __init__(self, use_leaves=True, party=KEEP, on_parties=None, parties=(), **kw):
        super().__init__(mode="hard", **kw)
        self.party = party            # switched to on the team screen (KEEP: left alone)
        # the party names saved from an earlier read: the dropdown is read again only when
        # there are none yet, or a picked party isn't among them (renamed in the game)
        self.parties, self.first_party, self.on_parties = list(parties), None, on_parties
        self.counter = None
        self.use_leaves = use_leaves
        self.go_at = 0.0              # when the farm last pressed Go (for the open-slots dialog)

    # ---------- what's on screen ----------
    def state(self):
        """(name, top elements): apwindow, shop, popup, confirm, missions, expskip, result, team,
        battle, other. confirm: the open-slots dialog just after our Go. popup: a known popup (gamewin.KNOWN_POPUPS - Vision Clear Reward, Level Up ...)
        over whatever screen; it's checked before the result screen, whose Try Again! still
        reads as pressable under it."""
        every = self.elements()
        els = [e for e in every if e["top"]]
        on = [e for e in els if e["on"]]
        paths = " ".join(e["path"] for e in els)
        ends = lambda end: next((e for e in on if e["path"].endswith(end)), None)
        if "HealAPItemList" in paths or "UseApHealItem" in paths or "HealApResult" in paths:
            return "apwindow", els
        if SHOP in paths:
            return "shop", els
        if gamewin.known_popup(every):
            return "popup", every
        if time.time() - self.go_at < CONFIRM_AFTER_GO and gamewin.team_confirm(every):
            return "confirm", every
        if ends(MISSIONS_END):
            return "missions", els
        if ends(EXPSKIP_END):
            return "expskip", els
        if ends(RETRY_END):
            return "result", els
        if "PartyEditor2" in paths and ends(GO_END):
            return "team", els
        if any("BattleUI" in e["path"] for e in every):
            return "battle", els
        return "other", els

    # ---------- pressing on ----------
    def press_end(self, els, end, what):
        btn = next((e for e in els if e["on"] and e["path"].endswith(end)), None)
        self.press(btn, what)
        if end == GO_END:
            self.go_at = time.time()

    def confirm_open_slots(self, els):
        """"There's one or more open slots in your party. Start anyway?" right after our Go
        (a fixed party with empty slots, like Road to the Top's): Confirm."""
        btn = gamewin.team_confirm(els)
        if btn:
            self.press(btn, "Confirm")
            self.log("  Open slots in the party - Confirm (start anyway)")
            self.go_at = 0.0
            self.gone(btn, 3)

    def refill(self):
        if not self.use_leaves:
            self.close_ap_window()
            raise LeafLimit("Out of AP - stopping (Use leaves is off)")
        self.log("  Out of AP - refilling")
        self.replenish_ap()
        self.log(f"  AP refilled ({self.leaf_summary()})")

    def nudge(self):
        """A screen that hasn't moved for a while: close a game notice or known popup if one is
        up (close_popups), else tap empty space."""
        if self.unknown_popup():
            return
        before = self.probe(EMPTY)
        self.close_popups()
        if self.probe(EMPTY) == before:
            self.tap(EMPTY)
