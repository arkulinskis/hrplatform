from anvil import *

from ._anvil_designer import TimelineDayTemplate
from ... import state


class TimelineDay(TimelineDayTemplate):
    """What took effect on one day: {date, lines, last}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.when.text = state.fmt_date(self.item["date"])
        self.text.text = "\n".join(self.item["lines"])
        self.row.classes["last"] = bool(self.item.get("last"))
        self.row.classes["ahead"] = self.item["date"] > state.today_iso()
