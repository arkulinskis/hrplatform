"""Québec leave rules, off until a company turns them on: vacation by length of service and the paid statutory holidays, each rule
with its official source and the day it was read. It compares and offers; no balance and no holiday changes until HR presses a button.

Information, not legal advice. Only Québec's general rules (Act respecting labour standards): not other provinces, not federally
regulated employers, not decrees, collective agreements or the clothing industry. What the sources leave open is said to be open."""
import datetime as dt

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Workspace as W
from . import Dates, Leave

CHECKED = "2026-12-26"
_B = "https://www.cnesst.gouv.qc.ca/en/"
_G = _B + "node/1147646/interpretation-guide/act-respecting-labour-standards/chapter-iv-larbour-standards-section-391-97/division-iv-annual-leave-pay-section-66-77/"
VAC, HOL, LIST = _B + "working-conditions/leave/annual-vacation", _B + "working-conditions/leave/statutory-holidays", _B + "working-conditions/leave/statutory-holidays/list-paid-statutory-holidays"
RULES = [
    ("The year that counts", "Usually 1 May to 30 April. An employer, decree or collective agreement can set other dates.", _G + "section-66", "CNESST, section 66"),
    ("Less than 1 year of service on 30 April", "1 day for each full month, up to 2 weeks.", VAC, "CNESST, annual vacation"),
    ("1 year, but less than 3", "2 weeks in a row.", _G + "section-68", "CNESST, section 68"),
    ("3 years or more", "3 weeks in a row.", _G + "section-69", "CNESST, section 69"),
    ("Vacation pay", "4% of the year's gross wages, 6% from 3 years of service. This app doesn't calculate it: your payroll does.", VAC, "CNESST, annual vacation"),
    ("When it is taken", "Within 12 months after the year that counts. Moving it to a later year is only possible in some cases.", VAC, "CNESST, annual vacation"),
    ("A third week without pay", "Someone entitled to 2 weeks can ask for an extra week without pay, and the employer must grant it.", VAC, "CNESST, annual vacation"),
    ("Paid statutory holidays", "Eight days a year, listed below. Conditions apply, for example being at work the day before and after.", LIST, "CNESST, list of paid holidays"),
    ("Pay for a holiday", "1/20 of the wages of the 4 full weeks before the week of the holiday. This app doesn't calculate it.", HOL, "CNESST, statutory holidays"),
]
OPEN = ["June 24 has its own act with special rules, for example when it falls on a day someone doesn't work. The app only shows the date.",
        "The sources speak in weeks. The app counts a week as 5 working days, so check people who work fewer days a week yourself.",
        "Service must be uninterrupted. The app only knows the start date, not earlier jobs with you or long absences."]


