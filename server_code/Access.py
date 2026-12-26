"""Security and access review (HR admins): who can see what, sign-ins and exports, and a yearly review that is signed off.

Three rules:
  - "Who can see what" is worked out by asking the app's own permission functions, person by person (RULES below calls
    W.full, W.can_private, Leave, Perform, Fields ...). There is no written table that could go out of date.
  - The log (table access_log) has no function that changes or deletes a line: nobody in the company can, HR included.
    Lines older than KEEP_DAYS are deleted, by date only, when someone next opens the company's workspace.
  - A line holds who, when and what kind of thing. No address, device or place, and never the suggestion box (Suggest).
"""
import csv
import datetime as dt
import io
import typing

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables
import anvil.tables.query as q

from . import common as C

KEEP_DAYS = 400
REVIEW_DAYS = 365
FIRST_REVIEW_DAYS = 30
KINDS = {"signin": "Sign-in", "refused": "Refused", "export": "Export", "file": "File", "preview": "Preview", "link": "Address",
         "review": "Review"}


# ------------------------------------------------------------------------------------------- writing
def log(company, person, kind, what=""):
    now = C.now()
    if company["log_since"] is None:
        company["log_since"] = now.date()
    app_tables.access_log.add_row(company=company, person=person, kind=kind, what=C.text(what, 300), when=now)


def seen(company, person, kind="signin"):
    """One line per browser session: the first time the server sees this person. Called by W.ctx(), so no page can skip it."""
    mark = "%s:%s" % (kind, person.get_id())
    if anvil.server.session.get("in_as") == mark:
        return
    typing.cast(dict, anvil.server.session)["in_as"] = mark
    minute = C.now() - dt.timedelta(seconds=60)   # a page that starts with two calls at once is one sign-in
    if len(app_tables.access_log.search(person=person, kind=kind, when=q.greater_than(minute))) == 0:
        log(company, person, kind, "Signed in, or came back on a remembered device" if kind == "signin"
            else "Tried to open the workspace after their last day")
    tidy(company)


def tidy(company):
    for r in app_tables.access_log.search(company=company, when=q.less_than(C.now() - dt.timedelta(days=KEEP_DAYS))):
        r.delete()


# ------------------------------------------------------------------------------------------- who can see what
def _as(company, viewer):
    from . import Workspace as W
    return W.Ctx(viewer["user"], company, viewer, viewer)


def _review_like(e, kind, closed):
    """The shape Perform's own rule reads, for a submitted review nobody has to have written yet."""
    return {"reviewer": e if kind == "self" else e["manager"], "employee": e, "status": "submitted", "kind": kind,
            "cycle": {"status": "closed" if closed else "open"}}


def _hr_only(cx):
    from . import Workspace as W
    try:
        W.require_admin(cx)
        return True
    except anvil.server.PermissionDenied:
        return False


def rules(company):
    """[(label, does this viewer see it on this person? (cx, person, what the server sends))]"""
    from . import Workspace as W, Perform, Fields, Reminders, Signing
    out = [
        ("Name, job, team, manager, start date, work email", lambda cx, e, d: "title" in d),
        ("Birthday, day and month", lambda cx, e, d: "birthday_day" in d or "birthday" in d),
        ("Personal details: address, phone, birth year, emergency contact", lambda cx, e, d: "address" in d),
        ("Pay", lambda cx, e, d: "pay_rate" in d),
        ("Type of time off, notes on requests, balances", lambda cx, e, d: W.can_team(cx, e)),
        ("Goals", lambda cx, e, d: W.can_team(cx, e)),
        ("A planned last day", lambda cx, e, d: W.can_team(cx, e)),
        ("Files, equipment and change history", lambda cx, e, d: W.can_private(cx, e)),
        ("Signed documents", lambda cx, e, d: Signing.can_see(cx, e)),
        ("Their own review, once handed in", lambda cx, e, d: Perform._can_read_review(cx, _review_like(e, "self", False))),
        ("Their manager's review, while the cycle is open", lambda cx, e, d: Perform._can_read_review(cx, _review_like(e, "manager", False))),
        ("Their manager's review, after it closes", lambda cx, e, d: Perform._can_read_review(cx, _review_like(e, "manager", True))),
        ("Probation, permit and renewal dates", lambda cx, e, d: Reminders.can_see(cx, e)),
        ("HR notes, and changes planned for later", lambda cx, e, d: "hr_notes" in d and "planned" in d),
        ("Reports, exports, payroll files, this page", lambda cx, e, d: _hr_only(cx)),
    ]
    for f in Fields.all_fields(company):
        out.append(("Your own field: " + f["label"], lambda cx, e, d, f=f: Fields.can_see(cx, e, f)))
    return out


