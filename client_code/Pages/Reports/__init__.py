import datetime

from anvil import *

from ._anvil_designer import ReportsTemplate
from ... import pack, state


def _top(rows):
    return max(rows, key=lambda r: r["value"]) if rows else None


def _total(rows):
    return sum(r["value"] or 0 for r in rows)


def _num(n):
    return ("%g" % n) if isinstance(n, float) else str(n)


def takeaways(d):
    """One plain-language line per chart (pure Python, so it is easy to test and tweak)."""
    out = {}
    trend = d.get("trend") or []
    if len(trend) >= 2:
        a, b = trend[0]["value"], trend[-1]["value"]
        if b > a:
            out["trend"] = "Up from %d to %d people over the last 12 months." % (a, b)
        elif b < a:
            out["trend"] = "Down from %d to %d people over the last 12 months." % (a, b)
        else:
            out["trend"] = "Steady at %d people over the last 12 months." % b
    else:
        out["trend"] = "Not enough history yet."
    hires, leavers = d.get("new_hires_12m") or 0, d.get("leavers") or 0
    if hires or leavers:
        net = hires - leavers
        out["flow"] = "%s joined and %s left in the last 12 months (net %s%d)." % (
            state.plural(hires, "person", "people"), state.plural(leavers, "person", "people"),
            "+" if net > 0 else "", net)
    else:
        out["flow"] = "Nobody joined or left in the last 12 months."
    head = d.get("headcount") or 0
    dept = _top(d.get("by_department") or [])
    out["dept"] = ("%s is the biggest team (%s)." % (dept["label"], state.plural(dept["value"], "person", "people"))
                   if dept else "No departments yet.")
    loc = _top(d.get("by_location") or [])
    if loc and len(d.get("by_location") or []) == 1:
        out["loc"] = "Everyone works in %s." % loc["label"]
    elif loc:
        where = "remotely" if loc["label"].lower() == "remote" else "in " + loc["label"]
        if loc["value"] * 2 > head:
            out["loc"] = "Most people work %s (%d of %d)." % (where, loc["value"], head)
        else:
            out["loc"] = "The biggest group works %s (%d of %d)." % (where, loc["value"], head)
    else:
        out["loc"] = "No locations yet."
    typ = _top(d.get("by_type") or [])
    out["type"] = ("%d of %d people are %s." % (typ["value"], head, typ["label"].lower()) if typ
                   else "No employment types yet.")
    ten = _top([t for t in (d.get("tenure") or []) if t["value"]])
    if ten:
        out["tenure"] = ("Most people have been here less than a year (%d)." % ten["value"] if ten["label"] == "< 1 year"
                         else "The biggest group has been here %s (%d people)." % (ten["label"], ten["value"]))
    else:
        out["tenure"] = "No start dates yet."
    off = d.get("time_off") or []
    if off:
        out["timeoff"] = "%s is the most used: %s d of %s d taken so far this year." % (
            off[0]["label"], _num(off[0]["value"]), _num(_total(off)))
    else:
        out["timeoff"] = "No approved time off this year yet."
    funnel = d.get("funnel") or []
    total = _total(funnel)
    if total:
        late = [f for f in funnel if f["label"] in ("Offer", "Hired")]
        out["funnel"] = "%s in the pipeline; %d at offer or hired." % (
            state.plural(total, "candidate"), _total(late))
    else:
        out["funnel"] = "No candidates yet. Open a job to start hiring."
    pulse = d.get("pulse") or []
    if pulse:
        last = pulse[-1]
        sign = "+" if last["value"] > 0 else ""
        line = "Latest eNPS is %s%d (from %d answers)" % (sign, last["value"], last["n"])
        if len(pulse) >= 2:
            diff = last["value"] - pulse[-2]["value"]
            line += ", %s %d since the one before." % ("up" if diff >= 0 else "down", abs(diff)) if diff else \
                ", the same as the one before."
        else:
            line += "."
        out["enps"] = line
    else:
        out["enps"] = "Shows after a pulse survey gets at least 3 answers."
    return out


