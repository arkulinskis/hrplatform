from anvil import *

from ._anvil_designer import TickRowTemplate


class TickRow(TickRowTemplate):
    """A tick box in a list: {label, on}. The item's own "on" follows the box; the panel gets x-tick(item)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.box.text, self.box.checked = self.item["label"], bool(self.item.get("on"))

    @handle("box", "change")
    def box_change(self, **event_args):
        self.item["on"] = bool(self.box.checked)
        self.parent.raise_event("x-tick", item=self.item)
