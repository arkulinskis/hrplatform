"""Re-org planner (HR admins): private drafts of who reports to whom, what a draft would change, and carrying it out
on a chosen day through the normal, dated change history.

A draft belongs to the HR admin who made it; the other HR admins see it only after "Share with HR". Nobody else can
learn that a draft exists: every function here checks the real HR admin (cx.me), so "view as" never opens one.
data = {"moves": {employee id: {"manager": id or "", "title": text, "department": text}},   only what differs from today
        "roles": [{"id", "title", "department", "manager", "pay"}]}                          new positions, not hired yet
status: draft -> scheduled (apply_on) -> applied. Workspace.settle() carries out plans whose day has come.
"""
import datetime as dt
import secrets as _secrets

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Workspace as W
from . import AsOf

FREE_DRAFTS = 1
MAX_DRAFTS = 30
WIDE = 10          # more direct reports than this is flagged
FIELDS = ("manager", "title", "department")
LABELS = {"manager": "Manager", "title": "Job title", "department": "Department"}


def _cx():
    cx = W.ctx()
    W.require_admin(cx)
    if not cx.real_admin:
        raise anvil.server.PermissionDenied("Only HR admins can do that.")
    return cx


def _mine(cx, p):
    return p["owner"] == cx.me or bool(p["shared"])


def _plan(cx, plan_id):
    p = W.row_in(cx, app_tables.org_drafts, plan_id)
    return p if p is not None and _mine(cx, p) else None


GONE = "That draft isn't there any more."
LOCKED = "This plan is scheduled or done. Take it off the calendar first to change it."


def _data(p):
    d = dict(p["data"] or {})
    return {"moves": {k: dict(v) for k, v in dict(d.get("moves") or {}).items()},
            "roles": [dict(r) for r in (d.get("roles") or [])]}


def _put(p, d):
    p.update(data=d, updated=C.now())


# ------------------------------------------------------------------------------------------- the company, today and drafted
def _now(company):
    """{id: facts} of everyone employed today."""
    people = W.active_people(company)
    ids = {e.get_id() for e in people}
    out = {}
    for e in people:
        m = e["manager"]
        boss = m.get_id() if m is not None and m.get_id() in ids else ""
        rate = e["pay_rate"]
        out[e.get_id()] = {
            "row": e, "name": W.name(e), "manager": boss, "title": e["title"] or "", "department": e["department"] or "",
            "pay": None if rate is None else rate * AsOf.PER_YEAR.get(e["pay_period"] or "year", 1),
            "cur": e["pay_currency"] or company["currency"] or "CAD"}
    return out


def _drafted(now, d):
    """(people as drafted, ids that really differ). Moves about someone who has left are ignored."""
    out, moved = {i: dict(p) for i, p in now.items()}, set()
    for i, mv in d["moves"].items():
        if i not in out:
            continue
        for f in FIELDS:
            if f in mv and mv[f] != out[i][f] and (f != "manager" or not mv[f] or mv[f] in out):
                out[i][f] = mv[f]
                moved.add(i)
    return out, moved


def _loops(people, start):
    seen, i = {start}, people[start]["manager"]
    while i:
        if i in seen:
            return True
        seen.add(i)
        i = people[i]["manager"] if i in people else ""
    return False


def _shape(people, roles=()):
    direct, depth = {}, 0
    for p in people.values():
        if p["manager"]:
            direct[p["manager"]] = direct.get(p["manager"], 0) + 1
    for r in roles:
        if r.get("manager") in people:
            direct[r["manager"]] = direct.get(r["manager"], 0) + 1
    for i in people:
        n, seen = 1, {i}
        m = people[i]["manager"]
        while m and m not in seen and m in people:
            seen.add(m)
            n, m = n + 1, people[m]["manager"]
        depth = max(depth, n)
    return {"direct": direct, "layers": depth, "managers": len(direct), "people": len(people),
            "span": round(sum(direct.values()) / len(direct), 1) if direct else 0}


def _below(people, boss):
    return {i for i in people if i != boss and _under(people, i, boss)}


def _under(people, i, boss):
    seen, m = {i}, people[i]["manager"]
    while m and m not in seen and m in people:
        if m == boss:
            return True
        seen.add(m)
        m = people[m]["manager"]
    return False


