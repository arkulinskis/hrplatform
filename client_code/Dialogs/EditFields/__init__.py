import anvil.server
from anvil import *

from ._anvil_designer import EditFieldsTemplate
from ... import state


class EditFields(EditFieldsTemplate):
    """HR fills in the company's own fields for one person. Closes with True when saved."""

    def __init__(self, person=None, **properties):
        self._p: dict = dict(person or {})
        super().__init__(**properties)
        self.heading.text = "More about %s" % self._p.get("name", "")
        self.panel.items = self._p.get("custom") or []
        state.set_control_attr(self.day_box, "type", "date")
        state.set_control_attr(self.day_box, "max", state.today_iso())
        self.day_box.text = state.today_iso()

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        data = dict(getattr(row, "pair")() for row in self.panel.get_components())
        self.save_button.enabled = False
        try:
            r = anvil.server.call("save_custom", self._p.get("id"), data, self.day_box.text or None)
        finally:
            self.save_button.enabled = True
        if not r.get("ok"):
            self.message.text, self.message.visible = r.get("error") or "That didn't work.", True
            return
        self.raise_event("x-close-alert", value=True)
