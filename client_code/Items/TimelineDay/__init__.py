from anvil import *

from ._anvil_designer import TimelineDayTemplate
from ... import state


class TimelineDay(TimelineDayTemplate):
    """What took effect on one day: {date, lines, last, cancel?}. A change still waiting (HR only) can be
    taken back: x-cancel(item_id)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.when.text = state.fmt_date(self.item["date"]) + (" (waiting, only HR sees this)" if self.item.get("cancel") else "")
        self.cancel_button.visible = bool(self.item.get("cancel"))
        self.text.text = "\n".join(self.item["lines"])
        self.row.classes["last"] = bool(self.item.get("last"))
        self.row.classes["ahead"] = self.item["date"] > state.today_iso()

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.parent.raise_event("x-cancel", item_id=self.item["cancel"])
