from anvil import *

from ._anvil_designer import ThreadLineTemplate


class ThreadLine(ThreadLineTemplate):
    """One message of a suggestion thread: {who, text, hr}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.who.text, self.said.text = self.item["who"], self.item["text"]
        self.row.classes["hr"] = bool(self.item.get("hr"))