def matrix(company, e):
    """For one person: each kind of data and the people who can see it, each of them asked through the real rules."""
    from . import Workspace as W
    people = W.active_people(company)
    above = [m for m in W.chain(e) if m["status"] != "terminated"]
    hr = [p for p in people if p["role"] == "admin" and p != e]
    special = [e] + [m for m in above if m not in hr] + hr
    other = next((p for p in people if p not in special), None)   # someone with no tie to this person
    asked = [(v, _as(company, v)) for v in special + ([other] if other is not None else [])]
    sent = [(v, cx, W.full(e, cx)) for v, cx in asked]
    out = []
    for label, rule in rules(company):
        yes = [v for v, cx, d in sent if rule(cx, e, d)]
        if other is not None and other in yes:
            out.append({"label": label, "who": "Everyone in the company", "wide": True, "names": []})
            continue
        names = [("HR: " if v in hr else "Manager: " if v in above else "") + W.name(v) + (" (that's them)" if v == e else "") for v in yes]
        out.append({"label": label, "who": "" if names else "Nobody", "wide": False, "names": names})
    return out


# ------------------------------------------------------------------------------------------- the page
def _line(r):
    from . import Workspace as W
    return {"when": C.iso(r["when"]), "who": W.name(r["person"]) if r["person"] is not None else "Someone no longer here",
            "kind": r["kind"], "label": KINDS.get(r["kind"], r["kind"]), "what": r["what"] or ""}


def _reviews(company):
    return app_tables.access_reviews.search(tables.order_by("when", ascending=False), company=company)


def review_due(company):
    """The day the next review is due: a year after the last one, or a month after the workspace started."""
    last = next(iter(_reviews(company)), None)
    if last is not None:
        return last["when"].date() + dt.timedelta(days=REVIEW_DAYS)
    made = company["created"]
    return (made.date() if made is not None else C.now().date()) + dt.timedelta(days=FIRST_REVIEW_DAYS)


def _facts(company):
    """Everything a reviewer has to look at, read from the database now."""
    from . import Workspace as W
    today = C.now().date()
    people = W.active_people(company)
    last: dict = {}
    for r in app_tables.access_log.search(tables.order_by("when"), company=company, kind="signin"):
        if r["person"] is not None:
            last[r["person"].get_id()] = C.iso(r["when"])
    below: dict = {}
    for p in people:
        for m in W.chain(p):
            below[m.get_id()] = below.get(m.get_id(), 0) + 1

    def who(p, sub):
        return {"id": p.get_id(), "name": W.name(p), "sub": sub, "last": last.get(p.get_id()), "account": p["user"] is not None}
    links = []
    for p in people:
        if p["feed_token"]:
            links.append({"what": "Time off calendar address", "who": W.name(p), "note": "names and dates off, for whoever has the address"})
        if p["remind_token"]:
            links.append({"what": "Dates to watch, calendar address", "who": W.name(p), "note": "end of probation and renewals of their people"})
        if p["invite_code"]:
            links.append({"what": "Invite not used yet", "who": W.name(p), "note": "whoever opens it first becomes this person here"})
    if company["board_token"]:
        links.append({"what": "Who's away screen", "who": "Company", "note": "first names, for whoever has the address"})
    for w in app_tables.welcomes.search(company=company):
        if w["token"] and w["employee"] is not None and w["until"] is not None and w["until"] >= today:
            links.append({"what": "First week page", "who": W.name(w["employee"]), "note": "ends %s" % w["until"].isoformat()})
    since = C.now() - dt.timedelta(days=REVIEW_DAYS)
    exports = app_tables.access_log.search(company=company, kind="export", when=q.greater_than(since))
    roles = [W.change_dict(r) for r in app_tables.changes.search(tables.order_by("when", ascending=False), company=company, field="Access")
             if r["when"] is not None and r["when"] > since]
    return {"admins": [who(p, p["title"] or "") for p in people if p["role"] == "admin"],
            "managers": sorted([who(p, "sees pay, time off and goals of %d %s" % (below[p.get_id()], "person" if below[p.get_id()] == 1 else "people"))
                                for p in people if below.get(p.get_id()) and p["role"] != "admin"], key=lambda x: x["name"].lower()),
            "links": links, "exports": len(exports), "roles": roles[:40],
            "left": len([p for p in app_tables.employees.search(company=company) if W.has_left(p) and p["user"] is not None])}


