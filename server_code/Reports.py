"""HR reports (HR admins): headcount by team/location/type, headcount trend, hires and leavers, turnover, tenure,
time off taken, hiring funnel, eNPS; CSV exports of the people list and a payroll export for any period."""
import csv
import datetime as dt
import io

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Workspace as W
from . import Perform
from . import AsOf


def _month_ends(today, n=12):
    out, d = [], today.replace(day=1)
    for _ in range(n):
        out.append(d)
        d = (d - dt.timedelta(days=1)).replace(day=1)
    return list(reversed(out))


def _employed_on(e, day):
    s, end = e["start_date"], e["end_date"]
    return s is not None and s <= day and (end is None or end >= day)


def _counts(rows, key):
    out: dict = {}
    for e in rows:
        k = e[key] or "Not set"
        out[k] = out.get(k, 0) + 1
    return [{"label": k, "value": v} for k, v in sorted(out.items(), key=lambda kv: (-kv[1], kv[0]))]


@anvil.server.callable(require_user=True)
def get_reports():
    cx = W.ctx()
    W.require_admin(cx)
    W.settle(cx.company)
    today = C.now().date()
    every = list(app_tables.employees.search(company=cx.company))
    current = [e for e in every if e["status"] in ("active", "leave")]
    months = _month_ends(today)
    trend, hires, exits = [], [], []
    for m in months:
        nxt = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        last = min(nxt - dt.timedelta(days=1), today)
        label = m.strftime("%b")
        trend.append({"label": label, "value": len([e for e in every if _employed_on(e, last)])})
        hires.append({"label": label, "value": len([e for e in every if e["start_date"] and m <= e["start_date"] < nxt])})
        exits.append({"label": label, "value": len([e for e in every if e["end_date"] and m <= e["end_date"] < nxt
                                                    and e["end_date"] <= today])})
    year_ago = today - dt.timedelta(days=365)
    leavers = [e for e in every if e["end_date"] and year_ago <= e["end_date"] <= today]
    avg = (sum(t["value"] for t in trend) / len(trend)) if trend else 0
    regretted = len([e for e in leavers if (e["termination"] or {}).get("regretted")])
    tenure = {"< 1 year": 0, "1-2 years": 0, "2-5 years": 0, "5+ years": 0}
    for e in current:
        yrs = (today - e["start_date"]).days / 365.25 if e["start_date"] else 0
        key = "< 1 year" if yrs < 1 else "1-2 years" if yrs < 2 else "2-5 years" if yrs < 5 else "5+ years"
        tenure[key] += 1
    taken: dict = {}
    for r in app_tables.leave_requests.search(company=cx.company, status="approved"):
        if r["start"] is not None and r["start"].year == today.year and r["leave_type"] is not None:
            taken[r["leave_type"]["name"]] = taken.get(r["leave_type"]["name"], 0) + (r["days"] or 0)
    from . import Hiring
    cands = app_tables.candidates.search(company=cx.company)
    funnel = [{"label": Hiring.STAGE_LABELS[s], "value": len([c for c in cands if c["stage"] == s])}
              for s in Hiring.STAGES if s != "rejected"]
    pulse = []
    for s in app_tables.surveys.search(company=cx.company):
        scores = [a["score"] or 0 for a in app_tables.survey_answers.search(survey=s)]
        if len(scores) >= Perform.MIN_ANSWERS:
            pulse.append({"label": s["created"].strftime("%b %Y") if s["created"] else "", "value": Perform.enps(scores),
                          "n": len(scores), "when": C.iso(s["created"])})
    pulse.sort(key=lambda x: x["when"] or "")
    return {"headcount": len(current), "trend": trend, "hires": hires, "exits": exits,
            "by_department": _counts(current, "department"), "by_location": _counts(current, "location"),
            "by_type": _counts(current, "employment_type"),
            "turnover": round(100.0 * len(leavers) / avg, 1) if avg else 0.0, "leavers": len(leavers),
            "regretted": regretted, "new_hires_12m": sum(h["value"] for h in hires),
            "tenure": [{"label": k, "value": v} for k, v in tenure.items()],
            "time_off": [{"label": k, "value": v} for k, v in sorted(taken.items(), key=lambda kv: -kv[1])],
            "funnel": funnel, "pulse": pulse, "currency": cx.company["currency"] or "CAD",
            "on_leave": len([e for e in current if e["status"] == "leave"]),
            "starting": len([e for e in every if e["status"] == "onboarding"])}


