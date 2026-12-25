import anvil.server
from anvil import *

from ._anvil_designer import FieldEditTemplate

TYPES = [("Text", "text"), ("Number", "number"), ("Date", "date"), ("One of a few choices", "choice"), ("Yes or no", "yesno")]
# name, type, choices, seen by the person, seen by managers
IDEAS = [("Probation ends", "date", "", True, True), ("T-shirt size", "choice", "XS, S, M, L, XL, XXL", True, True),
         ("Cost centre", "text", "", False, True), ("First aider", "yesno", "", True, True),
         ("Languages spoken", "text", "", True, True), ("Contract hours a week", "number", "", True, True)]


class FieldEdit(FieldEditTemplate):
    """Add or change one of the company's own fields. Closes with the new list of fields, or None."""

    def __init__(self, field=None, **properties):
        self._f: dict = dict(field or {})
        super().__init__(**properties)
        f = self._f
        self.heading.text = "Edit %s" % f["label"] if f else "Add a field"
        self.type_drop.items = TYPES
        self.idea_part.visible = not f
        self.idea_drop.items = [("Choose...", None)] + [(i[0], i) for i in IDEAS]
        self._fill(f.get("label", ""), f.get("type", "text"), ", ".join(f.get("choices") or []),
                   "person" in f.get("see", ["person", "manager"]), "manager" in f.get("see", ["person", "manager"]))

    def _fill(self, label, kind, choices, person, manager):
        self.label_box.text, self.type_drop.selected_value, self.choice_box.text = label, kind, choices
        self.person_box.checked, self.manager_box.checked = person, manager
        self.choice_part.visible = kind == "choice"

    @handle("idea_drop", "change")
    def idea_drop_change(self, **event_args):
        if self.idea_drop.selected_value:
            self._fill(*self.idea_drop.selected_value)

    @handle("type_drop", "change")
    def type_drop_change(self, **event_args):
        self.choice_part.visible = self.type_drop.selected_value == "choice"

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        see = (["person"] if self.person_box.checked else []) + (["manager"] if self.manager_box.checked else [])
        self.save_button.enabled = False
        try:
            r = anvil.server.call("save_field", self._f.get("id"), {"label": self.label_box.text or "", "type": self.type_drop.selected_value,
                                                                  "choices": self.choice_box.text or "", "see": see})
        finally:
            self.save_button.enabled = True
        if not r.get("ok"):
            self.message.text, self.message.visible = r.get("error") or "That didn't work.", True
            return
        self.raise_event("x-close-alert", value=r["fields"])
