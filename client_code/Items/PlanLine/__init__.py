from anvil import *

from ._anvil_designer import PlanLineTemplate


class PlanLine(PlanLineTemplate):
    """One line of a first week plan: {day 1-5, time, title}. Keeps the item up to date; the panel gets x-remove(item)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        self.day_box.items = [("Day %d" % n, n) for n in range(1, 6)]
        self.day_box.selected_value = it["day"]
        self.time_box.text, self.title_box.text = it["time"], it["title"]

    def _keep(self):
        self.item.update(day=self.day_box.selected_value, time=self.time_box.text or "", title=self.title_box.text or "")

    @handle("day_box", "change")
    def day_box_change(self, **event_args):
        self._keep()

    @handle("time_box", "change")
    def time_box_change(self, **event_args):
        self._keep()

    @handle("title_box", "change")
    def title_box_change(self, **event_args):
        self._keep()

    @handle("remove_button", "click")
    def remove_button_click(self, **event_args):
        self.parent.raise_event("x-remove", item=self.item)
