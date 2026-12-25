import datetime

import anvil.server
from anvil import *

from ._anvil_designer import AdjustBalanceTemplate


class AdjustBalance(AdjustBalanceTemplate):
    """HR adds or takes away days from one balance, with a reason. Closes with True when saved."""

    def __init__(self, person=None, **properties):
        self._p: dict = dict(person or {})
        super().__init__(**properties)
        self.intro.text = "%s sees the correction and your reason in their history." % self._p.get("first", "The person")
        self.type_drop.items = [(b["name"], b["type_id"]) for b in self._p.get("balances", []) if not b["unlimited"]]
        y = datetime.date.today().year
        self.year_drop.items = [(str(n), n) for n in (y, y - 1, y + 1)]
        self.year_drop.selected_value = y

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        self.save_button.enabled = False
        try:
            r = anvil.server.call("adjust_balance", self._p.get("id"), self.type_drop.selected_value, self.days_box.text,
                                  self.reason_box.text, self.year_drop.selected_value)
        finally:
            self.save_button.enabled = True
        if not r.get("ok"):
            self.message.text, self.message.visible = r.get("error") or "That didn't work.", True
            return
        self.raise_event("x-close-alert", value=True)
