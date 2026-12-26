"""The payroll hand-off file: the company lays out the columns its payroll provider asks for, once, and downloads that file every
pay period after a check of the totals. The app claims no provider's format: HR copies the column names from the provider's own
import page. The standard payroll export (Reports) stays as it was, and free."""
import csv
import datetime as dt
import io
import secrets as _secrets

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Workspace as W
from . import Access, AsOf, Leave

MAX_LAYOUTS = 12
MAX_COLS = 40
DATES = {"iso": "%Y-%m-%d", "dmy": "%d/%m/%Y", "mdy": "%m/%d/%Y", "compact": "%Y%m%d"}
SEPS = {"comma": ",", "semicolon": ";", "tab": "\t"}
SOURCES = [("first", "First name (legal)"), ("last", "Last name"), ("full", "Full name"), ("email", "Work email"), ("team", "Team"), ("location", "Location"),
           ("title", "Job title"), ("kind", "Employment type"), ("rate", "Pay rate"), ("per", "Pay per (year, month, hour)"), ("currency", "Currency"),
           ("start", "Start date"), ("end", "Last day"), ("from", "Period: first day"), ("to", "Period: last day"),
           ("workdays", "Working days in the period"), ("worked", "Days worked (working days minus days off)"), ("worked_h", "Hours worked (days x hours a day)"),
           ("paid", "Paid days off"), ("paid_h", "Paid hours off"), ("unpaid", "Unpaid days off"), ("unpaid_h", "Unpaid hours off"),
           ("changes", "Changes in the period"), ("fixed", "Always the same text")]
NUMBERS = {"rate", "workdays", "worked", "worked_h", "paid", "paid_h", "unpaid", "unpaid_h"}
START = [("Employee", "full"), ("Email", "email"), ("Pay rate", "rate"), ("Per", "per"), ("Days worked", "worked"), ("Paid days off", "paid"),
         ("Unpaid days off", "unpaid")]


def _sources(company):
    from . import Fields
    out = [{"key": k, "label": v} for k, v in SOURCES]
    for t in Leave.types(company):
        out += [{"key": "type:" + t["id"], "label": t["name"] + ", days"}, {"key": "typeh:" + t["id"], "label": t["name"] + ", hours"}]
    return out + [{"key": "cf:" + f["id"], "label": f["label"] + " (your own field)"} for f in Fields.all_fields(company)]


def _is_number(key):
    return key in NUMBERS or key.startswith(("type:", "typeh:"))


def _layouts(company):
    return [x for x in (company["settings"] or {}).get("payroll", []) if isinstance(x, dict)]


def _clean(company, d):
    d = d if isinstance(d, dict) else {}
    known = {s["key"] for s in _sources(company)}
    cols = []
    for c in (d.get("cols") or [])[:MAX_COLS]:
        if isinstance(c, dict) and c.get("source") in known:
            cols.append({"head": C.text(c.get("head"), 60), "source": c["source"], "fixed": C.text(c.get("fixed"), 60) if c["source"] == "fixed" else ""})
    try:
        hours = max(1.0, min(24.0, float(str(d.get("hours") or 8).replace(",", "."))))
    except ValueError:
        hours = 8.0
    return {"id": d.get("id") or "", "name": C.text(d.get("name"), 60), "cols": cols, "dates": d.get("dates") if d.get("dates") in DATES else "iso",
            "sep": d.get("sep") if d.get("sep") in SEPS else "comma", "decimal": "," if d.get("decimal") == "," else ".", "head": d.get("head", True) is not False,
            "hours": hours}


def people(company, s, e_):
    """Everyone employed in the period, with pay as it stood at its end and days off inside it (also used by Reports.payroll_export)."""
    tl = AsOf.Timeline(company)
    today = C.now().date()
    day = min(e_, today) if s <= today else e_
    hol = Leave.holiday_dates(company)
    off: dict = {}
    for r in app_tables.leave_requests.search(company=company):
        if r["employee"] is not None and r["start"] is not None and r["end"] is not None and r["end"] >= s and r["start"] <= e_:
            off.setdefault(r["employee"].get_id(), []).append(r)
    changed: dict = {}
    for c in app_tables.changes.search(company=company):
        if c["employee"] is not None and c["kind"] in ("pay", "job", "status") and c["effective"] and s <= c["effective"] <= e_:
            changed.setdefault(c["employee"].get_id(), []).append(c)
    out = []
    for emp in sorted(tl.people, key=lambda x: W.name(x).lower()):
        if emp["start_date"] is None or emp["start_date"] > e_ or (emp["end_date"] and emp["end_date"] < s):
            continue
        a, b = max(s, emp["start_date"]), min(e_, emp["end_date"] or e_)
        x = {"emp": emp, "tl": tl, "day": day, "paid": 0, "unpaid": 0, "pending": 0, "types": {}, "workdays": Leave.working_days(a, b, hol),
             "changes": sorted(changed.get(emp.get_id(), []), key=lambda c: c["effective"])}
        for r in off.get(emp.get_id(), []):
            n = Leave.working_days(max(r["start"], a), min(r["end"], b), hol) * (0.5 if r["part"] else 1)
            if r["status"] == "pending":
                x["pending"] += n
            if r["status"] != "approved" or not n:
                continue
            t = r["leave_type"]
            x["unpaid" if t is not None and t["paid"] is False else "paid"] += n
            if t is not None:
                x["types"][t.get_id()] = x["types"].get(t.get_id(), 0) + n
        out.append(x)
    return out


