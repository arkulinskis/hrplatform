from anvil import *

from ._anvil_designer import PlansTemplate
from ... import pack, router, state


class Plans(PlansTemplate):
    """#plans (HR admins): your re-org drafts and the ones shared with HR."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        hr = state.is_hr()
        self.no_access.visible, self.main.visible = not hr, hr
        state.set_control_attr(self.name_box, "aria-label", "Name of the new draft")
        if hr:
            r = state.call("list_plans")
            rows = r["plans"] if r else []
            self.plans_panel.items = rows
            self.none.visible = not rows

    @handle("name_box", "pressed_enter")
    @handle("new_button", "click")
    def new_button_click(self, **event_args):
        self.new_button.enabled = False
        try:
            r = pack.call("new_plan", self.name_box.text or "")
        finally:
            self.new_button.enabled = True
        if r:
            router.go("plan", r["id"])