class Reports(ReportsTemplate):
    """#reports (HR only): a report builder for any columns on any day (past days: the pack), what changed between two
    days (the pack), headline numbers, nine charts each with a one-line takeaway, and CSV exports
    (people list with or without pay, payroll for any period)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        hr = state.is_hr()
        self.denied_box.visible = not hr
        self.main_box.visible = hr
        for box in (self.start_box, self.end_box):
            state.set_control_attr(box, "type", "date")
        today = datetime.date.today()
        first = today.replace(day=1)
        last = (first.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
        self.start_box.text, self.end_box.text = first.isoformat(), last.isoformat()
        self._diffed: tuple = ()
        self._fields, self._group, self._filters = ["title", "department", "manager", "start_date"], "", {}
        self.diff_part.visible = False
        if hr:
            self._load()
            self._builder(today)

    # ---- the report builder
    def _builder(self, today):
        o = state.call("report_options")
        if o is None:
            return
        self._o = o
        for box in (self.day_box, self.a_box, self.b_box):
            state.set_control_attr(box, "type", "date")
            state.set_control_attr(box, "max", o["today"])
        state.live(self.count_text)
        state.live(self.diff_line)
        self._day = self.day_box.text = self.b_box.text = o["today"]
        self.a_box.text = (today.replace(month=1, day=1) - datetime.timedelta(days=1)).isoformat()
        self.field_panel.add_event_handler("x-field", self._field)
        for key, box, label in (("department", self.f_dept, "All teams"), ("location", self.f_loc, "All locations"),
                                ("employment_type", self.f_type, "All types")):
            box.items = [(label, "")] + [(v, v) for v in o["filters"][key]]
        self.group_box.items = [("Nothing", "")] + [(g["label"], g["key"]) for g in o["groups"]]
        self._show_saved(o["saved"])
        self._show_spec()
        self._run()

    def _spec(self):
        return {"fields": self._fields, "group": self._group, "filters": self._filters}

    def _show_spec(self):
        on = self._fields
        self.field_panel.items = [dict(f, on=f["key"] in on) for f in self._o["fields"] if f["key"] != "name"]
        f = self._filters
        for key, box in (("department", self.f_dept), ("location", self.f_loc), ("employment_type", self.f_type)):
            box.selected_value = f.get(key) if f.get(key) in self._o["filters"][key] else ""
        self.group_box.selected_value = self._group

    def _run(self):
        """False when the date is locked or wrong (the page keeps what it showed)."""
        r = pack.call("run_report", self._spec(), self._day)
        if r is None:
            return False
        self.table.data = r
        when = "today" if r["day"] == r["today"] else "on %s" % state.fmt_date(r["day"])
        self.count_text.text = "%s %s%s" % (state.plural(r["count"], "person", "people"), when,
                                           ". The page shows the first 500, the file has everyone." if r["count"] > 500 else "")
        return True

    def _field(self, key, on, **event_args):
        have = [f["key"] for f in self._o["fields"]]
        now = set(self._fields) | {key} if on else set(self._fields) - {key}
        self._fields = [k for k in have if k in now]
        self._run()

    def _filter(self, key, value):
        self._filters = {k: v for k, v in {**self._filters, key: value}.items() if v}
        self._run()

    @handle("f_dept", "change")
    def f_dept_change(self, **event_args):
        self._filter("department", self.f_dept.selected_value)

    @handle("f_loc", "change")
    def f_loc_change(self, **event_args):
        self._filter("location", self.f_loc.selected_value)

    @handle("f_type", "change")
    def f_type_change(self, **event_args):
        self._filter("employment_type", self.f_type.selected_value)

    @handle("group_box", "change")
    def group_box_change(self, **event_args):
        self._group = self.group_box.selected_value or ""
        self._run()

    def _go_day(self, day):
        before = self._day
        if not day or day == before:
            self.day_box.text = before
            return
        self._day = self.day_box.text = day
        if not self._run():
            self._day = self.day_box.text = before

    @handle("day_box", "change")
    def day_box_change(self, **event_args):
        self._go_day(self.day_box.text)

    @handle("q_today", "click")
    def q_today_click(self, **event_args):
        self._go_day(self._o["today"])

    def _before(self, month_step):
        """The last day before this month, quarter (3) or year (12)."""
        d = datetime.date.today()
        d = d.replace(month=(d.month - 1) // month_step * month_step + 1, day=1)
        self._go_day((d - datetime.timedelta(days=1)).isoformat())

    @handle("q_month", "click")
    def q_month_click(self, **event_args):
        self._before(1)

    @handle("q_quarter", "click")
    def q_quarter_click(self, **event_args):
        self._before(3)

    @handle("q_year", "click")
    def q_year_click(self, **event_args):
        self._before(12)

    @handle("csv_button", "click")
    def csv_button_click(self, **event_args):
        r = pack.call("run_report", self._spec(), self._day, True)
        if r:
            state.download_text(r["csv"], r["name"], "text/csv")
            state.toast("Downloaded %s" % state.plural(r["count"], "person", "people"), "ok")

    # ---- saved reports
    def _show_saved(self, saved, pick=""):
        self._o["saved"] = saved
        self.saved_box.items = [("Choose a saved report" if saved else "None yet", "")] + [(s["name"], s["name"]) for s in saved]
        self.saved_box.selected_value = pick
        self.forget_button.enabled = bool(pick)

    @handle("saved_box", "change")
    def saved_box_change(self, **event_args):
        name = self.saved_box.selected_value
        self.forget_button.enabled = bool(name)
        hit = [s for s in self._o["saved"] if s["name"] == name]
        if hit:
            self._fields, self._group, self._filters = hit[0]["fields"], hit[0]["group"], hit[0]["filters"]
            self.name_box.text = name
            self._show_spec()
            self._run()

    @handle("name_box", "pressed_enter")
    def name_box_pressed_enter(self, **event_args):
        self.save_button_click()

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        name = (self.name_box.text or "").strip()
        r = pack.call("save_report", name, self._spec())
        if r:
            hit = [s["name"] for s in r["saved"] if s["name"].lower() == name.lower()]
            self._show_saved(r["saved"], hit[0] if hit else "")
            state.toast("Saved. It runs on whatever day you pick.", "ok")

    @handle("forget_button", "click")
    def forget_button_click(self, **event_args):
        name = self.saved_box.selected_value
        if name and confirm("Only the saved settings go. No records change.", title="Delete the report %s?" % name,
                            buttons=[("Cancel", False), ("Delete", True)], role="app-dialog"):
            r = state.call("delete_report", name)
            if r:
                self._show_saved(r["saved"])

    # ---- what changed
    @handle("diff_button", "click")
    def diff_button_click(self, **event_args):
        self.diff_button.enabled = False
        try:
            r = pack.call("compare_days", self.a_box.text, self.b_box.text, bool(self.diff_pay_box.checked))
        finally:
            self.diff_button.enabled = True
        if r is None:
            return
        self._diffed = (self.a_box.text, self.b_box.text, bool(self.diff_pay_box.checked))
        self.diff_part.visible = True
        self.pay_col.visible = bool(self.diff_pay_box.checked)
        net = r["after"] - r["before"]
        self.diff_line.text = "From %d to %s (%s) between %s and %s." % (
            r["before"], state.plural(r["after"], "person", "people"), "%+d" % net if net else "no change",
            state.fmt_date(r["a"]), state.fmt_date(r["b"]))
        for key, panel, count in (("joined", self.p_joined, self.n_joined), ("left", self.p_left, self.n_left),
                                  ("moved", self.p_moved, self.n_moved), ("pay", self.p_pay, self.n_pay)):
            panel.items, count.text = r[key], str(len(r[key]))

    @handle("diff_csv", "click")
    def diff_csv_click(self, **event_args):
        r = pack.call("compare_days", *self._diffed, True) if self._diffed else None
        if r:
            state.download_text(r["csv"], r["name"], "text/csv")

    def _load(self):
        d = state.call("get_reports")
        if d is None:
            return
        self.st_head.text = str(d["headcount"])
        self.st_starting.text = str(d["starting"])
        self.st_leave.text = str(d["on_leave"])
        self.st_turnover.text = "%g%%" % d["turnover"]
        self.st_hires.text = str(d["new_hires_12m"])
        self.st_regretted.text = str(d["regretted"])
        self.trend_chart.data = d["trend"]
        self.hires_chart.data = d["hires"]
        self.exits_chart.data = d["exits"]
        self.dept_chart.data = d["by_department"]
        self.loc_chart.data = d["by_location"]
        self.type_chart.data = d["by_type"]
        self.tenure_chart.data = d["tenure"]
        self.timeoff_chart.data = d["time_off"]
        self.funnel_chart.data = d["funnel"]
        self.enps_chart.data = [{"label": p["label"], "value": p["value"]} for p in d["pulse"]]
        t = takeaways(d)
        for key, label in (("trend", self.trend_text), ("flow", self.flow_text), ("dept", self.dept_text),
                           ("loc", self.loc_text), ("type", self.type_text), ("tenure", self.tenure_text),
                           ("timeoff", self.timeoff_text), ("funnel", self.funnel_text), ("enps", self.enps_text)):
            label.text = t.get(key, "")

    def _busy(self, btn, on):
        btn.role = ["btn", "ic-download"] + (["btn-is-busy"] if on else [])
        btn.enabled = not on

    @handle("people_button", "click")
    def people_button_click(self, **event_args):
        self._busy(self.people_button, True)
        try:
            r = state.call("export_people_csv", bool(self.pay_box.checked))
        finally:
            self._busy(self.people_button, False)
        if r is not None:
            state.download_text(r["csv"], r["name"], "text/csv")
            state.toast("Downloaded %s" % state.plural(r["count"], "person", "people"), "ok")

    @handle("payroll_button", "click")
    def payroll_button_click(self, **event_args):
        s, e = self.start_box.text or "", self.end_box.text or ""
        if not s or not e:
            state.toast("Choose the first and last day of the pay period.", "error")
            return
        if e < s:
            state.toast("The period ends before it starts.", "error")
            return
        self._busy(self.payroll_button, True)
        try:
            r = state.call("payroll_export", s, e)
        finally:
            self._busy(self.payroll_button, False)
        if r is not None:
            state.download_text(r["csv"], r["name"], "text/csv")
            state.toast("Payroll export downloaded: %s" % state.plural(r["count"], "row"), "ok")