def _value(x, key, lay, s, e_, own):
    emp, tl, day, h = x["emp"], x["tl"], x["day"], lay["hours"]
    worked = max(0, x["workdays"] - x["paid"] - x["unpaid"])
    if key.startswith("typeh:"):
        return x["types"].get(key[6:], 0) * h
    if key.startswith("type:"):
        return x["types"].get(key[5:], 0)
    if key.startswith("cf:"):
        from . import Fields
        f = own.get(key[3:])
        return Fields.show(f, (emp["custom"] or {}).get(f["id"])) if f else ""
    asof = {"team": "department", "location": "location", "title": "title", "kind": "employment_type", "rate": "pay_rate", "per": "pay_period",
            "currency": "pay_currency"}
    if key in asof:
        return tl.value(emp, asof[key], day)
    return {"first": emp["first_name"] or "", "last": emp["last_name"] or "", "full": W.name(emp), "email": emp["work_email"] or "",
            "start": emp["start_date"], "end": emp["end_date"], "from": s, "to": e_, "workdays": x["workdays"], "worked": worked, "worked_h": worked * h,
            "paid": x["paid"], "paid_h": x["paid"] * h, "unpaid": x["unpaid"], "unpaid_h": x["unpaid"] * h,
            "changes": "; ".join("%s: %s (%s)" % (c["field"], c["new"], C.iso(c["effective"])) for c in x["changes"])}.get(key, "")


def _shown(v, lay):
    from .Reports import _safe
    if v is None:
        return ""
    if isinstance(v, dt.date):
        return v.strftime(DATES[lay["dates"]])
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return ("%.2f" % v).rstrip("0").rstrip(".").replace(".", lay["decimal"])
    return _safe(str(v))


def _build(cx, lay, s, e_):
    """(rows of text, totals, control, warnings)"""
    from . import Fields
    own = {f["id"]: f for f in Fields.all_fields(cx.company)}
    folk = people(cx.company, s, e_)
    rows, sums, warn = [], {}, []
    for x in folk:
        cells = []
        for i, c in enumerate(lay["cols"]):
            v = c["fixed"] if c["source"] == "fixed" else _value(x, c["source"], lay, s, e_, own)
            if _is_number(c["source"]) and isinstance(v, (int, float)):
                sums[i] = sums.get(i, 0) + v
            cells.append(_shown(v, lay))
        rows.append(cells)

        def note(text):
            warn.append({"name": W.name(x["emp"]), "id": x["emp"].get_id(), "text": text})
        if x["tl"].value(x["emp"], "pay_rate", x["day"]) is None:
            note("has no pay rate")
        if x["pending"]:
            note("asked for %s in this period, not answered yet, so not in the file" % Leave.C_days(x["pending"]))
        inside = [c for c in x["changes"] if c["field"] == "Pay rate" and c["effective"] > s]
        if inside:
            note("pay changed on %s, inside the period: the file has the pay on the last day" % "{0.day} {0:%b %Y}".format(inside[-1]["effective"]))
        for c, cell in zip(lay["cols"], cells):
            if not cell and c["source"] not in ("end", "changes", "rate", "fixed"):
                note("%s is empty" % (c["head"] or "a column"))
    # the same days counted a second time, request by request: the file must add up to this
    count: dict = {"paid": 0, "unpaid": 0}
    hol = Leave.holiday_dates(cx.company)
    inside_ids = {x["emp"].get_id(): x["emp"] for x in folk}
    for r in app_tables.leave_requests.search(company=cx.company, status="approved"):
        emp = inside_ids.get(r["employee"].get_id()) if r["employee"] is not None else None
        if emp is None or r["start"] is None or r["end"] is None:
            continue
        for i in range((r["end"] - r["start"]).days + 1):
            d = r["start"] + dt.timedelta(days=i)
            if s <= d <= e_ and d.weekday() < 5 and d not in hol and d >= emp["start_date"] and (emp["end_date"] is None or d <= emp["end_date"]):
                count["unpaid" if r["leave_type"] is not None and r["leave_type"]["paid"] is False else "paid"] += 0.5 if r["part"] else 1
    got = {"paid": sum(x["paid"] for x in folk), "unpaid": sum(x["unpaid"] for x in folk)}
    totals = [{"head": c["head"] or "Column %d" % (i + 1), "total": _shown(round(sums.get(i, 0), 2), lay)} for i, c in enumerate(lay["cols"])
              if _is_number(c["source"]) and c["source"] != "rate"]
    return rows, totals, {"people": len(rows), "paid": got["paid"], "unpaid": got["unpaid"], "paid_check": count["paid"], "unpaid_check": count["unpaid"],
                          "ok": got == count}, warn