def _csv(rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    return buf.getvalue()


@anvil.server.callable(require_user=True)
def export_people_csv(include_pay=False):
    cx = W.ctx()
    W.require_admin(cx)
    head = ["First name", "Last name", "Preferred name", "Work email", "Title", "Department", "Location", "Manager",
            "Employment type", "Status", "Start date", "End date"]
    if include_pay:
        head += ["Pay rate", "Pay period", "Currency", "Pay effective"]
    from . import Fields
    own = Fields.all_fields(cx.company)
    head += [f["label"] for f in own]
    rows = [head]
    for e in sorted(app_tables.employees.search(company=cx.company), key=lambda e: W.name(e).lower()):
        r = [e["first_name"], e["last_name"], e["preferred_name"], e["work_email"], e["title"], e["department"],
             e["location"], W.name(e["manager"]) if e["manager"] is not None else "", e["employment_type"], e["status"],
             C.iso(e["start_date"]), C.iso(e["end_date"])]
        if include_pay:
            r += [e["pay_rate"], e["pay_period"], e["pay_currency"], C.iso(e["pay_effective"])]
        rows.append(r + [_safe(Fields.show(f, (e["custom"] or {}).get(f["id"]))) for f in own])
    return C.ok(csv=_csv(rows), name=cx.company["slug"] + "-people.csv", count=len(rows) - 1)


@anvil.server.callable(require_user=True)
def payroll_export(start, end):
    """One row per person employed in the period: pay, changes in the period, paid and unpaid days off."""
    cx = W.ctx()
    W.require_admin(cx)
    try:
        s, e_ = dt.date.fromisoformat(str(start)[:10]), dt.date.fromisoformat(str(end)[:10])
    except ValueError:
        return C.fail("Choose the first and last day of the pay period.")
    if e_ < s:
        return C.fail("The period ends before it starts.")
    from . import Leave
    tl = AsOf.Timeline(cx.company)
    day = min(e_, C.now().date()) if s <= C.now().date() else e_   # pay as it stood at the end of the period
    hol = Leave.holiday_dates(cx.company)
    rows = [["Employee", "Work email", "Department", "Status", "Start date", "End date", "Pay rate", "Pay period",
             "Currency", "Pay effective", "Paid days off", "Unpaid days off", "Changes in period"]]
    for emp in sorted(tl.people, key=lambda x: W.name(x).lower()):
        if emp["start_date"] is None or emp["start_date"] > e_ or (emp["end_date"] and emp["end_date"] < s):
            continue
        paid = unpaid = 0
        for r in app_tables.leave_requests.search(employee=emp, status="approved"):
            if r["start"] is None or r["end"] is None or r["end"] < s or r["start"] > e_:
                continue
            n = Leave.working_days(max(r["start"], s), min(r["end"], e_), hol) * (0.5 if r["part"] else 1)
            if r["leave_type"] is not None and r["leave_type"]["paid"] is False:
                unpaid += n
            else:
                paid += n
        changes = [c for c in app_tables.changes.search(employee=emp)
                   if c["kind"] in ("pay", "job", "status") and c["effective"] and s <= c["effective"] <= e_]
        rows.append([W.name(emp), emp["work_email"], tl.value(emp, "department", day), emp["status"],
                     C.iso(emp["start_date"]), C.iso(emp["end_date"]), tl.value(emp, "pay_rate", day),
                     tl.value(emp, "pay_period", day), tl.value(emp, "pay_currency", day),
                     C.iso(emp["pay_effective"]) if emp["pay_effective"] and emp["pay_effective"] <= day else "", paid, unpaid,
                     "; ".join("%s: %s -> %s (%s)" % (c["field"], c["old"], c["new"], C.iso(c["effective"]))
                               for c in changes)])
    return C.ok(csv=_csv(rows), name="%s-payroll-%s-to-%s.csv" % (cx.company["slug"], s.isoformat(), e_.isoformat()),
                count=len(rows) - 1)


# ------------------------------------------------------------------------------------------- build a report (any fields, any day)
FIELDS = [("name", "Name"), ("work_email", "Work email"), ("title", "Job title"), ("department", "Team"),
          ("location", "Location"), ("manager", "Manager"), ("employment_type", "Employment type"), ("status", "Status"),
          ("start_date", "Start date"), ("end_date", "Last day"), ("tenure", "Years here"), ("reports", "Direct reports"),
          ("pay", "Pay"), ("pay_year", "Pay a year")]
GROUPS = ["department", "location", "employment_type", "manager", "status"]
FILTERS = ["department", "location", "employment_type"]
FREE_SAVED = 1
MAX_SAVED = 40
STATUS_TEXT = {"active": "Active", "leave": "On leave"}


def _fields(company):
    from . import Fields, Leave
    out = [{"key": k, "label": label} for k, label in FIELDS]
    for t in Leave.types(company):
        if not t["unlimited"]:
            out.append({"key": "left:" + t["id"], "label": t["name"] + " days left"})
        out.append({"key": "used:" + t["id"], "label": t["name"] + " days taken"})
    return out + [{"key": "cf:" + f["id"], "label": f["label"]} for f in Fields.all_fields(company)]


def _own_groups(company):
    """The company's own fields it makes sense to group by."""
    from . import Fields
    return {"cf:" + f["id"]: f["label"] for f in Fields.all_fields(company) if f["type"] in ("choice", "yesno", "text")}


def _spec(company, spec):
    """A cleaned report definition: only known fields, groups and filters."""
    spec = spec if isinstance(spec, dict) else {}
    known = [f["key"] for f in _fields(company)]
    keys = [k for k in (spec.get("fields") or []) if k in known]
    keys = ["name"] + [k for k in dict.fromkeys(keys) if k != "name"]
    given = spec.get("filters")
    given = given if isinstance(given, dict) else {}
    return {"fields": keys[:24], "group": spec.get("group") if spec.get("group") in GROUPS or spec.get("group") in _own_groups(company) else "",
            "filters": {k: C.text(given.get(k), 60) for k in FILTERS if given.get(k)}}


def _saved(company):
    return [r for r in (company["settings"] or {}).get("reports", []) if isinstance(r, dict)]


def _keep(company, reports):
    s = dict(company["settings"] or {})
    s["reports"] = reports
    company["settings"] = s


@anvil.server.callable(require_user=True)
def report_options():
    """Fields, filter choices, saved reports and the oldest day worth asking for."""
    cx = W.ctx()
    W.require_admin(cx)
    from . import Lifetime
    every = list(app_tables.employees.search(company=cx.company))
    starts = [e["start_date"] for e in every if e["start_date"] is not None]
    today = C.now().date()

    def values(key):
        return sorted({e[key] for e in every if e[key]})
    return {"fields": _fields(cx.company), "groups": [{"key": g, "label": dict(FIELDS)[g]} for g in GROUPS]
            + [{"key": k, "label": v} for k, v in _own_groups(cx.company).items()],
            "filters": {k: values(k) for k in FILTERS}, "saved": _saved(cx.company), "today": today.isoformat(),
            "first": min(starts + [today]).isoformat(), "locked": not W.pack_unlocked(cx), "gate": Lifetime.gate_on(),
            "free_saved": FREE_SAVED}


@anvil.server.callable(require_user=True)
def run_report(spec, day=None):
    """The report as rows for the page and as CSV. A day before today needs the pack; today is free."""
    cx = W.ctx()
    W.require_admin(cx)
    W.settle(cx.company)
    today = C.now().date()
    on = AsOf.parse_day(day) if day else today
    if on is None:
        return C.fail("That date isn't a date.")
    if on > today:
        return C.fail("Choose today or a day in the past.")
    if on < today and not W.pack_unlocked(cx):
        return W.pack_locked("Reports on a past date")
    spec = _spec(cx.company, spec)
    from . import Fields, Leave
    own = [f for f in Fields.all_fields(cx.company) if "cf:" + f["id"] in spec["fields"] + [spec["group"]]]
    tl = AsOf.Timeline(cx.company)
    people = tl.employed(on)
    labels = {f["key"]: f["label"] for f in _fields(cx.company)}
    keys = spec["fields"]
    leave = any(k.startswith(("left:", "used:")) for k in keys)
    lt: list = []
    reqs: dict = {}
    adj: dict = {}
    if leave:   # read the tables once, not once per person
        lt = list(app_tables.leave_types.search(company=cx.company))
        for table, store in ((app_tables.leave_requests, reqs), (app_tables.leave_adjustments, adj)):
            for r in table.search(company=cx.company):
                if r["employee"] is not None:
                    store.setdefault(r["employee"].get_id(), []).append(r)
    team_of: dict = {}
    for e in people:
        m = tl.value(e, "manager", on)
        if m:
            team_of[m] = team_of.get(m, 0) + 1
    rows, groups = [], {}
    for e in sorted(people, key=lambda x: W.name(x).lower()):
        base = {f: tl.value(e, f, on) for f in ("title", "department", "location", "manager", "employment_type")}
        base["status"] = STATUS_TEXT.get(tl.status(e, on), "Active")
        if any(base[k] != v for k, v in spec["filters"].items()):
            continue
        yearly, cur = tl.yearly_pay(e, on)
        rate = tl.value(e, "pay_rate", on)
        base.update(name=W.name(e), work_email=e["work_email"] or "", start_date=C.iso(e["start_date"]) or "",
                    end_date=C.iso(e["end_date"]) or "",
                    tenure=round((on - e["start_date"]).days / 365.25, 1) if e["start_date"] else None,
                    reports=team_of.get(W.name(e), 0),
                    pay="" if rate is None else "%s %s per %s" % ("{:,.2f}".format(rate).replace(".00", ""), cur,
                                                                 tl.value(e, "pay_period", on) or "year"),
                    pay_year=round(yearly) if yearly is not None else None)
        for f in own:
            base["cf:" + f["id"]] = tl.custom(e, f, on)
        if leave:
            i = e.get_id()
            for b in Leave.balances(e, on.year, None if on == today else on, lt, reqs.get(i, []), adj.get(i, [])):
                base["left:" + b["type_id"]], base["used:" + b["type_id"]] = b["left"], b["used"]
        g = str(base.get(spec["group"]) or "Not set") if spec["group"] else ""
        rows.append({"id": e.get_id(), "group": g, "cells": [base.get(k) for k in keys]})
        t = groups.setdefault(g, {"name": g, "n": 0, "pay": {}})
        t["n"] += 1
        if yearly is not None and ("pay_year" in keys or "pay" in keys):
            t["pay"][cur] = t["pay"].get(cur, 0) + yearly
    if spec["group"]:
        rows.sort(key=lambda r: r["group"].lower())   # stable: names stay in order inside a group
    summary = [{"name": g["name"], "n": g["n"],
                "pay": " + ".join(AsOf.money(v, c) for c, v in sorted(g["pay"].items()))}
               for g in sorted(groups.values(), key=lambda g: (-g["n"], g["name"].lower()))]
    head = [labels[k] for k in keys]
    table = [head] + [[_safe(c) for c in r["cells"]] for r in rows]
    return C.ok(head=head, keys=keys, rows=rows, groups=summary if spec["group"] else [], count=len(rows),
                day=on.isoformat(), today=today.isoformat(), csv=_csv(table),
                name="%s-report-%s.csv" % (cx.company["slug"], on.isoformat()))


def _safe(v):
    """Text a spreadsheet would run as a formula is kept as text."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v


@anvil.server.callable(require_user=True)
def compare_days(a, b=None, include_pay=False):
    """Joined, left, moved and pay changes between two days."""
    cx = W.ctx()
    W.require_admin(cx)
    today = C.now().date()
    d1, d2 = AsOf.parse_day(a), AsOf.parse_day(b) if b else today
    if d1 is None or d2 is None:
        return C.fail("Choose both days.")
    if d2 > today:
        return C.fail("Choose today or a day in the past.")
    if d1 >= d2:
        return C.fail("The first day must be before the second one.")
    if not W.pack_unlocked(cx):
        return W.pack_locked("Comparing two dates")
    W.settle(cx.company)
    out = AsOf.compare(AsOf.Timeline(cx.company), d1, d2, bool(include_pay))
    rows = [["Change", "Name", "Date", "Detail"]]
    for key, label in (("joined", "Joined"), ("left", "Left"), ("moved", "Moved"), ("pay", "Pay")):
        rows += [[label, _safe(r["name"]), r["date"], _safe(r["text"])] for r in out[key]]
    return C.ok(a=d1.isoformat(), b=d2.isoformat(), csv=_csv(rows),
                name="%s-changes-%s-to-%s.csv" % (cx.company["slug"], d1.isoformat(), d2.isoformat()), **out)


@anvil.server.callable(require_user=True)
def save_report(name, spec):
    """Keep a report by name (same name = replace). One is free; more need the pack."""
    cx = W.ctx()
    W.require_admin(cx)
    name = C.text(name, 60)
    if len(name) < 2:
        return C.fail("Give the report a name.")
    mine = _saved(cx.company)
    others = [r for r in mine if (r.get("name") or "").lower() != name.lower()]
    if len(others) == len(mine) and len(mine) >= FREE_SAVED and not W.pack_unlocked(cx):
        return W.pack_locked("More than one saved report")
    if len(others) >= MAX_SAVED:
        return C.fail("That's the limit of %d saved reports. Delete one first." % MAX_SAVED)
    kept = sorted(others + [dict(_spec(cx.company, spec), name=name)], key=lambda r: r["name"].lower())
    _keep(cx.company, kept)
    return C.ok(saved=kept)


@anvil.server.callable(require_user=True)
def delete_report(name):
    cx = W.ctx()
    W.require_admin(cx)
    kept = [r for r in _saved(cx.company) if r.get("name") != name]
    _keep(cx.company, kept)
    return C.ok(saved=kept)
