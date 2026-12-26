"""A new hire's first week: the plan, the people to meet and what to read, on a page that opens before day one.

HR or a manager above them fills it in. The private address (#welcome/<key>) needs no account, so it shows only what the editor put
there: the hire's first name, the company, the plan, first names and job titles of the people to meet, policies to read. No
email, phone, pay or surname. It ends on a date (a week after the start by default) and can be replaced or turned off."""
import datetime as dt
import secrets as _secrets

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Workspace as W
from . import Access, Leave

MAX_AFTER = 30


def _opens(e):
    """The day the private address counts from: the start, or today for someone who already started."""
    return max(e["start_date"] or C.now().date(), C.now().date())


def _may(cx, e):
    return cx.is_admin or W.is_above(cx.emp, e)


def _row(cx, e):
    return next(iter(app_tables.welcomes.search(company=cx.company, employee=e)), None)


def workdays(start, n=5):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def _first(e):
    return e["preferred_name"] or e["first_name"] or "there"


def _default(e):
    boss = e["manager"]
    plan = [{"day": 1, "time": "", "title": "Welcome and a tour"}]
    if boss is not None:
        plan.append({"day": 1, "time": "", "title": "First talk with %s" % _first(boss)})
    return {"hello": "", "where": "", "bring": "", "ask": "", "plan": plan, "people": [boss.get_id()] if boss is not None else [], "docs": []}


def _clean(cx, data):
    d = data if isinstance(data, dict) else {}
    plan = []
    for x in (d.get("plan") or [])[:40]:
        if isinstance(x, dict) and C.text(x.get("title"), 120):
            day = int(x.get("day") or 1) if str(x.get("day") or 1).isdigit() else 1
            plan.append({"day": max(1, min(5, day)), "time": C.text(x.get("time"), 20), "title": C.text(x.get("title"), 120)})
    plan.sort(key=lambda x: x["day"])
    people = [i for i in dict.fromkeys(d.get("people") or []) if W.emp_in(cx, i) is not None][:12]
    docs = [i for i in dict.fromkeys(d.get("docs") or []) if W.row_in(cx, app_tables.policies, i) is not None][:10]
    return {"hello": C.text(d.get("hello"), 800, True), "where": C.text(d.get("where"), 300, True), "bring": C.text(d.get("bring"), 300, True),
            "ask": C.text(d.get("ask"), 200), "plan": plan, "people": people, "docs": docs}


def _page(company, e, data):
    """What the page shows, the same for the preview, the private address and the person after signing in."""
    start = e["start_date"] or C.now().date()
    days = workdays(start)
    plan = [{"date": C.iso(x), "day": i + 1, "items": [{"time": p["time"], "title": p["title"]} for p in data["plan"] if p["day"] == i + 1]}
            for i, x in enumerate(days)]
    people, docs = [], []
    for i in data["people"]:
        p = C.row_by_id(app_tables.employees, i)
        if p is not None and p["company"] == company and not W.has_left(p):
            people.append({"name": _first(p), "title": p["title"] or p["department"] or ""})
    for i in data["docs"]:
        p = C.row_by_id(app_tables.policies, i)
        if p is not None and p["company"] == company:
            docs.append({"title": p["title"], "body": p["body"] or ""})
    return {"company": company["name"], "first": _first(e), "start": C.iso(start), "hello": data["hello"], "where": data["where"],
            "bring": data["bring"], "ask": data["ask"], "plan": [p for p in plan if p["items"]], "people": people, "docs": docs}


def due_for(cx):
    """Home, for HR: someone starts within two weeks and has no page yet."""
    if not cx.is_admin:
        return []
    today = C.now().date()
    return [e for e in W.active_people(cx.company) if e["start_date"] is not None and today <= e["start_date"] <= today + dt.timedelta(days=14)
            and e != cx.emp and _row(cx, e) is None]


def mine(cx):
    w = _row(cx, cx.emp) if cx.emp is not None else None
    return w if w is not None and w["until"] is not None and w["until"] >= C.now().date() else None


