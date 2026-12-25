from anvil import *

from ._anvil_designer import FieldRowTemplate
from ... import state

TYPE_NAMES = {"text": "Text", "number": "Number", "date": "Date", "choice": "Choice", "yesno": "Yes or no"}


class FieldRow(FieldRowTemplate):
    """One of the company's own fields in Settings. x-edit(item), x-delete(item)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        kind = TYPE_NAMES.get(it["type"], "Text")
        if it["type"] == "choice":
            kind += " (%s)" % ", ".join(it["choices"])
        self.sub.text = " · ".join([kind, "seen by " + it["who"], "filled in for %d" % it["used"]])
        for b, verb in ((self.edit_button, "Edit"), (self.delete_button, "Delete")):
            state.set_control_attr(b, "aria-label", "%s %s" % (verb, it["label"]))

    @handle("edit_button", "click")
    def edit_button_click(self, **event_args):
        self.parent.raise_event("x-edit", item=self.item)

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        self.parent.raise_event("x-delete", item=self.item)
