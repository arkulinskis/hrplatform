from anvil import *

from ._anvil_designer import PlanRowTemplate
from ... import router, state


class PlanRow(PlanRowTemplate):
    """One re-org draft in the list (list_plans)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        p = self.item
        state.set_attr(self.row, "href", router.href("plan", p["id"]))
        bits = [state.plural(p["moves"], "move"), state.plural(p["roles"], "new position") if p["roles"] else "",
                "shared with HR" if p["shared"] and p["own"] else "" if p["own"] else "by %s" % p["by"],
                "changed %s" % state.ago(p["updated"]), "an example to try" if p["sample"] else ""]
        self.text.text = " · ".join(b for b in bits if b)
        done, planned = p["status"] == "applied", p["status"] == "scheduled"
        self.tag.text = "Done %s" % state.fmt_date(p["apply_on"]) if done else \
            "Planned for %s" % state.fmt_date(p["apply_on"]) if planned else "Draft"
        self.tag.role = ["badge"] + (["badge-good"] if done else ["badge-brand"] if planned else [])
