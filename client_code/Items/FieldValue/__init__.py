from anvil import *

from ._anvil_designer import FieldValueTemplate
from ... import state


class FieldValue(FieldValueTemplate):
    """One of the company's own fields on a profile: {label, type, text, who} (who: only filled in for HR)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        text = it.get("text") or ""
        self.value.text = (state.fmt_date(text) if it.get("type") == "date" else text) if text else "Not set"
        self.who.text = it.get("who") or ""
        self.who.visible = bool(it.get("who"))
