from anvil import *

from ._anvil_designer import PayColTemplate


class PayCol(PayColTemplate):
    """One column of a payroll layout: {head, source, fixed, sources}. Keeps the item up to date; the panel gets x-changed(),
    x-move(item) and x-remove(item)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        self.head_box.text, self.fixed_box.text = it["head"], it["fixed"]
        self.source_box.items = [(s["label"], s["key"]) for s in it["sources"]]
        self.source_box.selected_value = it["source"]
        self.fixed_part.visible = it["source"] == "fixed"

    def _keep(self):
        self.item.update(head=self.head_box.text or "", source=self.source_box.selected_value, fixed=self.fixed_box.text or "")
        self.fixed_part.visible = self.item["source"] == "fixed"
        self.parent.raise_event("x-changed")

    @handle("head_box", "change")
    def head_box_change(self, **event_args):
        self._keep()

    @handle("fixed_box", "change")
    def fixed_box_change(self, **event_args):
        self._keep()

    @handle("source_box", "change")
    def source_box_change(self, **event_args):
        self._keep()

    @handle("up_button", "click")
    def up_button_click(self, **event_args):
        self.parent.raise_event("x-move", item=self.item)

    @handle("remove_button", "click")
    def remove_button_click(self, **event_args):
        self.parent.raise_event("x-remove", item=self.item)