@anvil.server.callable(require_user=True)
def first_week(emp_id=None):
    """The editor (HR, managers above) or, for the person themselves, the page."""
    cx = W.ctx()
    e = W.emp_in(cx, emp_id) if emp_id else cx.emp
    if e is None or not (_may(cx, e) or e == cx.emp):
        return C.fail("Only %s, their managers and HR can open this." % (W.name(e) if e is not None else "the person"))
    w = _row(cx, e)
    data = _clean(cx, w["data"]) if w is not None else _default(e)
    out = {"person": W.name(e), "person_id": e.get_id(), "may_edit": _may(cx, e) and e != cx.emp, "exists": w is not None, "page": _page(cx.company, e, data)}
    if not out["may_edit"]:
        return C.ok(**out) if w is not None else C.fail("There is no first week page for you.")
    start = _opens(e)
    out.update(data=data, key=w["token"] if w is not None else None, until=C.iso(w["until"]) if w is not None and w["until"] else
               C.iso(start + dt.timedelta(days=7)), last=C.iso(start + dt.timedelta(days=MAX_AFTER)), opened=C.iso(w["opened_on"]) if w is not None else None,
               ended=w is not None and w["until"] is not None and w["until"] < C.now().date(),
               all_people=[{"id": p.get_id(), "name": W.name(p), "title": p["title"] or ""} for p in
                           sorted(W.active_people(cx.company), key=lambda p: W.name(p).lower()) if p != e],
               all_docs=[{"id": p.get_id(), "title": p["title"]} for p in app_tables.policies.search(tables.order_by("title"), company=cx.company)])
    return C.ok(**out)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def save_first_week(emp_id, data, until=None):
    cx = W.ctx()
    e = W.emp_in(cx, emp_id)
    if e is None or not _may(cx, e) or e == cx.emp:
        return C.fail("Only their managers and HR can change this page.")
    start = _opens(e)
    end = Leave._date(until) or start + dt.timedelta(days=7)
    if end > start + dt.timedelta(days=MAX_AFTER):
        return C.fail("The private address can stay open up to %d days after the start, or from today if they already started." % MAX_AFTER)
    vals = dict(data=_clean(cx, data), until=end, by_name=cx.name, updated=C.now())
    w = _row(cx, e)
    if w is None:
        w = app_tables.welcomes.add_row(company=cx.company, employee=e, is_demo=bool(e["is_demo"]), **vals)
    else:
        w.update(**vals)
    return C.ok(until=C.iso(end), page=_page(cx.company, e, vals["data"]))


@anvil.server.callable(require_user=True)
@tables.in_transaction
def first_week_link(emp_id, action="create"):
    cx = W.ctx()
    e = W.emp_in(cx, emp_id)
    if e is None or not _may(cx, e) or e == cx.emp:
        return C.fail("Only their managers and HR can share this page.")
    w = _row(cx, e)
    if w is None:
        return C.fail("Save the page first.")
    if action == "off":
        w["token"] = None
    else:
        if w["until"] is not None and w["until"] < C.now().date():
            return C.fail("The page has ended. Choose a later last day first.")
        w.update(token=_secrets.token_urlsafe(24), opened_on=None)
        Access.log(cx.company, cx.me, "link", "Made a first week address for %s" % W.name(e))
    return C.ok(key=w["token"])


@anvil.server.callable
def welcome_page(key):
    """The private address. The key is all that is asked for; the page ends by itself."""
    w = app_tables.welcomes.get(token=key) if isinstance(key, str) and len(key) >= 24 else None
    today = C.now().date()
    if w is None or w["employee"] is None or w["until"] is None or w["until"] < today or W.has_left(w["employee"]):
        return C.fail("This page has ended, or its address was replaced. Ask the person who sent it to you.")
    if w["opened_on"] is None:
        w["opened_on"] = today
    cx = W.Ctx(None, w["company"], None, None)
    return C.ok(page=_page(w["company"], w["employee"], _clean(cx, w["data"])), until=C.iso(w["until"]))
