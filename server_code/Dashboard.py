"""The home page in one call: what needs you (one inbox for approvals, reviews, tasks, policies, the pulse survey),
who's out, birthdays and work anniversaries, new joiners, announcements, kudos and (for HR) the key numbers."""
import datetime as dt

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Workspace as W
from . import Leave, Onboard, Perform, Docs


def _d(v):
    """date -> '1 Dec' (dates in the inbox read like the rest of the app)."""
    return "%d %s" % (v.day, v.strftime("%b")) if v else ""


def _next_date(month, day, today):
    try:
        d = dt.date(today.year, month, day)
    except ValueError:  # 29 February
        d = dt.date(today.year, 3, 1)
    if d < today:
        try:
            d = dt.date(today.year + 1, month, day)
        except ValueError:
            d = dt.date(today.year + 1, 3, 1)
    return d


def celebrations(cx, people, today, days=30):
    out = []
    for e in people:
        if e["status"] == "terminated":
            continue
        if e["birthday"] is not None:
            d = _next_date(e["birthday"].month, e["birthday"].day, today)
            if (d - today).days <= days:
                out.append({"kind": "birthday", "date": d.isoformat(), "in": (d - today).days, "person": W.name(e),
                            "person_id": e.get_id(), "initials": W.initials(e), "tone": W.tone(e), "years": 0,
                            "text": "Birthday"})
        s = e["start_date"]
        if s is not None and s < today:
            d = _next_date(s.month, s.day, today)
            years = d.year - s.year
            if years >= 1 and (d - today).days <= days:
                out.append({"kind": "anniversary", "date": d.isoformat(), "in": (d - today).days, "person": W.name(e),
                            "person_id": e.get_id(), "initials": W.initials(e), "tone": W.tone(e), "years": years,
                            "text": "%d year%s at the company" % (years, "" if years == 1 else "s")})
    return sorted(out, key=lambda x: (x["in"], x["person"]))


def _waiting(people, today):
    """For HR: job and pay changes set for a later day. No amounts here: a home page is read over shoulders."""
    from . import Later
    out = []
    for e in people:
        for w in Later.view(e):
            day = dt.date.fromisoformat(w["on"])
            out.append({"kind": "change", "person": W.name(e), "person_id": e.get_id(), "initials": W.initials(e),
                        "tone": W.tone(e), "date": w["on"], "in": (day - today).days,
                        "text": "%s changes" % " and ".join(s[0] if i == 0 else s[0].lower() for i, s in enumerate(w["show"][:2]))})
    return sorted(out, key=lambda x: (x["date"], x["person"]))[:8]


