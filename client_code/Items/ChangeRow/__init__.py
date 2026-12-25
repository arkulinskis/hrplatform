from anvil import *

from ._anvil_designer import ChangeRowTemplate
from ... import router, state


class ChangeRow(ChangeRowTemplate):
    """One person in "What changed": {id, name, date, text}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        state.set_attr(self.row, "href", router.href("person", self.item.get("id")))
        if self.item.get("date"):
            self.text.text = " · ".join(x for x in (state.fmt_date(self.item["date"]), self.item.get("text")) if x)
