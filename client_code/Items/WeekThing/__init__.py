from anvil import *

from ._anvil_designer import WeekThingTemplate


class WeekThing(WeekThingTemplate):
    """A line of a day: {time, title}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.time.text, self.title.text = self.item["time"], self.item["title"]
        self.time.visible = bool(self.item["time"])