@anvil.server.callable(require_user=True)
def get_home():
    cx = W.ctx()
    W.settle(cx.company)
    today = C.now().date()
    people = W.active_people(cx.company)
    needs = []
    for r in Leave.approvals_for(cx):
        t = r["leave_type"]
        needs.append({"kind": "approval", "icon": "calendar", "title": "%s asked for %s" % (
            W.name(r["employee"]), Leave.C_days(r["days"])), "sub": "%s · %s to %s" % (
            t["name"] if t is not None else "Time off", _d(r["start"]), _d(r["end"])),
            "href": "#timeoff/approvals", "id": r.get_id()})
    for rv in Perform.reviews_to_write(cx):
        needs.append({"kind": "review", "icon": "star", "title": rv["label"], "sub": "%s · due %s" % (rv["cycle"], _d(dt.date.fromisoformat(rv["due"])) if rv["due"] else "soon"),
                      "href": "#review/" + rv["id"], "id": rv["id"]})
    for t in Onboard.my_tasks(cx, 8):
        needs.append({"kind": "task", "icon": "check", "title": t["title"],
                      "sub": "%s · %s · due %s" % (t["person"], t["role_label"], _d(dt.date.fromisoformat(t["due"])) if t["due"] else "soon"),
                      "href": "#checklist/" + (t["checklist_id"] or ""), "id": t["id"], "overdue": t["overdue"]})
    from . import Access, FirstWeek, Reminders, Signing, Suggest
    for s in Signing.waiting_for(cx):
        needs.append({"kind": "sign", "icon": "edit", "title": "Sign: " + s["title"], "sub": " · ".join(x for x in (
            "From " + s["from"], "sign by %s" % _d(dt.date.fromisoformat(s["due"])) if s["due"] else "",
            "HR reminded you on %s" % _d(dt.date.fromisoformat(s["reminded"][:10])) if s["reminded"] else "") if x),
            "href": "#sign/" + s["id"], "id": s["id"], "overdue": s["late"] or bool(s["reminded"])})
    for r in Reminders.due_for(cx)[:6]:
        needs.append({"kind": "date", "icon": "clock", "title": "%s: %s" % (r["person"], r["label"]), "sub": "%s · %s" % (
            r["kind_label"], "%s, %d days ago" % (_d(dt.date.fromisoformat(r["due"])), -r["in"]) if r["in"] < 0 else "today" if r["in"] == 0 else
            "%s, in %d days" % (_d(dt.date.fromisoformat(r["due"])), r["in"])), "href": "#dates", "id": r["id"], "overdue": r["in"] < 0})
    for e in FirstWeek.due_for(cx)[:3]:
        needs.append({"kind": "task", "icon": "plane", "title": "Prepare %s's first week page" % W.name(e), "sub": "Starts %s" % _d(e["start_date"]),
                      "href": "#firstweek/" + e.get_id(), "id": "fw" + e.get_id()})
    if FirstWeek.mine(cx) is not None:
        needs.append({"kind": "task", "icon": "plane", "title": "Your first week", "sub": "The plan, who you meet and what to read",
                      "href": "#firstweek", "id": "myweek"})
    n = Suggest.waiting(cx)
    if n:
        needs.append({"kind": "survey", "icon": "chat", "title": "%d new in the suggestion box" % n, "sub": "Written without a name", "href": "#suggest", "id": "box"})
    if cx.is_admin and not cx.viewing_as and Access.review_due(cx.company) <= today:
        needs.append({"kind": "policy", "icon": "shield", "title": "Yearly review: who can see what", "sub": "About 10 minutes, then signed off",
                      "href": "#access", "id": "access"})
    for p in Docs.to_acknowledge(cx):
        needs.append({"kind": "policy", "icon": "book", "title": "Read and acknowledge: " + p["title"],
                      "sub": "About %d minute%s" % (max(1, p["words"] // 200), "" if p["words"] < 400 else "s"),
                      "href": "#policy/" + p["id"], "id": p["id"]})
    survey = Perform.open_survey_for(cx)
    if survey and not cx.viewing_as:
        needs.append({"kind": "survey", "icon": "smile", "title": "Quick anonymous pulse: one question",
                      "sub": survey["question"], "href": "#performance/pulse", "id": survey["id"]})
    week_end = today + dt.timedelta(days=6)
    out = Leave.out_between(cx, today, week_end)
    joiners = [W.card(e, cx) for e in people if e["start_date"] is not None and
               today - dt.timedelta(days=30) <= e["start_date"] <= today + dt.timedelta(days=30)]
    d = {"me": W.card(cx.emp, cx), "company": cx.company["name"], "needs": needs[:30],
         "out_today": [o for o in out if o["start"] <= today.isoformat() <= o["end"] and o["status"] == "approved"],
         "out_week": out, "celebrations": celebrations(cx, people, today)[:8],
         "joiners": sorted(joiners, key=lambda x: x["start_date"] or "")[:6],
         "announcements": Docs.announcements(cx.company, 4), "kudos": Perform.kudos_feed(cx.company, 4),
         "balances": [b for b in Leave.balances(cx.emp) if not b["unlimited"]][:3],
         "is_admin": cx.is_admin, "viewing_as": cx.viewing_as, "today": today.isoformat()}
    if cx.is_admin:
        d["changes"] = _waiting(people, today)
        d["stats"] = {"headcount": len([e for e in people if e["status"] != "onboarding"]),
                      "starting": len([e for e in people if e["status"] == "onboarding"]),
                      "open_jobs": len(app_tables.jobs.search(company=cx.company, status="open")),
                      "candidates": len([c for c in app_tables.candidates.search(company=cx.company)
                                         if c["stage"] not in ("hired", "rejected")]),
                      "pending": len(app_tables.leave_requests.search(company=cx.company, status="pending")),
                      "on_leave": len([e for e in people if e["status"] == "leave"])}
    return d