# ------------------------------------------------------------------------------------------- the calendar
def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e, g = b // 4, b % 4, (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    x = h + m - 7 * n + 114
    return dt.date(y, x // 31, x % 31 + 1)


def _monday(d, n):
    first = d + dt.timedelta(days=(7 - d.weekday()) % 7)
    return first + dt.timedelta(days=7 * (n - 1))


def holidays(y, spring="friday"):
    patriots = dt.date(y, 5, 24)
    patriots -= dt.timedelta(days=patriots.weekday())
    canada = dt.date(y, 7, 1)
    return [(dt.date(y, 1, 1), "New Year's Day"),
            (easter(y) - dt.timedelta(days=2), "Good Friday") if spring != "monday" else (easter(y) + dt.timedelta(days=1), "Easter Monday"),
            (patriots, "National Patriots' Day"), (dt.date(y, 6, 24), "Quebec National Holiday"),
            (canada if canada.weekday() != 6 else dt.date(y, 7, 2), "Canada Day"), (_monday(dt.date(y, 9, 1), 1), "Labour Day"),
            (_monday(dt.date(y, 10, 1), 2), "Thanksgiving"), (dt.date(y, 12, 25), "Christmas Day")]


# ------------------------------------------------------------------------------------------- vacation by service
def _full_months(a, b):
    """Full months from day a up to (not including) day b."""
    n = (b.year - a.year) * 12 + b.month - a.month - (1 if b.day < a.day else 0)
    return max(0, n)


def minimum(start, year):
    """(working days, service text) earned in the reference year that ends on 30 April of this year."""
    end = dt.date(year, 5, 1)
    if start is None or start >= end:
        return 0, "starts later"
    months = _full_months(start, end)
    if months >= 36:
        return 15, "%d years" % (months // 12)
    if months >= 12:
        return 10, "%d %s" % (months // 12, "year" if months < 24 else "years")
    return min(10, months), "%d full %s" % (months, "month" if months == 1 else "months")


def _set(company):
    return dict((company["settings"] or {}).get("quebec") or {})


def _kind(company, s):
    kinds = [t for t in app_tables.leave_types.search(tables.order_by("order"), company=company) if t["allowance"]]
    return next((t for t in kinds if t.get_id() == s.get("type_id")), None) or \
        next((t for t in kinds if "vacation" in Dates.plain(t["name"]) or "vacances" in Dates.plain(t["name"])), None), kinds


def _people(cx, t):
    year, out = C.now().year, []
    for e in sorted(W.active_people(cx.company), key=lambda e: W.name(e).lower()):
        if e["employment_type"] == "Contractor" or W.has_left(e):
            continue
        days, service = minimum(e["start_date"], year)
        nxt, _ = minimum(e["start_date"], year + 1)
        b = next(x for x in Leave.balances(e, year) if x["type_id"] == t.get_id())
        gives = b["base"] + b["adjusted"]   # days brought from last year are not this year's vacation
        # corrections that count days taken before an import are not a smaller right to vacation
        gives += -sum(a["days"] for a in app_tables.leave_adjustments.search(employee=e, leave_type=t, year=year)
                      if a["batch"] and (a["reason"] or "").startswith(("Taken before", "Carried over")))
        out.append({"id": e.get_id(), "name": W.name(e), "service": service, "minimum": days, "gives": round(gives, 2), "gap": max(0, round(days - gives, 2)),
                    "next": nxt, "part": e["employment_type"] == "Part-time"})
    return out


@anvil.server.callable(require_user=True)
def quebec_overview():
    cx = W.ctx()
    W.require_admin(cx)
    s = _set(cx.company)
    today = C.now().date()
    out = {"on": bool(s.get("on")), "spring": s.get("spring") or "friday", "checked": CHECKED, "open": OPEN, "year": today.year,
           "rules": [{"title": a, "text": b, "url": u, "source": n} for a, b, u, n in RULES], "contractors":
           len([e for e in W.active_people(cx.company) if e["employment_type"] == "Contractor"])}
    if not out["on"]:
        return C.ok(**out)
    t, kinds = _kind(cx.company, s)
    out["types"] = [{"id": x.get_id(), "name": x["name"]} for x in kinds]
    out["type_id"] = t.get_id() if t is not None else None
    out["people"] = _people(cx, t) if t is not None else []
    have = {h["date"]: h["name"] for h in app_tables.holidays.search(company=cx.company)}
    out["holidays"] = [{"date": d.isoformat(), "name": n, "have": have.get(d) or ""} for y in (today.year, today.year + 1)
                       for d, n in holidays(y, out["spring"]) if d >= today]
    return C.ok(**out)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def quebec_set(on, spring="friday", type_id=None):
    """Turn the comparison on or off, choose the spring holiday and which type is vacation. Changes no balance."""
    cx = W.ctx()
    W.require_admin(cx)
    s = dict(cx.company["settings"] or {})
    t = W.row_in(cx, app_tables.leave_types, type_id) if type_id else None
    s["quebec"] = {"on": bool(on), "spring": "monday" if spring == "monday" else "friday",
                   "type_id": t.get_id() if t is not None else (s.get("quebec") or {}).get("type_id")}
    cx.company["settings"] = s
    W.log(cx.company, cx.me, "system", "Québec leave rules", "", "On" if on else "Off", cx.name)
    return C.ok()


@anvil.server.callable(require_user=True)
@tables.in_transaction
def quebec_holidays():
    """Add the statutory holidays that are missing from today to the end of next year."""
    cx = W.ctx()
    W.require_admin(cx)
    s, today = _set(cx.company), C.now().date()
    if not s.get("on"):
        return C.fail("Turn the Québec rules on first.")
    have = {h["date"] for h in app_tables.holidays.search(company=cx.company)}
    new = [(d, n) for y in (today.year, today.year + 1) for d, n in holidays(y, s.get("spring")) if d >= today and d not in have]
    app_tables.holidays.add_rows([dict(company=cx.company, name=n, date=d, is_demo=False) for d, n in new])
    return C.ok(added=len(new))


@anvil.server.callable(require_user=True)
@tables.in_transaction
def quebec_raise(emp_ids):
    """For the people HR picked: a correction that brings this year's vacation up to the minimum."""
    cx = W.ctx()
    W.require_admin(cx)
    s = _set(cx.company)
    t, _ = _kind(cx.company, s)
    if not s.get("on") or t is None:
        return C.fail("Turn the Québec rules on first.")
    want = set(emp_ids if isinstance(emp_ids, list) else [])
    n, year = 0, C.now().year
    for p in _people(cx, t):
        if p["id"] in want and p["gap"] > 0:
            e = W.emp_in(cx, p["id"])
            why = "Québec minimum for %s of service: %d days" % (p["service"], p["minimum"])
            app_tables.leave_adjustments.add_row(company=cx.company, employee=e, leave_type=t, year=year, days=p["gap"], reason=why,
                                                 by_name=cx.name, created=C.now(), is_demo=bool(e["is_demo"]))
            W.log(cx.company, e, "time", "%s balance %d" % (t["name"], year), "", "%+g days: %s" % (p["gap"], why), cx.name)
            n += 1
    if not n:
        return C.fail("Nobody you picked is below the minimum.")
    return C.ok(raised=n)