def _gaps(now, then, a, b):
    """Things to look at, worst first: {"text", "id", "new" (not so today)}."""
    out = []

    def add(rank, i, text, new):
        out.append({"rank": rank + (0 if new else 10), "id": i, "text": text, "new": new})
    tops_now = {i for i, p in now.items() if not p["manager"]}
    tops = [i for i, p in then.items() if not p["manager"]]
    if len(tops) > 1:
        for i in tops:
            if i not in tops_now:
                add(1, i, "%s would report to nobody." % then[i]["name"], True)
    for i, n in b["direct"].items():
        p, was = then[i], a["direct"].get(i, 0)
        e = p["row"]
        if e["end_date"] is not None:
            add(0, i, "%s leaves on %s and has %d reporting to them." % (p["name"], C.iso(e["end_date"]), n), n > was)
        if e["status"] == "leave":
            add(2, i, "%s is on leave and has %d reporting to them." % (p["name"], n), n > was)
        if n > WIDE:
            add(3, i, "%s has %d direct reports. Hard to give everyone time." % (p["name"], n), was <= WIDE)
        if n == 1 and was != 1:
            add(5, i, "%s manages one person." % p["name"], True)
        if not was:
            add(4, i, "%s becomes a manager: they'll approve time off and see pay for their team." % p["name"], True)
    for i in a["direct"]:
        if i in then and i not in b["direct"]:
            add(4, i, "%s no longer manages anyone." % then[i]["name"], True)
    out.sort(key=lambda g: (g["rank"], g["text"]))
    return [{k: g[k] for k in ("id", "text", "new")} for g in out]


def _sum(people, roles, company):
    teams: dict = {}
    for p in people.values():
        t = teams.setdefault(p["department"] or "No team", {"n": 0, "pay": {}, "missing": 0})
        t["n"] += 1
        if p["pay"] is None:
            t["missing"] += 1
        else:
            t["pay"][p["cur"]] = t["pay"].get(p["cur"], 0) + p["pay"]
    for r in roles:
        t = teams.setdefault(r.get("department") or "No team", {"n": 0, "pay": {}, "missing": 0})
        t["n"] += 1
        cur = company["currency"] or "CAD"
        if r.get("pay") is None:
            t["missing"] += 1
        else:
            t["pay"][cur] = t["pay"].get(cur, 0) + r["pay"]
    return teams


def _money(pay):
    return " + ".join(AsOf.money(v, c) for c, v in sorted(pay.items())) or "-"


def _pay(now, then, roles, company):
    a, b = _sum(now, [], company), _sum(then, roles, company)
    rows, total = [], [{}, {}]
    none = {"n": 0, "pay": {}, "missing": 0}
    for t in sorted(set(a) | set(b), key=str.lower):
        x, y = a.get(t, none), b.get(t, none)
        for k, v in ((0, x), (1, y)):
            for c, m in v["pay"].items():
                total[k][c] = total[k].get(c, 0) + m
        rows.append({"team": t, "n0": x["n"], "n1": y["n"], "pay0": _money(x["pay"]), "pay1": _money(y["pay"]),
                     "changed": x["n"] != y["n"] or x["pay"] != y["pay"], "missing": y["missing"]})
    return {"rows": rows, "total0": _money(total[0]), "total1": _money(total[1])}


def _nodes(people, moved=(), roles=()):
    nodes = []
    for i, p in people.items():
        e = p["row"]
        nodes.append({"id": i, "name": p["name"], "title": p["title"], "department": p["department"],
                      "initials": W.initials(e), "tone": W.tone(e), "status": e["status"], "manager_id": p["manager"] or None,
                      "me": False, "moved": i in moved})
    return {"nodes": nodes, "open_roles": [{"title": r["title"], "department": r.get("department") or "",
                                            "manager_id": r.get("manager") or None} for r in roles]}


def _changes(now, then, moved):
    out = []
    for i in sorted(moved, key=lambda k: then[k]["name"].lower()):
        bits = []
        for f in FIELDS:
            x, y = now[i][f], then[i][f]
            if x != y:
                if f == "manager":
                    x, y = now[x]["name"] if x else "nobody", then[y]["name"] if y else "nobody"
                bits.append("%s: %s to %s" % ({"manager": "Reports to", "title": "Title", "department": "Team"}[f],
                                              x or "none", y or "none"))
        out.append({"id": i, "name": then[i]["name"], "text": " · ".join(bits)})
    return out


def _head(cx, p):
    return {"id": p.get_id(), "name": p["name"], "status": p["status"] or "draft", "apply_on": C.iso(p["apply_on"]),
            "shared": bool(p["shared"]), "by": p["by_name"] or "", "own": p["owner"] == cx.me,
            "updated": C.iso(p["updated"]), "sample": bool(p["is_demo"])}


