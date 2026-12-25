from anvil import *

from ._anvil_designer import FieldInputTemplate
from ... import state


class FieldInput(FieldInputTemplate):
    """An input for one own field; pair() gives (field id, what to send) ("" = empty)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        pick = it["type"] in ("choice", "yesno")
        self.box.visible, self.drop.visible = not pick, pick
        if pick:
            self.drop.items = [("Not set", "")] + ([("Yes", "yes"), ("No", "no")] if it["type"] == "yesno"
                                                   else [(c, c) for c in it["choices"]])
            v = it.get("text") or ""
            self.drop.selected_value = v.lower() if it["type"] == "yesno" else v
        else:
            self.box.text = it.get("text") or ""
            if it["type"] == "date":
                state.set_control_attr(self.box, "type", "date")
            elif it["type"] == "number":
                state.set_control_attr(self.box, "inputmode", "decimal")

    def pair(self):
        return self.item["id"], (self.drop.selected_value if self.drop.visible else self.box.text) or ""
