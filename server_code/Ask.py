"""Asking for time off from a chat, without a bot: a link that carries a short text (#ask/vacation 5-7 jan) opens the request
form filled in, and the reply is a link (#approve/<request>) the approver opens. Nothing happens by opening a link: the person
must be signed in, and Leave.request_time_off / decide_request check who they are, as everywhere else."""

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Workspace as W
from . import Dates, Leave

WORDS = {"vacation": "vacation holiday holidays vacances conge conges leave off", "sick": "sick ill malade maladie doctor",
         "personal": "personal personnel moving", "unpaid": "unpaid sans solde", "parental": "parental"}


def _type(text, kinds):
    s = Dates.plain(text)
    for t in sorted(kinds, key=lambda t: -len(t["name"])):
        if Dates.plain(t["name"]) in s:
            return t["id"]
    words = set(s.replace(",", " ").split())
    for t in kinds:
        for key, known in WORDS.items():
            if key in Dates.plain(t["name"]) and words & set(known.split()):
                return t["id"]
    return None


@anvil.server.callable(require_user=True)
def ask_read(text="", today=None):
    """What a short text means, for the request form. Whatever isn't clear stays empty."""
    cx = W.ctx()
    now = C.now().date()
    day = Leave._date(today) or now
    day = day if abs((day - now).days) <= 1 else now   # the browser's own date, a day ahead or behind at most
    a, b, part = Dates.spoken(C.text(text, 200), day)
    kinds = Leave.types(cx.company)
    return C.ok(type_id=_type(text, kinds), start=C.iso(a), end=C.iso(b), part=part, types=kinds, balances=Leave.balances(cx.emp),
                boss=W.name(cx.emp["manager"]) if cx.emp["manager"] is not None else "")


@anvil.server.callable(require_user=True)
def ask_status(req_id):
    """The request behind an approval link, for its approver, its owner or HR. Everyone else learns nothing about it."""
    cx = W.ctx()
    r = W.row_in(cx, app_tables.leave_requests, req_id)
    if r is None or r["employee"] is None or not W.can_team(cx, r["employee"]):
        return C.fail("This link is for the person's manager or HR. You're signed in as %s." % cx.name)
    d = Leave._with_clashes(cx, [r])[0]
    bal = next((b for b in Leave.balances(r["employee"], r["start"].year if r["start"] else None)
                if r["leave_type"] is not None and b["type_id"] == r["leave_type"].get_id()), None)
    return C.ok(request=d, left=None if bal is None or bal["unlimited"] else bal["left"])
