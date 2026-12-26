from anvil import *

from ._anvil_designer import DatesTemplate
from ... import router, state
import datetime


class Dates(DatesTemplate):
    """#dates, HR and managers (server_code/Reminders.py)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        ok = state.is_hr() or state.is_manager()
        self.denied_box.visible, self.main_box.visible = not ok, ok
        self._edit, self._renew = None, None
        if not ok:
            return
        state.set_control_attr(self.due_box, "type", "date")
        state.heading(self.form_title, 2)
        for p in (self.open_panel, self.fresh_panel):
            p.add_event_handler("x-act", self._act)
        self._load()

    def _load(self):
        d = state.call("dates_overview")
        if d is None:
            self.main_box.visible = False
            return
        self.open_panel.items = [{"id": x["id"], "x": x, "title": "%s: %s" % (x["person"], x["label"]), "href": router.href("person", x["person_id"]),
                                  "sub": "%s, %s" % (state.fmt_date(x["due"]), self._in(x["in"])), "badge": "Past" if x["in"] < 0 else "Soon" if x["soon"] else "",
                                  "tone": "bad" if x["in"] < 0 else "warn", "acts": [("done", "Done")] + ([] if x["kind"] == "probation" else [("renew", "Renewed")]) + [("edit", "Change")]}
                                 for x in d["open"]]
        self.no_open.visible = not d["open"]
        self.fresh_panel.items = [{"id": p["id"], "title": p["name"], "sub": "Start date %s" % state.fmt_date(p["start"]), "start": p["start"], "acts": [("add", "Add the date")]} for p in d["fresh"]]
        self.fresh_part.visible = bool(d["fresh"])
        self.done_panel.items = [{"title": "%s: %s" % (x["person"], x["label"]), "sub": "%s, ticked off by %s" % (state.fmt_date(x["due"]), x["done_by"])} for x in d["done"]]
        self.done_part.visible = bool(d["done"])
        self.person_box.items = [("Choose a person", "")] + [(p["name"], p["id"]) for p in d["people"]]
        self.kind_box.items = [(k["label"], k["key"]) for k in d["kinds"]]
        self.warn_box.items = [("%d days before" % n, n) for n in d["warn"]]
        self._form()
        self._feed(d["feed"], d["own"])

    def _in(self, n):
        return "today" if n == 0 else "in %s" % state.plural(n, "day") if n > 0 else "%s ago" % state.plural(-n, "day")

    def _form(self, person="", kind="probation", label="", due="", warn=30, edit=None, renew=None):
        self._edit, self._renew = edit, renew
        self.person_box.selected_value, self.kind_box.selected_value = person, kind
        self.label_box.text, self.due_box.text, self.warn_box.selected_value = label, due, warn
        for b in (self.person_box, self.kind_box, self.label_box, self.warn_box):
            b.enabled = renew is None
        self.form_title.text = "The new date" if renew else "Change the date" if edit else "Add a date"
        self.save_button.text = "Keep watching" if renew else "Save" if edit else "Add the date"
        self.cancel_button.visible = bool(edit or renew)

    def _act(self, key, item, **event_args):
        if key == "add":
            y, m, d = [int(x) for x in item["start"].split("-")]
            self._form(item["id"], due=(datetime.date(y, m, d) + datetime.timedelta(days=90)).isoformat())
            return state.focus(self.due_box)
        x = item["x"]
        if key == "done":
            if state.call("finish_date", x["id"]):
                state.toast("Ticked off", "ok")
                self._load()
            return
        own = "" if x["label"] == x["kind_label"] else x["label"]
        self._form(x["person_id"], x["kind"], own, "" if key == "renew" else x["due"], x["warn"], x["id"] if key == "edit" else None, x["id"] if key == "renew" else None)
        state.focus(self.due_box)

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self._form()

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        if self._renew:
            r = state.call("finish_date", self._renew, self.due_box.text or "missing")
        else:
            r = state.call("save_date", self._edit, self.person_box.selected_value, self.kind_box.selected_value, self.label_box.text or "", self.due_box.text, self.warn_box.selected_value)
        if r:
            state.toast("Saved", "ok")
            self._load()

    def _feed(self, url, own=True):
        self.feed_part.visible, self.feed_make.visible = bool(url), own and not url
        self.feed_label.text = url or ""

    def _link(self, action):
        r = state.call("dates_link", action)
        if r:
            self._feed(r["feed"])

    @handle("feed_make", "click")
    def feed_make_click(self, **event_args):
        self._link("create")

    @handle("feed_new", "click")
    def feed_new_click(self, **event_args):
        self._link("create")
        state.toast("The old address has stopped", "ok")

    @handle("feed_off", "click")
    def feed_off_click(self, **event_args):
        self._link("off")

    @handle("feed_copy", "click")
    def feed_copy_click(self, **event_args):
        state.copy(self.feed_label.text, "Address copied")
