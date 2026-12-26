from anvil import *

from ._anvil_designer import RulesTemplate
from ... import state


class Rules(RulesTemplate):
    """#rules, HR admins: Québec's vacation minimum and holidays beside the company's own (server_code/Quebec.py). Off by default."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        hr = state.is_hr()
        self.denied_box.visible, self.main_box.visible = not hr, hr
        if hr:
            self.spring_box.items = [("Good Friday", "friday"), ("Easter Monday", "monday")]
            self._load()

    def _load(self):
        d = state.call("quebec_overview")
        if d is None:
            return
        self.on_box.checked = self.on_part.visible = d["on"]
        self.checked_line.text = "Read on the official pages on %s. Rules change: open the link before you decide something that matters." % state.fmt_date(d["checked"])
        self.rules_panel.items = d["rules"]
        self.open_text.text = "\n\n".join(d["open"])
        if not d["on"]:
            return
        self.type_box.items = [(t["name"], t["id"]) for t in d["types"]]
        self.type_box.selected_value = d["type_id"]
        self.spring_box.selected_value = d["spring"]
        low = [p for p in d["people"] if p["gap"]]
        self.vac_line.text = "Vacation to take from 1 May %d, earned up to 30 April %d. %s%s" % (
            d["year"], d["year"], "%s below the minimum." % state.plural(len(low), "person is", "people are") if low else "Nobody is below the minimum.",
            " %s not compared." % state.plural(d["contractors"], "contractor is", "contractors are") if d["contractors"] else "")
        self.people_panel.items = [{"title": p["name"], "sub": "%s of service on 30 April: at least %s. Your company gives %s.%s" % (
            p["service"], state.days(p["minimum"]), state.days(p["gives"]), " Works part-time: check the days yourself." if p["part"] else ""),
            "badge": "%s short" % state.days(p["gap"]) if p["gap"] else "Fine", "tone": "bad" if p["gap"] else "good"} for p in sorted(d["people"], key=lambda p: -p["gap"])]
        self.gap_part.visible = bool(low)
        self.gap_panel.items = [{"id": p["id"], "label": "%s, %+g days" % (p["name"], p["gap"]), "on": False} for p in low]
        self.hol_panel.items = [{"title": h["name"], "sub": state.weekday_date(h["date"], True), "badge": "In your holidays" if h["have"] else "Missing",
                                 "tone": "good" if h["have"] else "warn"} for h in d["holidays"]]
        self.hol_button.visible = any(not h["have"] for h in d["holidays"])

    def _set(self):
        if state.call("quebec_set", bool(self.on_box.checked), self.spring_box.selected_value or "friday", self.type_box.selected_value):
            self._load()

    @handle("on_box", "change")
    def on_box_change(self, **event_args):
        self._set()

    @handle("spring_box", "change")
    def spring_box_change(self, **event_args):
        self._set()

    @handle("type_box", "change")
    def type_box_change(self, **event_args):
        self._set()

    @handle("hol_button", "click")
    def hol_button_click(self, **event_args):
        r = state.call("quebec_holidays")
        if r:
            state.toast("%s added" % state.plural(r["added"], "holiday"), "ok")
            self._load()

    @handle("raise_button", "click")
    def raise_button_click(self, **event_args):
        r = state.call("quebec_raise", [x["id"] for x in self.gap_panel.items or [] if x["on"]])
        if r:
            state.toast("%s added, with the rule as the reason" % state.plural(r["raised"], "correction"), "ok")
            self._load()
