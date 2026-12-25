"""The company as it was on any day, and what changed between two days.

Every edit is kept in `changes` with the day it takes effect, so a person's title, team, manager or pay on a past day
can be worked out from the record instead of showing today's values under an old date.

Rule for one field on day D (Timeline.value):
  - nothing took effect after D: the value on the record today
  - otherwise the newest change that had taken effect by D gives the value; if there is none, the oldest later change
    says what it was before
People count on D when they had started and their last day had not passed. History starts with the first change entered
in the app: an import carries today's values, so older days show those.
"""
import datetime as dt

from anvil.tables import app_tables

from . import common as C
from . import Workspace as W

# field -> the label its changes are logged under (Staff.LABELS)
TRACKED = {"title": "Job title", "department": "Department", "location": "Location", "manager": "Manager",
           "employment_type": "Employment type", "pay_rate": "Pay rate", "pay_period": "Pay period",
           "pay_currency": "Currency"}
PER_YEAR = {"year": 1, "month": 12, "hour": 2080}


def number(text):
    """'95000' or '95000 CAD' -> 95000.0; '' -> None."""
    try:
        return float(str(text).split()[0].replace(",", "")) if text not in (None, "") and str(text).split() else None
    except ValueError:
        return None


class Timeline:
    def __init__(self, company):
        self.company = company
        self.people = list(app_tables.employees.search(company=company))
        self.today = C.now().date()
        self._log: dict = {}
        for r in app_tables.changes.search(company=company):
            e = r["employee"]
            if e is not None and r["effective"] is not None:
                self._log.setdefault((e.get_id(), ("cf:" if r["kind"] == "custom" else "") + r["field"]), []).append(
                    (r["effective"], C.iso(r["when"]) or "", r["old"] or "", r["new"] or ""))
        for rows in self._log.values():
            rows.sort()

    def _today_value(self, e, field):
        v = e[field]
        if field == "manager":
            return W.name(v) if v is not None else ""
        return v if field == "pay_rate" else (v or "")

    def value(self, e, field, day):
        rows = self._log.get((e.get_id(), TRACKED[field]), [])
        if not any(r[0] > day for r in rows):
            return self._today_value(e, field)
        before = [r for r in rows if r[0] <= day]
        text = before[-1][3] if before else rows[0][2]
        if text == "(none)":
            text = ""
        return number(text) if field == "pay_rate" else text

    def custom(self, e, field, day):
        """One of the company's own fields (Fields.all_fields) as text on that day."""
        from . import Fields
        rows = self._log.get((e.get_id(), "cf:" + field["label"]), [])
        if not any(r[0] > day for r in rows):
            return Fields.show(field, (e["custom"] or {}).get(field["id"]))
        before = [r for r in rows if r[0] <= day]
        text = before[-1][3] if before else rows[0][2]
        return "" if text == "(empty)" else text

    def status(self, e, day):
        """'' when not employed on that day, else active or leave ('onboarding' only for people yet to start)."""
        if e["start_date"] is None or e["start_date"] > day:
            return ""
        if e["end_date"] is not None and e["end_date"] < day:
            return ""
        rows = [r for r in self._log.get((e.get_id(), "Status"), [])
                if r[3] in W.STATUSES and r[2] in W.STATUSES]
        if any(r[0] > day for r in rows):
            before = [r for r in rows if r[0] <= day]
            v = before[-1][3] if before else rows[0][2]
        else:
            v = e["status"] or "active"
        if v == "terminated":   # ended by HR; without a last day on the record there is nothing to count from
            return "active" if e["end_date"] is not None and e["end_date"] >= day else ""
        return "active" if v == "onboarding" else v

    def employed(self, day):
        return [e for e in self.people if self.status(e, day)]

    def yearly_pay(self, e, day):
        """(amount a year, currency) at the full-time equivalent of 2,080 hours, or (None, '')."""
        rate = self.value(e, "pay_rate", day)
        if rate is None:
            return None, ""
        return rate * PER_YEAR.get(self.value(e, "pay_period", day) or "year", 1), \
            self.value(e, "pay_currency", day) or self.company["currency"] or "CAD"


def compare(tl, a, b, with_pay):
    """What changed between the end of day a and the end of day b (a < b)."""
    was, now = {e.get_id(): e for e in tl.employed(a)}, {e.get_id(): e for e in tl.employed(b)}
    out: dict = {"joined": [], "left": [], "moved": [], "pay": []}
    for i, e in now.items():
        if i not in was:
            out["joined"].append({"id": i, "name": W.name(e), "date": C.iso(e["start_date"]),
                                  "text": " · ".join(x for x in (tl.value(e, "title", b), tl.value(e, "department", b)) if x)})
            continue
        for f in ("title", "department", "location", "manager", "employment_type"):
            x, y = tl.value(e, f, a), tl.value(e, f, b)
            if x != y:
                out["moved"].append({"id": i, "name": W.name(e), "date": None,
                                     "text": "%s: %s to %s" % (TRACKED[f], x or "none", y or "none")})
        if with_pay:
            x, y = tl.yearly_pay(e, a), tl.yearly_pay(e, b)
            if x != y and (x[0] is not None or y[0] is not None):
                pct = ""
                if x[0] and y[0] and x[1] == y[1]:
                    pct = " (%+.1f%%)" % (100.0 * (y[0] - x[0]) / x[0])
                out["pay"].append({"id": i, "name": W.name(e), "date": None, "text": "%s to %s a year%s" % (
                    money(*x), money(*y), pct)})
    for i, e in was.items():
        if i not in now:
            t = dict(e["termination"] or {})
            out["left"].append({"id": i, "name": W.name(e), "date": C.iso(e["end_date"]),
                                "text": " · ".join(x for x in (tl.value(e, "title", a), t.get("reason")) if x)})
    for rows in out.values():
        rows.sort(key=lambda r: (r["date"] or "", r["name"].lower()))
    teams = {}
    for day, people, k in ((a, was, 0), (b, now, 1)):
        for e in people.values():
            teams.setdefault(tl.value(e, "department", day) or "No team", [0, 0])[k] += 1
    out["teams"] = [{"team": t, "before": n[0], "after": n[1]} for t, n in
                    sorted(teams.items(), key=lambda kv: (-kv[1][1], kv[0]))]
    out["before"], out["after"] = len(was), len(now)
    return out


def money(amount, currency):
    return "no pay on record" if amount is None else "{:,.0f} {}".format(amount, currency)


def parse_day(v):
    try:
        return dt.date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None
