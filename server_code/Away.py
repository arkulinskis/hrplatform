"""The who's-away screen: one secret address per company for a wall screen (#away/<key>) and a calendar feed (/away?key=).

Whoever has the address sees first names and "away". Never a type, a note, a surname, or who only asked. When two people
share a first name, the first letter of the surname is added to both. HR replaces the address or turns it off."""
import datetime as dt
import secrets as _secrets

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Workspace as W
from . import Access, Leave

FEED_PATH = "/away"


def _company(key):
    return app_tables.companies.get(board_token=key) if isinstance(key, str) and len(key) >= 24 else None


def _names(company):
    people = W.active_people(company)

    def first(e):
        return (e["preferred_name"] or e["first_name"] or "Someone").strip()
    count: dict = {}
    for e in people:
        count[first(e).lower()] = count.get(first(e).lower(), 0) + 1
    return {e.get_id(): first(e) + (" " + e["last_name"][:1] + "." if count[first(e).lower()] > 1 and e["last_name"] else "") for e in people}


def _away(company, first, last):
    """Approved time off that touches these days: [(first name, start, end, part)]."""
    names = _names(company)
    out = []
    for r in app_tables.leave_requests.search(company=company, status="approved"):
        e = r["employee"]
        if e is None or e.get_id() not in names or W.has_left(e) or r["start"] is None or r["end"] is None:
            continue
        if r["end"] >= first and r["start"] <= last:
            out.append((names[e.get_id()], r["start"], r["end"], r["part"] or ""))
    return sorted(out)


@anvil.server.callable(require_user=True)
def away_link(action="get"):
    """HR: the board's address. get, create (also replaces: the old one stops at once) or off."""
    cx = W.ctx()
    W.require_admin(cx)
    if action == "create":
        old = cx.company["board_token"]
        cx.company["board_token"] = _secrets.token_urlsafe(24)
        Access.log(cx.company, cx.me, "link", "Replaced the who's away address" if old else "Turned on the who's away address")
    elif action == "off" and cx.company["board_token"]:
        cx.company["board_token"] = None
        Access.log(cx.company, cx.me, "link", "Turned off the who's away address")
    key = cx.company["board_token"]
    base = (anvil.server.get_api_origin() or "").rstrip("/")
    return C.ok(key=key, feed="%s%s?key=%s" % (base, FEED_PATH, key) if key else None)


@anvil.server.callable
def away_board(key, day=None):
    """The screen: who is away today, and the working days after it. The key is the only thing asked for."""
    company = _company(key)
    if company is None:
        return C.fail("This screen's address doesn't work any more. HR can make a new one under Time off, Calendar.")
    now = C.now().date()
    today = Leave._date(day) or now
    today = today if abs((today - now).days) <= 1 else now   # the screen's own date, wherever it hangs
    hol = {h["date"]: h["name"] for h in app_tables.holidays.search(company=company) if h["date"] is not None}
    days, d = [today], today
    while len(days) < 6:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            days.append(d)
    rows = _away(company, today, days[-1])

    def on(x):
        seen, out = set(), []
        for n, a, b, part in rows:
            if a <= x <= b and (n, part) not in seen:
                seen.add((n, part))
                nxt = b + dt.timedelta(days=1)
                while nxt.weekday() > 4 or nxt in hol:
                    nxt += dt.timedelta(days=1)
                out.append({"name": n, "text": "away this %s" % Leave.PARTS[part] if part in Leave.PARTS else "away",
                            "back": C.iso(nxt) if part not in Leave.PARTS else None})
        return out
    return C.ok(company=company["name"], days=[{"date": x.isoformat(), "holiday": hol.get(x) or "", "weekend": x.weekday() > 4,
                                                "away": [] if x in hol or x.weekday() > 4 else on(x)} for x in days])


@anvil.server.http_endpoint(FEED_PATH, methods=["GET"], enable_cors=False)
def away_feed(key="", **kw):
    company = _company(key)
    if company is None:
        return anvil.server.HttpResponse(404, "This address doesn't work any more.", {"Content-Type": "text/plain"})
    today = C.now().date()
    events = [("away-%d-%s" % (i, a.isoformat()), a, b, "%s: away%s" % (n, " (%s)" % Leave.PARTS[p] if p in Leave.PARTS else ""))
              for i, (n, a, b, p) in enumerate(_away(company, today - dt.timedelta(days=30), today + dt.timedelta(days=400)))]
    return Leave.calendar_reply("%s: who's away" % company["name"], events)
