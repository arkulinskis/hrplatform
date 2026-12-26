"""The suggestion box. Built so that nobody in the company can find out who wrote something, HR included:

  - A thread has no author, no user, no row number and no time. The writer's browser keeps a random secret key; the server keeps
    only its fingerprint (SHA-256), so only that browser (or whoever is given the key) can read and continue the thread.
  - Writing leaves no line in the access log. Sign-ins are in that log, so arrival could give someone away: a message reaches HR
    on a Monday, and only after at least MIN_TEAM different people outside HR have signed in since the week it was written.
    HR sees that Monday, never the week or hour of writing.
  - The box is closed while fewer than MIN_TEAM people outside HR have an account. The server checks all of this.
What can't be hidden is said on the page: what you write and how you write it, and that this app's operator has technical logs.
"""
import datetime as dt
import hashlib
import re
import secrets as _secrets

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables
import anvil.tables.query as q

from . import common as C
from . import Workspace as W

MIN_TEAM = 5
MAX_THREAD = 30


def _others(company):
    return [e for e in W.active_people(company) if e["user"] is not None and e["role"] != "admin" and not W.has_left(e)]


def _monday(d):
    return d - dt.timedelta(days=d.weekday())


def _hash(key):
    return hashlib.sha256(key.encode()).hexdigest() if isinstance(key, str) and re.match(r"^[0-9a-f]{48}$", key) else None


def _ready(company, week, cache):
    """May a message written in this week reach HR now? Asked from the same log HR can read."""
    if week not in cache:
        start = dt.date.fromisoformat(week)
        if _monday(C.now().date()) <= start:
            cache[week] = False
        else:
            hr = {e.get_id() for e in W.admins(company)}
            since = dt.datetime.combine(start, dt.time(), dt.timezone.utc)
            who = {r["person"].get_id() for r in app_tables.access_log.search(company=company, kind="signin", when=q.greater_than_or_equal_to(since))
                   if r["person"] is not None}
            cache[week] = len(who - hr) >= MIN_TEAM
    return cache[week]


def _release(company):
    """Let through what may arrive; the Monday of arrival is all that is kept for HR."""
    cache: dict = {}
    arrived = _monday(C.now().date()).isoformat()
    for t in app_tables.suggestions.search(company=company):
        ms, changed = [dict(m) for m in t["messages"] or []], False
        for m in ms:
            if m["from"] == "writer" and not m.get("on") and _ready(company, m["week"], cache):
                m["on"], changed = arrived, True
                m.pop("week", None)   # not needed any more, so not kept
        if changed:
            t["messages"] = ms


def _for_hr(t):
    ms = [{"from": m["from"], "text": m["text"], "on": m["on"], "by": m.get("by", "")} for m in t["messages"] or [] if m.get("on")]
    if not any(m["from"] == "writer" for m in ms):
        return None
    return {"id": t["public_id"], "status": t["status"] or "open", "messages": ms, "sample": bool(t["is_demo"]),
            "waits": ms[-1]["from"] == "writer" and t["status"] != "done"}


def for_export(company):
    out = [x for x in (_for_hr(t) for t in app_tables.suggestions.search(company=company)) if x is not None]
    return sorted(out, key=lambda x: x["id"])


@tables.in_transaction
def _hr_threads(company):
    _release(company)
    # by arrival week, then by random id: the order inside a week says nothing
    return sorted(for_export(company), key=lambda x: (not x["waits"], [-int(p) for p in x["messages"][-1]["on"].split("-")], x["id"]))


def waiting(cx):
    return len([x for x in _hr_threads(cx.company) if x["waits"] and not x["sample"]]) if cx.is_admin and not cx.viewing_as else 0


@anvil.server.callable(require_user=True)
def suggest_state(keys=None):
    """Is the box open; the threads whose secret key this browser holds; and for HR, what has arrived."""
    cx = W.ctx()
    have = len(_others(cx.company))
    mine = []
    for k in (keys if isinstance(keys, list) else [])[:40]:
        h = _hash(k)
        t = app_tables.suggestions.get(company=cx.company, key_hash=h) if h else None
        if t is not None:
            mine.append({"key": k, "status": t["status"] or "open",
                         "messages": [{"from": m["from"], "text": m["text"], "arrived": bool(m.get("on")), "by": m.get("by", "")} for m in t["messages"] or []]})
    d = {"open": have >= MIN_TEAM, "have": have, "need": MIN_TEAM, "mine": mine, "is_admin": cx.is_admin, "own": not cx.viewing_as,
         "company_id": cx.company.get_id()}
    if cx.is_admin:
        d["threads"] = _hr_threads(cx.company)
    return C.ok(**d)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def suggest_send(text, key):
    """Start a thread, or continue the one this key opens. Nothing about the caller is stored or logged."""
    cx = W.ctx()
    if cx.viewing_as:
        return C.fail("Suggestions are anonymous, so they can't be written while previewing as someone else.")
    h, text = _hash(key), C.text(text, 3000, True)
    if h is None:
        return C.fail("This browser couldn't make a secret key. Try another browser.")
    if len(text) < 10:
        return C.fail("Write a little more, so HR can do something with it.")
    if len(_others(cx.company)) < MIN_TEAM:
        return C.fail("The box is closed: with fewer than %d people outside HR it would be easy to guess who wrote." % MIN_TEAM)
    if C.rate_limited("box", 6, 3600):
        return C.fail("That's a lot of messages in one hour. Please try again later.")
    m = {"from": "writer", "text": text, "week": _monday(C.now().date()).isoformat()}
    t = app_tables.suggestions.get(company=cx.company, key_hash=h)
    if t is None:
        app_tables.suggestions.add_row(company=cx.company, public_id=_secrets.token_hex(6), key_hash=h, messages=[m], status="open", is_demo=False)
    elif len(t["messages"] or []) >= MAX_THREAD:
        return C.fail("This thread is full. Start a new one.")
    else:
        t.update(messages=list(t["messages"] or []) + [m], status="open")
    return C.ok()


def _thread(cx, public_id):
    t = app_tables.suggestions.get(company=cx.company, public_id=public_id) if isinstance(public_id, str) and public_id else None
    return t if t is not None and _for_hr(t) is not None else None


@anvil.server.callable(require_user=True)
@tables.in_transaction
def suggest_reply(public_id, text):
    cx = W.ctx()
    W.require_admin(cx)
    t, text = _thread(cx, public_id), C.text(text, 3000, True)
    if t is None:
        return C.fail("That message isn't here any more.")
    if len(text) < 2:
        return C.fail("Write the reply first.")
    if len(t["messages"] or []) >= MAX_THREAD:
        return C.fail("This thread is full.")
    t["messages"] = list(t["messages"]) + [{"from": "hr", "text": text, "on": C.now().date().isoformat(), "by": cx.name}]
    return C.ok(thread=_for_hr(t))


@anvil.server.callable(require_user=True)
@tables.in_transaction
def suggest_done(public_id, done=True):
    cx = W.ctx()
    W.require_admin(cx)
    t = _thread(cx, public_id)
    if t is None:
        return C.fail("That message isn't here any more.")
    t["status"] = "done" if done else "open"
    return C.ok(thread=_for_hr(t))
