from anvil import *

from ._anvil_designer import FieldChipTemplate
from ... import state


class FieldChip(FieldChipTemplate):
    """A report column you switch on and off: {key, label, on}. Raises x-field(key, on) on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self._draw()

    def _draw(self):
        on = bool(self.item.get("on"))
        self.chip.classes["on"] = on
        state.set_attr(self.chip, "aria-pressed", "true" if on else "false")

    def chip_click(self, event):
        self.item["on"] = not self.item.get("on")
        self._draw()
        self.parent.raise_event("x-field", key=self.item["key"], on=self.item["on"])
