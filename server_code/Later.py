"""Job and pay changes dated in the future: they wait on the person's record and take effect on their day.

employees.planned = {"items": [{id, section, on, by, set: {field: value from the form}, show: [[label, old, new]]}]}
Only HR admins see what is waiting: the person and their managers see it in the history from the day it counts.
Workspace.settle() and get_person() carry out what is due, so nothing needs a background job.
"""
import uuid

import anvil.server
import anvil.tables as tables

from . import common as C
from . import Workspace as W

AT_ONCE = ("start_date", "work_email")   # facts and addresses, not something that starts on a day
MAX = 12


def items(e):
    return [dict(x) for x in (e["planned"] or {}).get("items", [])]


def view(e):
    """For HR: what is waiting, soonest first."""
    return [{"id": x["id"], "on": x["on"], "by": x.get("by") or "", "section": x["section"], "show": x.get("show") or []}
            for x in sorted(items(e), key=lambda x: x["on"])]


def waits(e, on):
    """A date after today waits, unless the person starts later still: then it is simply how they start."""
    today = C.now().date()
    return on > today and not (e["start_date"] is not None and e["start_date"] >= on)


def add(e, section, on, values, show, by):
    """Keep a change for its day. A second one for the same day and section is added to the first."""
    have, day = items(e), C.iso(on)
    same = next((x for x in have if x["on"] == day and x["section"] == section), None)
    if same is not None:
        labels = [s[0] for s in show]
        same.update(set=dict(same["set"], **values), show=[s for s in same["show"] if s[0] not in labels] + show, by=by)
    elif len(have) >= MAX:
        raise ValueError("There are already %d changes waiting for this person." % MAX)
    else:
        have.append({"id": uuid.uuid4().hex[:10], "section": section, "on": day, "by": by, "set": values, "show": show})
    e["planned"] = {"items": have}


class _For:
    """What Staff._clean needs to know about the caller."""
    def __init__(self, company):
        self.company = company


def run_due(e, today=None):
    today = today or C.now().date()
    if any(x["on"] <= C.iso(today) for x in items(e)):
        _apply(e, C.iso(today))


@tables.in_transaction
def _apply(e, today):
    from . import Staff
    have = items(e)
    due = sorted((x for x in have if x["on"] <= today), key=lambda x: x["on"])
    if not due:   # another request got here first
        return
    gone = W.has_left(e)
    for x in due:
        on = Staff._date(x["on"])
        vals = {}
        for f, raw in ({} if gone else x["set"]).items():
            try:
                v, txt = Staff._clean(_For(e["company"]), e, f, raw)
                if f == "manager" and v is not None and W.has_left(v):
                    raise ValueError("%s has left." % W.name(v))
            except ValueError as err:
                W.log(e["company"], e, "notes", Staff.LABELS[f], "", "Planned change not made: %s" % err, x.get("by") or "HR",
                      effective=on)
                continue
            old = e[f]
            if old == v:
                continue
            vals[f] = v
            W.log(e["company"], e, x["section"], Staff.LABELS[f],
                  Staff._shown(f, old), txt, x.get("by") or "HR", effective=on, demo=bool(e["is_demo"]))
        if vals and x["section"] == "pay":
            vals["pay_effective"] = on
        if vals:
            e.update(**vals)
    e["planned"] = {"items": [x for x in have if x["on"] > today]}


@anvil.server.callable(require_user=True)
@tables.in_transaction
def cancel_planned(emp_id, item_id):
    """HR takes a waiting change back before its day."""
    cx = W.ctx()
    W.require_admin(cx)
    e = W.emp_in(cx, emp_id)
    if e is None:
        return C.fail("That person isn't in your company.")
    have = items(e)
    left = [x for x in have if x["id"] != item_id]
    if len(left) == len(have):
        return C.fail("That change isn't waiting any more.")
    e["planned"] = {"items": left}
    return C.ok(planned=view(e))
