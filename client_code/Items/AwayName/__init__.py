from anvil import *

from ._anvil_designer import AwayNameTemplate
from ... import state


class AwayName(AwayNameTemplate):
    """Someone away today on the wall screen: {name, text, back}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        self.name.text = it["name"]
        self.text.text = "back %s" % state.weekday_date(it["back"]) if it.get("back") else it["text"]
