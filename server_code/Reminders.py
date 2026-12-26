"""Dates to watch: end of probation, work permits, certificates, training renewals. A kind, a short name and a date: never a
document, a number or a reason. HR sees everyone's; a manager sees those of the people below them. The person themselves does
not see them, and nobody gets an email: they show on Home when somebody opens the app, and in a private calendar address."""
import datetime as dt
import secrets as _secrets

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Workspace as W
from . import Access, Leave

FEED_PATH = "/dates"
KINDS = {"probation": "End of probation", "permit": "Work permit", "certificate": "Certificate", "training": "Training", "other": "Other date"}
WARN = [7, 14, 30, 60, 90]


def can_see(cx, e):
    return cx.is_admin or W.is_above(cx.emp, e)


def _may(cx):
    return cx.is_admin or W.is_manager(cx)


def _dict(r, today=None):
    e, today = r["employee"], today or C.now().date()
    left = (r["due"] - today).days
    return {"id": r.get_id(), "person": W.name(e), "person_id": e.get_id(), "kind": r["kind"], "label": r["label"] or KINDS.get(r["kind"], ""),
            "kind_label": KINDS.get(r["kind"], ""), "due": C.iso(r["due"]), "warn": r["warn"] or 30, "in": left,
            "soon": left <= (r["warn"] or 30), "done": C.iso(r["done_on"]), "done_by": r["done_by"] or ""}


def _rows(cx, open_only=True):
    kw = {"done_on": None} if open_only else {}
    seen: dict = {}
    out = []
    for r in app_tables.reminders.search(tables.order_by("due"), company=cx.company, **kw):
        e = r["employee"]
        if e is None or r["due"] is None or W.has_left(e):
            continue
        k = e.get_id()
        if k not in seen:
            seen[k] = can_see(cx, e)
        if seen[k]:
            out.append(r)
    return out


def due_for(cx):
    """For Home: dates inside their warning time, for the person's direct manager and HR."""
    if not _may(cx):
        return []
    return [d for d in (_dict(r) for r in _rows(cx)) if d["soon"]]


@anvil.server.callable(require_user=True)
def dates_overview():
    cx = W.ctx()
    if not _may(cx):
        return C.fail("Dates to watch are for HR and managers.")
    rows = _rows(cx, False)
    today = C.now().date()
    people = sorted([e for e in W.active_people(cx.company) if can_see(cx, e)], key=lambda e: W.name(e).lower())
    has = {r["employee"].get_id() for r in rows if r["kind"] == "probation"}
    new = [{"id": e.get_id(), "name": W.name(e), "start": C.iso(e["start_date"])} for e in people
           if e["start_date"] is not None and e["start_date"] >= today - dt.timedelta(days=90) and e.get_id() not in has and e != cx.me]
    return C.ok(open=[_dict(r) for r in rows if r["done_on"] is None],
                done=[_dict(r) for r in sorted((r for r in rows if r["done_on"] is not None), key=lambda r: r["done_on"], reverse=True)][:20],
                people=[{"id": e.get_id(), "name": W.name(e), "start": C.iso(e["start_date"])} for e in people if e != cx.emp],
                fresh=new[:10], kinds=[{"key": k, "label": v} for k, v in KINDS.items()], warn=WARN,
                feed=_feed_url(cx.me) if not cx.viewing_as else None, own=not cx.viewing_as)


def _mine(cx, rid):
    r = W.row_in(cx, app_tables.reminders, rid)
    return r if r is not None and r["employee"] is not None and can_see(cx, r["employee"]) else None


