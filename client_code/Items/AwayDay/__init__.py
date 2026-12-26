from anvil import *

from ._anvil_designer import AwayDayTemplate
from ... import state


class AwayDay(AwayDayTemplate):
    """One of the next days on the wall screen: {date, holiday, away}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        self.day.text = state.weekday_date(it["date"])
        self.names.text = it["holiday"] or ", ".join(a["name"] + (" (%s)" % a["text"][10:] if a["text"].startswith("away this ") else "") for a in it["away"]) or "Everyone is in"