CHECKS = [("admins", "Everyone listed as HR admin still needs it"), ("managers", "The managers are the right people, with the right teams"),
          ("links", "Every open address and invite is still wanted"), ("exports", "I looked through the exports and know why they were made"),
          ("roles", "The access changes of the past year were intended")]


@anvil.server.callable(require_user=True)
def access_overview():
    from . import Workspace as W
    cx = W.ctx()
    W.require_admin(cx)
    tidy(cx.company)
    today, due = C.now().date(), review_due(cx.company)
    d = _facts(cx.company)
    people = sorted(W.active_people(cx.company), key=lambda e: W.name(e).lower())
    pick = next((e for e in people if e["manager"] is not None and e["role"] != "admin"), people[0])
    d.update(since=C.iso(cx.company["log_since"]), keep_days=KEEP_DAYS, due=due.isoformat(), is_due=due <= today,
             checks=[{"key": k, "label": label} for k, label in CHECKS], can_sign=not cx.viewing_as,
             people=[{"id": e.get_id(), "name": W.name(e)} for e in people], pick=pick.get_id(),
             reviews=[{"when": C.iso(r["when"]), "by": r["by_name"], "note": r["note"] or "", "facts": dict(r["facts"] or {})}
                      for r in _reviews(cx.company)[:20]])
    return d


@anvil.server.callable(require_user=True)
def access_matrix(emp_id):
    from . import Workspace as W
    cx = W.ctx()
    W.require_admin(cx)
    e = W.emp_in(cx, emp_id)
    if e is None:
        return C.fail("That person isn't in your company.")
    return C.ok(name=W.name(e), rows=matrix(cx.company, e))


@anvil.server.callable(require_user=True)
def access_lines(kind="", start=0):
    """The log, newest first, 50 lines at a time."""
    from . import Workspace as W
    cx = W.ctx()
    W.require_admin(cx)
    kw = {"kind": kind} if kind in KINDS else {}
    rows = app_tables.access_log.search(tables.order_by("when", ascending=False), company=cx.company, **kw)
    a = max(0, int(start or 0)) if str(start or 0).isdigit() else 0
    return {"items": [_line(r) for r in rows[a:a + 50]], "total": len(rows), "start": a,
            "kinds": [{"key": k, "label": v} for k, v in KINDS.items()]}


@anvil.server.callable(require_user=True)
def access_csv():
    """The whole log as CSV. This is an export too, so it is in the log."""
    from . import Workspace as W
    cx = W.ctx()
    W.require_admin(cx)
    log(cx.company, cx.me, "export", "The access log (CSV)")
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["When (UTC)", "Who", "Kind", "What"])
    from .Reports import _safe
    for r in app_tables.access_log.search(tables.order_by("when", ascending=False), company=cx.company)[:20000]:
        x = _line(r)
        out.writerow([x["when"][:19].replace("T", " "), _safe(x["who"]), x["label"], _safe(x["what"])])
    return C.ok(csv=buf.getvalue(), name=cx.company["slug"] + "-access-log.csv")


@anvil.server.callable(require_user=True)
def access_sign_off(checks, note=""):
    """Sign the yearly review: every point ticked, with the numbers as they were. A signed review can't be changed."""
    from . import Workspace as W
    cx = W.ctx()
    W.require_admin(cx)
    if cx.viewing_as:
        return C.fail("A review is signed in your own name. Go back to yourself first.")
    if not isinstance(checks, list) or any(k not in checks for k, _ in CHECKS):
        return C.fail("Tick every point first. If one isn't right yet, fix it and come back.")
    f = _facts(cx.company)
    facts = {"admins": [a["name"] for a in f["admins"]], "managers": len(f["managers"]), "links": len(f["links"]),
             "exports": f["exports"], "roles": len(f["roles"])}
    app_tables.access_reviews.add_row(company=cx.company, by=cx.me, by_name=W.name(cx.me), when=C.now(),
                                      checks=[label for _, label in CHECKS], note=C.text(note, 1000, True), facts=facts)
    log(cx.company, cx.me, "review", "Signed the yearly access review")
    return C.ok(due=review_due(cx.company).isoformat())
