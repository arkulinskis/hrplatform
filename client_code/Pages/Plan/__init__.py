from anvil import *

from ._anvil_designer import PlanTemplate
from ... import pack, router, state


class Plan(PlanTemplate):
    """#plan/<id> (HR admins): one re-org draft. People move by dragging a figure onto their new manager or with the
    fields beside the model; every reply of the server is the whole draft again, with what it would change."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self._id = args[0] if args else ""
        self._p: dict = {}
        self._focus = self._sel = ""
        self._today_view = False
        for box, label in ((self.find_box, "Who moves?"), (self.more_box, "More for this draft")):
            state.set_control_attr(box, "aria-label", label)
        state.set_control_attr(self.day_box, "type", "date")
        state.set_control_attr(self.r_pay, "inputmode", "decimal")
        state.live(self.shape)
        self.list_panel.add_event_handler("x-pick", self._pick)
        self.list_panel.add_event_handler("x-open", self._open)
        self.changes_panel.add_event_handler("x-pick", self._pick)
        self.changes_panel.add_event_handler("x-undo", self._undo)
        r = state.call("get_plan", self._id) if state.is_hr() else None
        self.body.visible, self.missing.visible = bool(r), not r
        if r:
            self.day_box.text = r["plan"]["now"]
            state.set_control_attr(self.day_box, "min", r["plan"]["now"])
            self._show(r["plan"])
        else:
            self.missing_text.text = "It may have been deleted, or it's private to another HR admin."

    # ---- drawing
    def _show(self, p):
        self._p = p
        can = p["status"] == "draft"
        self.title.text = p["name"]
        self.sub.text = ("Only you can see this" if p["own"] and not p["shared"] else "All HR admins can see this" if p["own"]
                         else "Shared by %s with HR" % p["by"])
        self.banner.visible = not can
        self.banner.role = ["org-past", "org-done"] if p["status"] == "applied" else ["org-past"]
        self.find_label.text = "Who moves?" if can else "Find someone"
        if p["status"] == "scheduled":
            self.banner.text = "Planned for %s. Nothing changes for anyone before that day. Take it off the calendar to edit it." % state.fmt_date(p["apply_on"])
        elif not can:
            res = p["result"]
            text = "Carried out on %s: %s moved" % (state.fmt_date(p["apply_on"]), state.plural(res.get("moved", 0), "person", "people"))
            if res.get("roles"):
                text += ", %s added to Hiring" % state.plural(res["roles"], "draft job")
            self.banner.text = ". ".join([text] + [x.rstrip(".") for x in res.get("skipped", [])]) + "."
        acts = [("More...", "")]
        if p["status"] == "scheduled":
            acts.append(("Take it off the calendar", "unplan"))
        if p["own"]:
            acts += [("Rename", "rename"), ("Keep it private" if p["shared"] else "Share with HR admins", "share")]
        acts.append(("Make a copy", "copy"))
        if p["own"]:
            acts.append(("Delete", "delete"))
        self.more_box.items = acts
        self.go_part.visible = self.add_part.visible = can
        done = p["status"] == "applied"
        self.effect_part.visible = self.gaps_part.visible = self.seg.visible = not done
        self._today_view = self._today_view or done
        self._draw()
        self.changes_panel.items = [dict(c, can=can) for c in p["changes"]] + [
            dict(id=r["id"], open=True, can=can, name="New: " + r["title"],
                 text=" · ".join(b for b in (r["department"], "reports to %s" % r["manager_name"] if r["manager_name"] else "",
                                             "{:,.0f} {} a year".format(r["pay"], p["currency"]) if r["pay"] is not None else "") if b))
            for r in p["roles"]]
        self.no_changes.visible = not p["changes"] and not p["roles"]
        gaps = sorted(p["gaps"], key=lambda g: not g["new"])
        self.gaps_panel.items = gaps[:12]
        self.no_gaps.visible = not gaps
        a, b = p["shape"]["before"], p["shape"]["after"]
        self.shape.text = " ".join([
            self._was("%s", "people manage others", a["managers"], b["managers"]),
            self._was("On average each has %s direct reports", "", a["span"], b["span"]),
            self._was("There are %s levels from top to bottom", "", a["layers"], b["layers"]),
            "Pay a year goes from %s to %s." % (p["pay"]["total0"], p["pay"]["total1"])
            if p["pay"]["total0"] != p["pay"]["total1"] else "Total pay stays at %s a year." % p["pay"]["total1"]])
        self.mgr_table.data = {"head": ["Manager", "Direct today", "Draft", "All below, today", "Draft"],
                               "keys": ["name", "n:a", "n:b", "n:c", "n:d"], "groups": [],
                               "rows": [{"id": m["id"], "group": "", "on": m["changed"],
                                         "cells": [m["name"], m["before"], m["after"], m["all0"], m["all1"]]} for m in p["managers"]]}
        self.pay_table.data = {"head": ["Team", "People", "In the draft", "Pay today", "In the draft"],
                               "keys": ["team", "n:a", "n:b", "n:c", "n:d"], "groups": [],
                               "rows": [{"id": "", "group": "", "on": r["changed"],
                                         "cells": [r["team"], r["n0"], r["n1"], r["pay0"], r["pay1"]]} for r in p["pay"]["rows"]]}
        missing = sum(r["missing"] for r in p["pay"]["rows"])
        self.pay_note.text = "Full-time equivalent, hourly pay at 2,080 hours. Moves don't change anyone's pay." + (
            " %s without pay on record %s left out." % (state.plural(missing, "person or position", "people or positions"),
                                                        "is" if missing == 1 else "are") if missing else "")

    def _was(self, text, tail, x, y):
        num = "%g" % y if x == y else "%g (today %g)" % (y, x)
        return " ".join(b for b in (text % num, tail) if b) + "."

    def _draw(self):
        d = self._p["today" if self._today_view else "draft"]
        self.v_today.classes["on"], self.v_draft.classes["on"] = self._today_view, not self._today_view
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
        self.model.movable = not self._today_view and self._p["status"] == "draft"
        self.hint.visible = self.model.movable
        self.model.focus, self.model.selected = self._focus, self._sel
        self.model.data = d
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
        if not boss and len(rows) == 1:
            rows = rows + self._kids.get(rows[0]["id"], [])
        self.list_head.text = "%s's team" % boss["name"] if boss else "The top of %s" % self._p["draft"]["company"]
        key = state.focus_key()
        self.list_panel.items = [dict(n, sub=("Moved · " if n.get("moved") else "") + (n["title"] or n["department"]), on=n["id"] == self._sel,
                                      below=0 if n["id"] == self._focus else self._below(n["id"])) for n in rows]
        state.refocus(self.list_panel, key)
        self.all_button.enabled = self.up_button.enabled = bool(boss)
        people = sorted(self._by.values(), key=lambda n: n["name"].lower())
        self.find_box.items = [("Choose someone", "")] + [(n["name"], n["id"]) for n in people]
        self.find_box.selected_value = self._sel
        bosses = [("Nobody (top of the chart)", "")] + [(n["name"], n["id"]) for n in people]
        self.r_boss.items = bosses
        s = self._by.get(self._sel)
        self.edit_part.visible = bool(s) and not self._today_view and self._p["status"] == "draft"
        if s:
            self.sel_name.text = s["name"]
            now = next((n for n in self._p["today"]["nodes"] if n["id"] == s["id"]), s)
            names = {n["id"]: n["name"] for n in self._p["today"]["nodes"]}
            self.sel_sub.text = "Today: %s" % " · ".join(b for b in (now["title"], now["department"], "reports to %s" % names[now["manager_id"]]
                                                                    if now["manager_id"] in names else "") if b)
            self.boss_box.items = [b for b in bosses if b[1] != s["id"]]
            self.boss_box.selected_value = s["manager_id"] or ""
            self.dept_box.text, self.title_box.text = s["department"], s["title"]
            self.team_button.visible = s["id"] in self._kids and s["id"] != self._focus

    # ---- choosing
    def _pick(self, emp_id, **event_args):
        if emp_id not in self._by:
            return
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

    @handle("find_box", "change")
    def find_box_change(self, **event_args):
        if self.find_box.selected_value:
            self._pick(self.find_box.selected_value)

    @handle("model", "select")
    def model_select(self, emp_id, **event_args):
        self._pick(emp_id)

    @handle("team_button", "click")
    def team_button_click(self, **event_args):
        self._open(self._sel)

    @handle("all_button", "click")
    def all_button_click(self, **event_args):
        self._open("")

    @handle("up_button", "click")
    def up_button_click(self, **event_args):
        n = self._by.get(self._focus)
        self._open(n["manager_id"] if n and n["manager_id"] in self._by else "")

    def v_today_click(self, event):
        self._today_view = True
        self._draw()

    def v_draft_click(self, event):
        self._today_view = False
        self._draw()

    # ---- changing the draft
    def _do(self, fn, *args):
        r = pack.call(fn, self._id, *args)
        if r:
            self._show(r["plan"])
        return bool(r)

    @handle("model", "move")
    def model_move(self, emp_id, boss_id, **event_args):
        if not self._by.get(emp_id) or self._by[emp_id]["manager_id"] == boss_id:
            return
        self._sel = emp_id
        if self._do("plan_move", emp_id, {"manager": boss_id}):
            state.toast("%s now reports to %s in this draft" % (self._by[emp_id]["name"], self._by[boss_id]["name"]), "ok")

    @handle("move_button", "click")
    def move_button_click(self, **event_args):
        self.move_button.enabled = False
        try:
            self._do("plan_move", self._sel, {"manager": self.boss_box.selected_value or "", "title": self.title_box.text or "",
                                              "department": self.dept_box.text or ""})
        finally:
            self.move_button.enabled = True

    def _undo(self, item_id, **event_args):
        self._do("plan_undo", item_id)

    @handle("role_button", "click")
    def role_button_click(self, **event_args):
        if self._do("plan_role", {"title": self.r_title.text or "", "manager": self.r_boss.selected_value or "",
                                  "department": self.r_dept.text or "", "pay": self.r_pay.text or ""}):
            self.r_title.text = self.r_pay.text = ""

    @handle("go_button", "click")
    def go_button_click(self, **event_args):
        day, n = self.day_box.text or "", len(self._p["changes"])
        now = day == self._p["now"]
        if not day:
            state.toast("Choose a day first.", "error")
            return
        if not confirm("%s will change%s. %s" % (state.plural(n, "person's place", "people's places"), " today" if now else " on %s" % state.fmt_date(day),
                                                 "Everyone sees it straight away." if now else "You can take it off the calendar until then."),
                       title="Carry out this plan?", buttons=[("Not yet", False), ("Carry it out" if now else "Schedule it", True)],
                       role="app-dialog"):
            return
        self.go_button.enabled = False
        try:
            if self._do("schedule_plan", day):
                state.toast("Done" if now else "Scheduled", "ok")
        finally:
            self.go_button.enabled = True

    @handle("more_box", "change")
    def more_box_change(self, **event_args):
        act = self.more_box.selected_value
        self.more_box.selected_value = ""
        if act == "unplan":
            self._do("unschedule_plan")
        elif act == "share":
            r = state.call("plan_details", self._id, None, not self._p["shared"])
            if r:
                self._show(dict(self._p, **r["plan"]))
        elif act == "rename":
            box = TextBox(text=self._p["name"])
            if alert(box, title="Name of this draft", buttons=[("Cancel", False), ("Save", True)], role="app-dialog"):
                r = state.call("plan_details", self._id, box.text or "")
                if r:
                    self._show(dict(self._p, **r["plan"]))
        elif act == "copy":
            r = pack.call("new_plan", "", self._id)
            if r:
                router.go("plan", r["id"])
        elif act == "delete" and confirm("The draft goes for good. Changes that were already carried out stay.", title="Delete this plan?",
                                         buttons=[("Keep it", False), ("Delete", True)], role="app-dialog"):
            if state.call("delete_plan", self._id):
                router.go("plans")
