from anvil import *

from ._anvil_designer import FirstWeekTemplate
from ... import router, state
import anvil.server


class FirstWeek(FirstWeekTemplate):
    """#firstweek: my own first week. #firstweek/<person>: HR or a manager above writes it and shares the private link
    (server_code/FirstWeek.py)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self._id = args[0] if args else None
        self._plan: list = []
        state.set_control_attr(self.until_box, "type", "date")
        state.heading(self.title, 1)
        self.plan_panel.add_event_handler("x-remove", self._remove)
        r = anvil.server.call("first_week", self._id)
        ok, edit = bool(r.get("ok")), bool(r.get("may_edit"))
        self.own_part.visible, self.edit_part.visible, self.missing_part.visible = ok and not edit, ok and edit, not ok
        if not ok:
            self.missing_text.text = r.get("error") or ""
            return
        if not edit:
            self.own_panel.items = [dict(r["page"], top=True)]
            return
        self._id = r["person_id"]
        d = r["data"]
        self.title.text = "%s's first week" % r["person"]
        self.back_text.text = r["person"]
        state.set_attr(self.back, "href", router.href("person", self._id))
        for box, key in ((self.hello_box, "hello"), (self.where_box, "where"), (self.bring_box, "bring"), (self.ask_box, "ask")):
            box.text = d[key]
        self._plan = [dict(x) for x in d["plan"]]
        self.plan_panel.items = self._plan
        self._people = [{"id": p["id"], "label": "%s%s" % (p["name"], ", " + p["title"] if p["title"] else ""), "on": p["id"] in d["people"]} for p in r["all_people"]]
        self._docs = [{"id": p["id"], "label": p["title"], "on": p["id"] in d["docs"]} for p in r["all_docs"]]
        self.people_panel.items, self.docs_panel.items, self.no_docs.visible = self._people, self._docs, not self._docs
        self.until_box.text = r["until"]
        state.set_control_attr(self.until_box, "max", r["last"])
        self._saved, self._opened = r["exists"], r["opened"]
        self.preview_panel.items = [r["page"]]
        self._link(r["key"])

    def _link(self, key):
        self._key = key
        self.link_label.visible = self.copy_button.visible = self.off_button.visible = bool(key)
        self.link_label.text = state.app_url("welcome", key) if key else ""
        self.make_button.text = "Replace it" if key else "Make the link"
        self.make_button.role = ["btn", "btn-ghost"] if key else ["btn", "btn-primary", "ic-link"]
        self.make_button.enabled = self._saved
        self.link_line.text = "Save the page first." if not self._saved else "Not shared yet." if not key else \
            "First opened on %s." % state.fmt_date(self._opened) if self._opened else "Not opened yet."

    def _remove(self, item, **event_args):
        self._plan.remove(item)
        self.plan_panel.items = self._plan

    @handle("line_button", "click")
    def line_button_click(self, **event_args):
        self._plan.append({"day": self._plan[-1]["day"] if self._plan else 1, "time": "", "title": ""})
        self.plan_panel.items = self._plan

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        r = state.call("save_first_week", self._id, {
            "hello": self.hello_box.text, "where": self.where_box.text, "bring": self.bring_box.text, "ask": self.ask_box.text, "plan": self._plan,
            "people": [p["id"] for p in self._people if p["on"]], "docs": [p["id"] for p in self._docs if p["on"]]}, self.until_box.text or None)
        if r:
            self._saved = True
            self.until_box.text = r["until"]
            self.preview_panel.items = [r["page"]]
            self._link(self._key)
            state.toast("Saved", "ok")

    @handle("make_button", "click")
    def make_button_click(self, **event_args):
        if self._key and not confirm("The old link stops working at once.", title="Replace the link?", buttons=[("Keep it", False), ("Replace it", True)], role="app-dialog"):
            return
        r = state.call("first_week_link", self._id, "create")
        if r:
            self._opened = None
            self._link(r["key"])

    @handle("off_button", "click")
    def off_button_click(self, **event_args):
        if state.call("first_week_link", self._id, "off"):
            self._link(None)

    @handle("copy_button", "click")
    def copy_button_click(self, **event_args):
        state.copy(self.link_label.text, "Link copied")
