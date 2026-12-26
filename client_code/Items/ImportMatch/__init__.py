from anvil import *

from ._anvil_designer import ImportMatchTemplate
from ... import state


class ImportMatch(ImportMatchTemplate):
    """One row of a time off import (LeaveImport.leave_import_check). When the person isn't certain, a list to choose from;
    choosing raises x-pick(key, value) on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        self.title.text = "%s%s" % (it["name"] or "(no name)", " is " + it["person"] if it["person"] and it["person"] != it["name"] else "")
        self.sub.text = " · ".join(x for x in ("Row %d" % it["line"], it["type"], it["text"]) if x)
        self.notes.text, self.notes.visible = it["notes"], bool(it["notes"])
        ask = it["how"] not in ("email", "name")
        self.pick.visible = ask
        if ask:
            near = it["near"]
            names = {p["id"]: p["name"] for p in it["people"]}
            self.person_box.items = [("Choose the person", "")] + [(names[i] + " (looks similar)", i) for i in near if i in names] + [
                ("Skip this row", "skip")] + [(p["name"], p["id"]) for p in it["people"] if p["id"] not in near]
            self.person_box.selected_value = "skip" if it["skip"] else it["person_id"] or ""
            state.set_control_attr(self.person_box, "aria-label", "Who is %s" % it["name"])
        self.badge.text = "Skipped" if it["skip"] else "Ready" if it["ok"] else it["issues"][:1].upper() + it["issues"][1:]
        self.badge.role = ["badge"] + ([] if it["skip"] else ["badge-good"] if it["ok"] else ["badge-bad"])

    @handle("person_box", "change")
    def person_box_change(self, **event_args):
        self.parent.raise_event("x-pick", key=self.item["key"], value=self.person_box.selected_value)
