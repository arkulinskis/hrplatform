from anvil import *

from ._anvil_designer import OrgRowTemplate
from ... import state


class OrgRow(OrgRowTemplate):
    """Someone in the list beside the company model. Name: x-pick(emp_id); "Team of 5": x-open(emp_id)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        self.open_button.visible = bool(it.get("below"))
        self.open_button.text = "Team of %d" % (it.get("below") or 0)
        state.set_control_attr(self.open_button, "aria-label", "Open %s's team of %d" % (it.get("name"), it.get("below") or 0))
        self.row.classes["on"] = bool(it.get("on"))
        state.set_attr(self.pick, "data-key", it.get("id"))
        state.set_attr(self.pick, "aria-pressed", "true" if it.get("on") else "false")

    def pick_click(self, event):
        self.parent.raise_event("x-pick", emp_id=self.item["id"])

    @handle("open_button", "click")
    def open_button_click(self, **event_args):
        self.parent.raise_event("x-open", emp_id=self.item["id"])