@anvil.server.callable(require_user=True)
@tables.in_transaction
def save_date(date_id, emp_id, kind, label, due, warn=30):
    cx = W.ctx()
    e = W.emp_in(cx, emp_id)
    if e is None or not can_see(cx, e):
        return C.fail("You can set dates for the people who report to you.")
    on = Leave._date(due)
    if on is None:
        return C.fail("Choose the date.")
    if not dt.date(2000, 1, 1) <= on <= C.now().date() + dt.timedelta(days=366 * 15):
        return C.fail("That date looks wrong.")
    kind = kind if kind in KINDS else "other"
    label = C.text(label, 60)
    if kind == "other" and len(label) < 2:
        return C.fail("Say what the date is for.")
    vals: dict = dict(employee=e, kind=kind, label=label, due=on, warn=warn if warn in WARN else 30)
    if date_id:
        r = _mine(cx, date_id)
        if r is None:
            return C.fail("That date isn't here any more.")
        r.update(**vals)
    else:
        r = app_tables.reminders.add_row(company=cx.company, by_name=cx.name, created=C.now(), is_demo=False, **vals)
    return C.ok(date=_dict(r))


@anvil.server.callable(require_user=True)
@tables.in_transaction
def finish_date(date_id, next_due=None):
    """Done. For a renewal, next_due keeps watching: a new line with the new date."""
    cx = W.ctx()
    r = _mine(cx, date_id)
    if r is None:
        return C.fail("That date isn't here any more.")
    if r["done_on"] is not None:
        return C.fail("%s already ticked this off." % (r["done_by"] or "Someone"))
    on = Leave._date(next_due) if next_due else None
    if next_due and (on is None or on <= r["due"]):
        return C.fail("The new date must be after the old one.")
    r.update(done_on=C.now().date(), done_by=cx.name)
    if on is not None:
        app_tables.reminders.add_row(company=cx.company, employee=r["employee"], kind=r["kind"], label=r["label"], due=on, warn=r["warn"],
                                     by_name=cx.name, created=C.now(), is_demo=bool(r["is_demo"]))
    return C.ok()


@anvil.server.callable(require_user=True)
def delete_date(date_id):
    cx = W.ctx()
    r = _mine(cx, date_id)
    if r is not None:
        r.delete()
    return C.ok()


def _feed_url(e):
    return "%s%s?key=%s" % ((anvil.server.get_api_origin() or "").rstrip("/"), FEED_PATH, e["remind_token"]) if e["remind_token"] else None


@anvil.server.callable(require_user=True)
def dates_link(action="create"):
    """A private calendar address of its own: the time off address is often shared with colleagues, these dates must not be."""
    cx = W.ctx()
    if cx.viewing_as:
        return C.fail("Calendar addresses are personal. Go back to yourself first.")
    if not _may(cx):
        return C.fail("Dates to watch are for HR and managers.")
    if action == "off":
        cx.me["remind_token"] = None
    else:
        cx.me["remind_token"] = _secrets.token_urlsafe(24)
        Access.log(cx.company, cx.me, "link", "Made a private address for dates to watch")
    return C.ok(feed=_feed_url(cx.me))


@anvil.server.http_endpoint(FEED_PATH, methods=["GET"], enable_cors=False)
def dates_feed(key="", **kw):
    me = app_tables.employees.get(remind_token=key) if isinstance(key, str) and len(key) >= 24 else None
    if me is None or W.has_left(me):
        return anvil.server.HttpResponse(404, "This address doesn't work any more.", {"Content-Type": "text/plain"})
    cx = W.Ctx(me["user"], me["company"], me, me)   # what this person may see today, asked again at every visit
    events = []
    for r in _rows(cx) if _may(cx) else []:
        d = _dict(r)   # a work permit says something about a person: other calendars only get "a date to check"
        what = "a date to check" if d["kind"] in ("permit", "other") else d["kind_label"].lower()
        a = r["due"]
        uid = "date-" + "".join(ch if ch.isalnum() else "-" for ch in d["id"]).strip("-")
        events.append((uid, a, a, "%s: %s" % (d["person"], what)))
        early = a - dt.timedelta(days=int(d["warn"]))
        events.append((uid + "-early", early, early, "In %d days, %s: %s" % (d["warn"], d["person"], what)))
    return Leave.calendar_reply("Dates to watch", events)