def _view(cx, p):
    d = _data(p)
    company = cx.company
    now = _now(company)
    then, moved = _drafted(now, d)
    roles = [dict(r, manager=r.get("manager") if r.get("manager") in then else "") for r in d["roles"]]
    a, b = _shape(now), _shape(then, roles)
    managers = []
    for i in set(a["direct"]) | set(b["direct"]):
        x, y = a["direct"].get(i, 0), b["direct"].get(i, 0)
        all0, all1 = len(_below(now, i)) if i in now else 0, len(_below(then, i)) if i in then else 0
        all1 += sum(1 for r in roles if r["manager"] and (r["manager"] == i or _under(then, r["manager"], i)))   # as in "before"/"after"
        managers.append({"id": i, "name": then[i]["name"], "before": x, "after": y, "all0": all0, "all1": all1,
                         "changed": (x, all0) != (y, all1)})
    managers.sort(key=lambda m: (not m["changed"], -b["direct"].get(m["id"], 0), str(m["name"]).lower()))
    out = _head(cx, p)
    out.update(today=dict(_nodes(now), company=company["name"]),
               draft=dict(_nodes(then, moved, roles), company=company["name"]),
               changes=(p["result"] or {}).get("changes", []) if p["status"] == "applied" else _changes(now, then, moved),
               roles=[{"id": r["id"], "title": r["title"], "department": r.get("department") or "", "pay": r.get("pay"),
                       "manager": r["manager"], "manager_name": then[r["manager"]]["name"] if r["manager"] else ""} for r in roles],
               gone=len([i for i in d["moves"] if i not in now]),
               shape={"before": {k: a[k] for k in ("people", "managers", "layers", "span")},
                      "after": {k: b[k] for k in ("people", "managers", "layers", "span")}},
               managers=managers, gaps=_gaps(now, then, a, b), pay=_pay(now, then, roles, company),
               departments=sorted({q["department"] for q in then.values() if q["department"]} | set(W.settings(company)["departments"])),
               currency=company["currency"] or "CAD", result=dict(p["result"] or {}),
               now=C.now().date().isoformat(), locked=not W.pack_unlocked(cx))
    return C.ok(plan=out)


# ------------------------------------------------------------------------------------------- drafts
@anvil.server.callable(require_user=True)
def list_plans():
    cx = _cx()
    W.settle(cx.company)
    rows = [p for p in app_tables.org_drafts.search(tables.order_by("updated", ascending=False), company=cx.company)
            if _mine(cx, p)]
    out = []
    for p in rows:
        d = _data(p)
        out.append(dict(_head(cx, p), moves=len(d["moves"]), roles=len(d["roles"])))
    return C.ok(plans=out)


@anvil.server.callable(require_user=True)
def new_plan(name="", copy_of=None):
    """An empty draft, or a copy of one (to try a second version). One draft is free; more need the pack."""
    cx = _cx()
    mine = [p for p in app_tables.org_drafts.search(company=cx.company) if p["owner"] == cx.me and not p["is_demo"]]
    if len([p for p in mine if p["status"] == "draft"]) >= FREE_DRAFTS and not W.pack_unlocked(cx):
        return W.pack_locked("More than one re-org draft")
    if len(mine) >= MAX_DRAFTS:
        return C.fail("That's the limit of %d plans. Delete one first." % MAX_DRAFTS)
    src = _plan(cx, copy_of) if copy_of else None
    if copy_of and src is None:
        return C.fail(GONE)
    name = C.text(name, 60) or ("%s, version 2" % src["name"][:48] if src is not None else "New draft")
    p = app_tables.org_drafts.add_row(company=cx.company, owner=cx.me, by_name=W.name(cx.me), name=name,
                                      data=_data(src) if src is not None else {"moves": {}, "roles": []}, shared=False,
                                      status="draft", created=C.now(), updated=C.now(), is_demo=False)
    return C.ok(id=p.get_id())


@anvil.server.callable(require_user=True)
def get_plan(plan_id):
    cx = _cx()
    p = _plan(cx, plan_id)
    return C.fail(GONE) if p is None else _view(cx, p)


def _open(cx, plan_id):
    """(draft that may be changed, None) or (None, the reply)."""
    p = _plan(cx, plan_id)
    if p is None:
        return None, C.fail(GONE)
    if p["status"] != "draft":
        return None, C.fail(LOCKED)
    return p, None