def _period(start, end):
    s, e_ = Leave._date(start), Leave._date(end)
    if s is None or e_ is None:
        raise ValueError("Choose the first and last day of the pay period.")
    if e_ < s:
        raise ValueError("The period ends before it starts.")
    if (e_ - s).days > 366:
        raise ValueError("A pay period can be up to a year.")
    return s, e_


@anvil.server.callable(require_user=True)
def payroll_setup():
    cx = W.ctx()
    W.require_admin(cx)
    today = C.now().date()
    last = today.replace(day=1) - dt.timedelta(days=1)
    return C.ok(layouts=_layouts(cx.company), sources=_sources(cx.company), start=last.replace(day=1).isoformat(), end=last.isoformat(),
                fresh=_clean(cx.company, {"cols": [{"head": h, "source": k} for h, k in START]}), locked=not W.pack_unlocked(cx))


@anvil.server.callable(require_user=True)
def payroll_preview(layout, start, end):
    """The file as it would be, its totals and what to look at first. Free: only saving a layout and the file need the pack."""
    cx = W.ctx()
    W.require_admin(cx)
    try:
        s, e_ = _period(start, end)
    except ValueError as err:
        return C.fail(str(err))
    lay = _clean(cx.company, layout)
    if not lay["cols"]:
        return C.fail("Add at least one column.")
    rows, totals, control, warn = _build(cx, lay, s, e_)
    return C.ok(head=[c["head"] for c in lay["cols"]], rows=rows[:200], totals=totals, control=control, warnings=warn[:60], more=max(0, len(warn) - 60))


@anvil.server.callable(require_user=True)
@tables.in_transaction
def payroll_save(layout):
    cx = W.ctx()
    W.require_admin(cx)
    if not W.pack_unlocked(cx):
        return W.pack_locked("Your own payroll layouts")
    lay = _clean(cx.company, layout)
    if len(lay["name"]) < 2:
        return C.fail("Name the layout, for example after your payroll provider.")
    if not lay["cols"]:
        return C.fail("Add at least one column.")
    have = _layouts(cx.company)
    if any(x["name"].lower() == lay["name"].lower() and x["id"] != lay["id"] for x in have):
        return C.fail("There is already a layout with that name.")
    if any(x["id"] == lay["id"] for x in have):
        have = [lay if x["id"] == lay["id"] else x for x in have]
    elif len(have) >= MAX_LAYOUTS:
        return C.fail("That's the limit of %d layouts. Delete one first." % MAX_LAYOUTS)
    else:
        lay["id"] = _secrets.token_hex(4)
        have.append(lay)
    s = dict(cx.company["settings"] or {})
    s["payroll"] = have
    cx.company["settings"] = s
    return C.ok(layouts=have, id=lay["id"])


@anvil.server.callable(require_user=True)
@tables.in_transaction
def payroll_delete(layout_id):
    cx = W.ctx()
    W.require_admin(cx)
    s = dict(cx.company["settings"] or {})
    s["payroll"] = [x for x in _layouts(cx.company) if x["id"] != layout_id]
    cx.company["settings"] = s
    return C.ok(layouts=s["payroll"])


@anvil.server.callable(require_user=True)
def payroll_file(layout, start, end):
    cx = W.ctx()
    W.require_admin(cx)
    if not W.pack_unlocked(cx):
        return W.pack_locked("The payroll file in your own layout")
    try:
        s, e_ = _period(start, end)
    except ValueError as err:
        return C.fail(str(err))
    lay = _clean(cx.company, layout)
    if not lay["cols"]:
        return C.fail("Add at least one column.")
    rows, _, control, _ = _build(cx, lay, s, e_)
    if not control["ok"]:
        return C.fail("The days off in the file don't add up to the approved requests, so no file was made. Please send us feedback.")
    buf = io.StringIO()
    out = csv.writer(buf, delimiter=SEPS[lay["sep"]])
    if lay["head"]:
        out.writerow([c["head"] for c in lay["cols"]])
    out.writerows(rows)
    Access.log(cx.company, cx.me, "export", "Payroll file %s, %s to %s, %d people" % (lay["name"] or "(no name)", s, e_, len(rows)))
    return C.ok(csv=buf.getvalue(), name="%s-payroll-%s-to-%s.csv" % (cx.company["slug"], s.isoformat(), e_.isoformat()), count=len(rows))
