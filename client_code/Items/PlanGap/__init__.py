from anvil import *

from ._anvil_designer import PlanGapTemplate


class PlanGap(PlanGapTemplate):
    """Something to look at in the draft: {text, new}. "new" = it isn't so today."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.row.classes["new"] = bool(self.item.get("new"))
