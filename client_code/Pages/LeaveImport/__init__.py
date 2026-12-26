from anvil import *

from ._anvil_designer import LeaveImportTemplate
from ... import state

SHOWN = 80


class LeaveImport(LeaveImportTemplate):
    """#leaveimport, HR admins: choose or paste, check every row, import, take back (server_code/LeaveImport.py)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        hr = state.is_hr()
        self.denied_box.visible, self.main_box.visible = not hr, hr
        self._text, self._people = "", {}
        self.result_part.visible = False
        if not hr:
            return
        self.inc_box.checked = True
        state.live(self.sum_line)
        for p in (self.bad_panel, self.good_panel):
            p.add_event_handler("x-pick", self._pick)
        self.past_panel.add_event_handler("x-act", self._undo)
        r = state.call("leave_imports")
        self._past(r["imports"] if r else [])

    def _past(self, rows):
        self.past_panel.items = [{"title": x["what"], "sub": "%s by %s" % (state.fmt_date(x["when"]), x["by"]), "id": x["id"],
                                  "badge": "Taken back" if x["status"] != "in" else "", "acts": [("undo", "Take it back")] if x["status"] == "in" else []} for x in rows]
        self.no_past.visible = not rows

    def _options(self):
        return {"order": self.order_box.selected_value or "", "type_id": self.type_box.selected_value or "", "included": bool(self.inc_box.checked), "people": self._people}

    def _check(self, media=None):
        r = state.call("leave_import_check", media, self._text, self._options())
        if r is None:
            return
        self._text = r["text"]
        self.result_part.visible = True
        dates = r["mode"] == "dates"
        self.sum_line.text = "%s read as %s: %d ready, %d need you. Columns used: %s.%s" % (
            state.plural(len(r["rows"]), "row"), "dates off" if dates else "balances", r["good"], len([x for x in r["rows"] if not x["ok"] and not x["skip"]]),
            ", ".join(r["columns"]), " Left out: %s." % ", ".join(r["ignored"]) if r["ignored"] else "")
        self.order_part.visible, self.inc_part.visible = dates, not dates
        keep = self.order_box.selected_value
        self.order_box.items = ([] if r["ready"] and not keep else [("Choose", "")]) + [("day first: 3 April", "dmy"), ("month first: March 4", "mdy")]
        self.order_box.selected_value = keep or (r["use"] if r["ready"] else "")
        self.order_note.visible = dates and not r["ready"]
        self.order_note.text = "This file has dates like 03/04 that can be read two ways. Choose which one is right." if r["order"] == "unsure" else \
            "Some dates in this file only work day first, others only month first. Choose one, and correct the rows that then fail."
        self.type_box.items = [(t["name"], t["id"]) for t in r["types"]]
        self.type_box.selected_value = r["type_id"]
        rows = [dict(x, people=r["people"]) for x in r["rows"]]
        bad, good = [x for x in rows if not x["ok"]], [x for x in rows if x["ok"]]
        self.bad_panel.items, self.good_panel.items = bad[:SHOWN], good[:SHOWN]
        self.bad_part.visible, self.good_part.visible = bool(bad), bool(good)
        hidden = max(0, len(bad) - SHOWN) + max(0, len(good) - SHOWN)
        self.more_line.text, self.more_line.visible = "%d more rows are not shown, and are imported when ready." % hidden, hidden > 0
        self.apply_button.enabled = r["good"] > 0 and r["ready"]
        self.apply_button.text = "Import %s" % state.plural(r["good"], "row")

    @handle("file_box", "change")
    def file_box_change(self, file, **event_args):
        if file is not None:
            self._people, self._text = {}, ""
            self.order_box.selected_value = None
            self._check(file)
            self.file_box.clear()

    @handle("check_button", "click")
    def check_button_click(self, **event_args):
        self._people, self._text = {}, self.text_box.text or ""
        self.order_box.selected_value = None
        self._check()

    @handle("order_box", "change")
    def order_box_change(self, **event_args):
        self._check()

    @handle("type_box", "change")
    def type_box_change(self, **event_args):
        self._check()

    @handle("inc_box", "change")
    def inc_box_change(self, **event_args):
        self._check()

    def _pick(self, key, value, **event_args):
        self._people = {**self._people, key: value}
        self._check()

    @handle("apply_button", "click")
    def apply_button_click(self, **event_args):
        self.apply_button.enabled = False
        r = state.call("leave_import_apply", self._text, self._options())
        if r is None:
            self.apply_button.enabled = True
            return
        self.result_part.visible, self.text_box.text = False, ""
        self._past(r["imports"])
        state.toast("Imported %s.%s" % (state.plural(r["done"], "row"), " %d left out." % r["skipped"] if r["skipped"] else ""), "ok")

    def _undo(self, key, item, **event_args):
        if confirm("Every correction and every day off this import added is removed. Other changes stay.", title="Take back %s?" % item["title"],
                   buttons=[("Keep it", False), ("Take it back", True)], role="app-dialog"):
            r = state.call("leave_import_undo", item["id"])
            if r:
                self._past(r["imports"])
                state.toast("Taken back: %s removed" % state.plural(r["removed"], "entry", "entries"), "ok")
