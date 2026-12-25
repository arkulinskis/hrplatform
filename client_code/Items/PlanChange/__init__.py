from anvil import *

from ._anvil_designer import PlanChangeTemplate
from ... import state


class PlanChange(PlanChangeTemplate):
    """A move or a new position in the draft: {id, name, text, open, can}. x-pick(emp_id), x-undo(item_id)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.undo_button.visible = bool(self.item.get("can"))
        state.set_control_attr(self.undo_button, "aria-label", "Take %s out of the draft" % self.item.get("name"))

    def pick_click(self, event):
        if not self.item.get("open"):
            self.parent.raise_event("x-pick", emp_id=self.item["id"])

    @handle("undo_button", "click")
    def undo_button_click(self, **event_args):
        self.parent.raise_event("x-undo", item_id=self.item["id"])
