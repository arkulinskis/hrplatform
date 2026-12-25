import datetime

from anvil import *
from anvil.js import window

from ._anvil_designer import OrgTemplate
from ... import pack, router, state


class Org(OrgTemplate):
    """#org (or #org/<id> with someone selected): the company as a 3D model you turn and step through team by team,
    with a list beside it that does the same things, or as a flat chart. HR can look at a past date (the pack)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self._d: dict = {}
        self._focus, self._sel = "", args[0] if args else ""
        self.list_panel.add_event_handler("x-pick", self._pick)
        self.list_panel.add_event_handler("x-open", self._open)
        state.set_control_attr(self.find_box, "aria-label", "Find someone on the chart")
        state.set_control_attr(self.day_box, "type", "date")
        state.live(self.past_note)
        self.when_part.visible = self.plan_link.visible = state.is_hr()
        self._today = state.today_iso()
        state.set_control_attr(self.day_box, "max", self._today)
        self.day_box.text = self._today
        self.flat_part.visible = False
        self._show(state.call("org_chart"))

    # ---- data
    def _show(self, d):
        if not d:
            return
        self._d = d
        self._by = {n["id"]: n for n in d["nodes"]}
        self._kids: dict = {}
        for n in d["nodes"]:
            self._kids.setdefault(n["manager_id"] if n["manager_id"] in self._by else "", []).append(n)
        for rows in self._kids.values():
            rows.sort(key=lambda n: (n["id"] not in self._kids, n["name"].lower()))
        if self._focus not in self._by:
            self._focus = ""
        if self._sel not in self._by:
            self._sel = ""
        people = sorted(d["nodes"], key=lambda n: n["name"].lower())
        self.sub.text = "%s · %s%s" % (d["company"], state.plural(len(people), "person", "people"),
                                      (" · %s" % state.plural(len(d["open_roles"]), "open role")) if d["open_roles"] else "")
        self.find_box.items = [("Find someone...", "")] + [(n["name"], n["id"]) for n in people]
        self.model.focus, self.model.selected = self._focus, self._sel
        self.model.data = d
        self.chart.focus = self._sel or state.emp_id() or ""
        self.chart.data = d
        self._side()

    def _below(self, emp_id):
        n, todo, seen = 0, [emp_id], {emp_id}
        while todo:
            for k in self._kids.get(todo.pop(), []):
                if k["id"] not in seen:
                    seen.add(k["id"])
                    todo.append(k["id"])
                    n += 1
        return n

    def _side(self):
        boss = self._by.get(self._focus)
        rows = ([boss] if boss else []) + self._kids.get(self._focus, [])
        if not boss and len(rows) == 1:   # one person at the top: show their reports straight away
            rows = rows + self._kids.get(rows[0]["id"], [])
        self.list_head.text = "%s's team" % boss["name"] if boss else "The top of %s" % self._d["company"]
        key = state.focus_key()
        self.list_panel.items = [dict(n, sub=n["title"] or n["department"], on=n["id"] == self._sel,
                                      below=0 if n["id"] == self._focus else self._below(n["id"])) for n in rows]
        state.refocus(self.list_panel, key)
        self.all_button.enabled = self.up_button.enabled = bool(boss)
        s = self._by.get(self._sel)
        self.sel_part.visible = bool(s)
        if s:
            self.sel_name.text = s["name"]
            m = self._by.get(s["manager_id"])
            bits = [s["title"], s["department"], "reports to %s" % m["name"] if m else "",
                    {"leave": "on leave", "onboarding": "starting soon"}.get(s["status"], "")]
            self.sel_sub.text = " · ".join(b for b in bits if b)
            state.set_attr(self.sel_link, "href", router.href("person", s["id"]))
            self.sel_team.visible = s["id"] in self._kids and s["id"] != self._focus

    # ---- the same actions from the list and from the model
    def _pick(self, emp_id, **event_args):
        self._sel = emp_id
        self.model.selected = emp_id
        self._side()

    def _open(self, emp_id, **event_args):
        self._focus = emp_id or ""
        if emp_id:
            self._sel = emp_id
            self.model.selected = emp_id
        self.model.focus = self._focus
        self._side()

    @handle("model", "select")
    def model_select(self, emp_id, **event_args):
        self._pick(emp_id)

    @handle("chart", "select")
    def chart_select(self, emp_id, **event_args):
        router.go("person", emp_id)

    @handle("all_button", "click")
    def all_button_click(self, **event_args):
        self._open("")

    @handle("up_button", "click")
    def up_button_click(self, **event_args):
        n = self._by.get(self._focus)
        up = n["manager_id"] if n and n["manager_id"] in self._by else ""
        self._open(up)

    @handle("sel_team", "click")
    def sel_team_click(self, **event_args):
        self._open(self._sel)

    @handle("find_box", "change")
    def find_box_change(self, **event_args):
        who = self.find_box.selected_value
        if not who:
            return
        boss = self._by[who]["manager_id"]
        self._sel = who
        self._open(boss if boss in self._by else "")
        self._pick(who)
        self.chart.focus = who

    # ---- model / flat
    def _view(self, flat):
        self.flat_part.visible, self.model_part.visible = flat, not flat
        self.v_flat.classes["on"], self.v_model.classes["on"] = flat, not flat
        self.hint.visible = not flat

    def v_model_click(self, event):
        self._view(False)

    def v_flat_click(self, event):
        self._view(True)

    @handle("png_button", "click")
    def png_button_click(self, **event_args):
        name = "org-chart-%s.png" % (self._d.get("day") or self._today)
        self.png_button.enabled = False
        try:
            done = window.HR.orgPicture(window.JSON.stringify(self._d), name)
        finally:
            self.png_button.enabled = True
        state.toast("Picture saved" if done else "This browser couldn't make the picture.", "ok" if done else "error")

    # ---- on a past date
    def _on(self, day):
        if not day:
            return
        self.day_box.text = day
        past = day != self._today
        d = pack.call("org_chart", day) if past else state.call("org_chart")
        if d is None:
            self.day_box.text = self._d.get("day") or self._today
            return
        self._show(d)
        self.past_note.visible = past
        if past:
            self.past_note.text = "The company as it was on %s, from the recorded change history. Open roles are only shown for today." % state.fmt_date(day)

    @handle("day_box", "change")
    def day_box_change(self, **event_args):
        self._on(self.day_box.text)

    @handle("today_button", "click")
    def today_button_click(self, **event_args):
        self._on(self._today)

    def _ago(self, days):
        self._on((datetime.date.today() - datetime.timedelta(days=days)).isoformat())

    @handle("half_button", "click")
    def half_button_click(self, **event_args):
        self._ago(182)

    @handle("year_button", "click")
    def year_button_click(self, **event_args):
        self._ago(365)