@anvil.server.callable(require_user=True)
@tables.in_transaction
def plan_move(plan_id, emp_id, change):
    """Move someone in the draft: change = any of manager (id, "" = nobody), title, department."""
    cx = _cx()
    p, no = _open(cx, plan_id)
    if p is None:
        return no
    now, d = _now(cx.company), _data(p)
    if emp_id not in now or not isinstance(change, dict):
        return C.fail("That person isn't in your company.")
    mv = d["moves"].get(emp_id, {})
    if "manager" in change:
        boss = change["manager"] or ""
        if boss == emp_id:
            return C.fail("Someone can't report to themselves.")
        if boss and boss not in now:
            return C.fail("That manager isn't in your company.")
        mv["manager"] = boss
    if "title" in change:
        mv["title"] = C.text(change["title"], 120)
    if "department" in change:
        mv["department"] = C.text(change["department"], 60)
    d["moves"][emp_id] = {f: v for f, v in mv.items() if v != now[emp_id][f]}
    if not d["moves"][emp_id]:
        del d["moves"][emp_id]
    then, _ = _drafted(now, d)
    if _loops(then, emp_id):
        return C.fail("In this draft %s is below %s. Move %s first." % (then[mv["manager"]]["name"], now[emp_id]["name"],
                                                                        then[mv["manager"]]["name"]))
    _put(p, d)
    return _view(cx, p)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def plan_undo(plan_id, item_id):
    """Take one person's move, or one new position, out of the draft."""
    cx = _cx()
    p, no = _open(cx, plan_id)
    if p is None:
        return no
    d = _data(p)
    gone = d["moves"].pop(item_id, None)
    d["roles"] = [r for r in d["roles"] if r["id"] != item_id]
    now = _now(cx.company)
    then, _ = _drafted(now, d)
    if gone is not None and item_id in then and _loops(then, item_id):
        return C.fail("Another move in this draft depends on this one. Undo that first.")
    _put(p, d)
    return _view(cx, p)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def plan_role(plan_id, data):
    """Add a position you want to hire for. It becomes a draft job in Hiring when the plan is carried out."""
    cx = _cx()
    p, no = _open(cx, plan_id)
    if p is None:
        return no
    title = C.text((data or {}).get("title") if isinstance(data, dict) else "", 80)
    if len(title) < 2:
        return C.fail("Give the position a title.")
    d = _data(p)
    if len(d["roles"]) >= 60:
        return C.fail("That's a lot of new positions for one plan (60 at most).")
    boss = data.get("manager") or ""
    if boss and boss not in _now(cx.company):
        return C.fail("That manager isn't in your company.")
    pay = None
    if data.get("pay") not in (None, ""):
        pay = AsOf.number(data.get("pay"))
        if pay is None or not 0 <= pay <= 100000000:
            return C.fail("Pay a year must be a number.")
    d["roles"].append({"id": "role-" + _secrets.token_hex(4), "title": title, "manager": boss, "pay": pay,
                       "department": C.text(data.get("department"), 60)})
    _put(p, d)
    return _view(cx, p)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def plan_details(plan_id, name=None, shared=None):
    cx = _cx()
    p = _plan(cx, plan_id)
    if p is None:
        return C.fail(GONE)
    if name is not None:
        name = C.text(name, 60)
        if len(name) < 2:
            return C.fail("Give the draft a name.")
        p["name"] = name
    if shared is not None:
        if p["owner"] != cx.me:
            return C.fail("Only %s can change who sees this draft." % (p["by_name"] or "its owner"))
        p["shared"] = bool(shared)
    return C.ok(plan=_head(cx, p))


@anvil.server.callable(require_user=True)
def delete_plan(plan_id):
    cx = _cx()
    p = _plan(cx, plan_id)
    if p is None:
        return C.ok()
    if p["owner"] != cx.me:
        return C.fail("Only %s can delete this draft." % (p["by_name"] or "its owner"))
    p.delete()
    return C.ok()


# ------------------------------------------------------------------------------------------- carrying it out
@anvil.server.callable(require_user=True)
def schedule_plan(plan_id, day):
    """Carry the draft out today, or on a later day (nothing changes for anyone until then)."""
    cx = _cx()
    p, no = _open(cx, plan_id)
    if p is None:
        return no
    on, today = AsOf.parse_day(day), C.now().date()
    if on is None or on < today or on > today + dt.timedelta(days=366):
        return C.fail("Choose today or a day in the coming year.")
    d = _data(p)
    _, moved = _drafted(_now(cx.company), d)
    if not moved and not d["roles"]:
        return C.fail("This draft doesn't change anything yet.")
    if not W.pack_unlocked(cx):
        return W.pack_locked("Carrying out a re-org plan")
    p.update(status="scheduled", apply_on=on, by_name=W.name(cx.me), updated=C.now())
    run_due(cx.company)
    return _view(cx, _plan(cx, plan_id) or p)   # read again: today's plan has just been carried out


