from anvil import *

from ._anvil_designer import WeekDayTemplate
from ... import state


class WeekDay(WeekDayTemplate):
    """One day of the first week: {date, day, items: [{time, title}]}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.day.text, self.date.text = "Day %d" % self.item["day"], state.weekday_date(self.item["date"])
        state.heading(self.day, 3)
        self.items_panel.items = self.item["items"]
