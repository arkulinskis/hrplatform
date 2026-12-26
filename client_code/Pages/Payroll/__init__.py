from anvil import *

from ._anvil_designer import PayrollTemplate
from ... import pack, state


class Payroll(PayrollTemplate):
    """#payroll, HR admins: the provider's own columns, a preview with totals, the file (server_code/Payroll.py)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        hr = state.is_hr()
        self.denied_box.visible, self.main_box.visible = not hr, hr
        if not hr:
            return
        d = state.call("payroll_setup")
        if d is None:
            return
        self._d = d
        for b in (self.start_box, self.end_box):
            state.set_control_attr(b, "type", "date")
        state.live(self.warn_line)
        self.start_box.text, self.end_box.text = d["start"], d["end"]
        self.dates_box.items = [("2026-12-31", "iso"), ("31/12/2026", "dmy"), ("12/31/2026", "mdy"), ("20261231", "compact")]
        self.decimal_box.items = [("Point, 7.5", "."), ("Comma, 7,5", ",")]
        self.sep_box.items = [("Comma", "comma"), ("Semicolon", "semicolon"), ("Tab", "tab")]
        self.pack_line.text = "Trying a layout and the preview are free. Saving a layout and downloading its file are in the Planning pack. The standard payroll export on Reports stays free." \
            if d["locked"] else "Included in your Planning pack."
        for name, fn in (("x-changed", self._changed), ("x-move", self._move), ("x-remove", self._remove)):
            self.col_panel.add_event_handler(name, fn)
        self._layouts(d["layouts"], d["layouts"][0]["id"] if d["layouts"] else "")

    def _layouts(self, layouts, pick=""):
        self._d["layouts"] = layouts
        self.layout_box.items = [(x["name"], x["id"]) for x in layouts] + [("New layout", "")]
        self.layout_box.selected_value = pick
        self._open(next((x for x in layouts if x["id"] == pick), self._d["fresh"]))

    def _open(self, lay):
        self._id, self._cols = lay["id"], [dict(c, sources=self._d["sources"]) for c in lay["cols"]]
        self.dates_box.selected_value, self.decimal_box.selected_value, self.sep_box.selected_value = lay["dates"], lay["decimal"], lay["sep"]
        self.head_box.checked, self.hours_box.text, self.name_box.text = lay["head"], "%g" % lay["hours"], lay["name"]
        self.delete_button.visible = bool(lay["id"])
        self.col_panel.items = self._cols
        self._preview()

    def _layout(self):
        return {"id": self._id, "name": self.name_box.text or "", "cols": [{k: c[k] for k in ("head", "source", "fixed")} for c in self._cols], "dates": self.dates_box.selected_value,
                "decimal": self.decimal_box.selected_value, "sep": self.sep_box.selected_value, "head": bool(self.head_box.checked), "hours": self.hours_box.text}

    def _preview(self):
        r = state.call("payroll_preview", self._layout(), self.start_box.text, self.end_box.text)
        if r is None:
            return
        self.table.data = {"head": r["head"], "keys": [("n:" if c["source"] not in ("fixed",) and self._num(c["source"]) else "") + c["source"] for c in self._cols],
                           "rows": [{"cells": x} for x in r["rows"]], "groups": []}
        c = r["control"]
        self.total_panel.items = [{"title": state.plural(c["people"], "person", "people"), "sub": "in the file"}] + [{"title": t["total"], "sub": t["head"]} for t in r["totals"]] + [
            {"title": "%g paid, %g unpaid" % (c["paid_check"], c["unpaid_check"]), "sub": "days off, counted a second time from the requests", "badge": "Matches" if c["ok"] else "Doesn't match",
             "tone": "good" if c["ok"] else "bad"}]
        n = len(r["warnings"]) + r["more"]
        self.warn_line.text = "%s to look at before you send this file" % state.plural(n, "thing") if n else "Nothing to look at first."
        self.warn_panel.items = [{"title": x["name"], "sub": x["text"], "href": "#person/" + x["id"]} for x in r["warnings"][:12]]

    def _num(self, key):
        return key.startswith("type") or key in ("rate", "workdays", "worked", "worked_h", "paid", "paid_h", "unpaid", "unpaid_h")

    def _changed(self, **event_args):
        self._preview()

    def _move(self, item, **event_args):
        i = self._cols.index(item)
        if i:
            self._cols[i - 1], self._cols[i] = self._cols[i], self._cols[i - 1]
            self.col_panel.items = self._cols
            self._preview()

    def _remove(self, item, **event_args):
        self._cols.remove(item)
        self.col_panel.items = self._cols
        self._preview()

    @handle("add_button", "click")
    def add_button_click(self, **event_args):
        self._cols.append({"head": "", "source": "fixed", "fixed": "", "sources": self._d["sources"]})
        self.col_panel.items = self._cols

    @handle("layout_box", "change")
    def layout_box_change(self, **event_args):
        v = self.layout_box.selected_value
        self._open(next((x for x in self._d["layouts"] if x["id"] == v), self._d["fresh"]))

    @handle("start_box", "change")
    def start_box_change(self, **event_args):
        self._preview()

    @handle("end_box", "change")
    def end_box_change(self, **event_args):
        self._preview()

    @handle("dates_box", "change")
    def dates_box_change(self, **event_args):
        self._preview()

    @handle("decimal_box", "change")
    def decimal_box_change(self, **event_args):
        self._preview()

    @handle("hours_box", "change")
    def hours_box_change(self, **event_args):
        self._preview()

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        r = pack.call("payroll_save", self._layout())
        if r:
            state.toast("Layout saved", "ok")
            self._layouts(r["layouts"], r["id"])

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        if confirm("Only the layout goes. No records change.", title="Delete this layout?", buttons=[("Cancel", False), ("Delete", True)], role="app-dialog"):
            r = state.call("payroll_delete", self._id)
            if r:
                self._layouts(r["layouts"], r["layouts"][0]["id"] if r["layouts"] else "")

    @handle("file_button", "click")
    def file_button_click(self, **event_args):
        r = pack.call("payroll_file", self._layout(), self.start_box.text, self.end_box.text)
        if r:
            state.download_text(r["csv"], r["name"], "text/csv")
            state.toast("Downloaded %s" % state.plural(r["count"], "person", "people"), "ok")
