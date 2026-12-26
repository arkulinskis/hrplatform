from anvil import *

from ._anvil_designer import AwayTemplate
from ... import state


class Away(AwayTemplate):
    """#away/<key>: the wall screen (server_code/Away.py). No sign-in, no menu; first names and "away" only; reads itself again
    every ten minutes. A lost connection keeps the last names on the screen and says so."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self._key = args[0] if args else ""
        self.bad_part.visible = False
        state.heading(self.date, 1)
        self._load()
        self.timer.interval = 600

    @handle("timer", "tick")
    def timer_tick(self, **event_args):
        self._load()

    def _load(self):
        import anvil.server
        try:
            r = anvil.server.call_s("away_board", self._key, state.today_iso())
        except anvil.server.AppOfflineError:
            self.foot.text = "No connection. These names may be out of date."
            return
        ok = bool(r.get("ok"))
        self.ok_part.visible, self.bad_part.visible = ok, not ok
        if not ok:
            self.bad_text.text = r.get("error") or ""
            return
        t = r["days"][0]
        self.date.text = state.weekday_date(t["date"], True)
        self.today_line.text = t["holiday"] or ("It's the weekend" if t["weekend"] else "Away today" if t["away"] else "Everyone is in today")
        self.today_panel.items = t["away"]
        self.next_panel.items = r["days"][1:]
        self.foot.text = "%s · updated %s" % (r["company"], state.clock())
