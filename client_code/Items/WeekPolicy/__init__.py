from anvil import *

from ._anvil_designer import WeekPolicyTemplate


class WeekPolicy(WeekPolicyTemplate):
    """A policy to read before the first day: {title, body}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.title.text, self.body.text = self.item["title"], self.item["body"] or "(no text yet)"
