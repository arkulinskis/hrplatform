from anvil import *

from ._anvil_designer import RuleRowTemplate
from ... import state


class RuleRow(RuleRowTemplate):
    """One rule and its official page: {title, text, url, source}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        self.title.text, self.text.text, self.source.text = it["title"], it["text"], it["source"]
        state.set_attr(self.link, "href", it["url"])