@anvil.server.callable(require_user=True)
def unschedule_plan(plan_id):
    cx = _cx()
    p = _plan(cx, plan_id)
    if p is None:
        return C.fail(GONE)
    if p["status"] == "applied":
        return C.fail("This plan has already been carried out.")
    p.update(status="draft", apply_on=None, updated=C.now())
    return _view(cx, p)


def run_due(company):
    """Carry out this company's plans whose day has come (oldest first)."""
    today = C.now().date()
    due = [p for p in app_tables.org_drafts.search(company=company, status="scheduled")
           if p["apply_on"] is not None and p["apply_on"] <= today]
    for p in sorted(due, key=lambda p: (p["apply_on"], C.iso(p["updated"]) or "")):
        _carry_out(p)


@tables.in_transaction
def _carry_out(p):
    if p["status"] != "scheduled":   # another request got here first
        return
    company, d, on = p["company"], _data(p), p["apply_on"]
    now = _now(company)
    skipped = []
    for i, mv in list(d["moves"].items()):
        e = C.row_by_id(app_tables.employees, i)
        who = W.name(e) if e is not None else "Someone"
        if i not in now:
            skipped.append("%s has left." % who)
            del d["moves"][i]
        elif mv.get("manager") and mv["manager"] not in now:
            skipped.append("%s keeps their manager: the planned one has left." % who)
            del mv["manager"]
    then, moved = _drafted(now, d)
    while True:   # the company moved on since the draft was made: never write a loop
        bad = next((i for i in sorted(moved) if then[i]["manager"] != now[i]["manager"] and _loops(then, i)), None)
        if bad is None:
            break
        skipped.append("%s keeps their manager: the planned one now reports to them." % then[bad]["name"])
        then[bad]["manager"] = now[bad]["manager"]
    told, n = _changes(now, then, [i for i in moved if any(now[i][f] != then[i][f] for f in FIELDS)]), 0
    for i in sorted(moved):
        e, vals = then[i]["row"], {}
        for f in FIELDS:
            x, y = now[i][f], then[i][f]
            if x == y:
                continue
            if f == "manager":
                vals[f] = then[y]["row"] if y else None
                x, y = now[x]["name"] if x else "", then[y]["name"] if y else "(none)"
            else:
                vals[f] = y
            W.log(company, e, "job", LABELS[f], x, y, p["by_name"] or "HR", effective=on, demo=bool(e["is_demo"]))
        if vals:
            e.update(**vals)
            n += 1
    cur = company["currency"] or "CAD"
    for r in d["roles"]:
        boss = r.get("manager")
        app_tables.jobs.add_row(company=company, title=r["title"], department=r.get("department") or "", location="",
                                employment_type="Full-time", description="",
                                salary_range="" if r.get("pay") is None else AsOf.money(r["pay"], cur),
                                hiring_manager=now[boss]["row"] if boss in now else None, status="draft",
                                created=C.now(), is_demo=bool(p["is_demo"]))
    p.update(status="applied", updated=C.now(), result={"moved": n, "roles": len(d["roles"]), "skipped": skipped[:40],
                                                               "changes": told[:300]})


def sample(company, me, emp):
    """One draft in the sample company, so the planner has something to show."""
    eng, cto = emp.get("eng"), emp.get("cto")
    if me is None or eng is None or cto is None:
        return
    lead = emp["be1"]
    moves = {lead.get_id(): {"manager": cto.get_id(), "title": "Platform Lead", "department": "Platform"}}
    for k in ("be2", "qa1"):
        moves[emp[k].get_id()] = {"manager": lead.get_id(), "department": "Platform"}
    app_tables.org_drafts.add_row(company=company, owner=me, by_name=W.name(me), name="Split Engineering in two",
                                  data={"moves": moves, "roles": [{"id": "role-sample", "title": "Platform Engineer",
                                                                   "department": "Platform", "manager": lead.get_id(), "pay": 125000}]},
                                  shared=False, status="draft", created=C.now(), updated=C.now(), is_demo=True)
