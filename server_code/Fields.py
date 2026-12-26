"""A company's own fields on people ("Probation ends", "Cost centre"): typed, with a choice of who can see each one.

Definitions live in company.settings["fields"]: {"id", "label", "type", "choices", "see": ["manager", "person"]}.
Values live in employees.custom: {field id: value}. HR admins always see and are the only ones who edit them; "manager"
means everyone above the person in the reporting line. Each change is logged with kind "custom" under the field's label,
and Staff.get_person leaves out the lines about fields the reader may not see.
"""
import datetime as dt
import secrets as _secrets

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Workspace as W

TYPES = ["text", "number", "date", "choice", "yesno"]
MAX_FIELDS = 40
YES, NO = ("yes", "y", "true", "1", "oui"), ("no", "n", "false", "0", "non")


def all_fields(company):
    return [dict(f) for f in ((company["settings"] or {}).get("fields") or []) if isinstance(f, dict) and f.get("id")]


def number_text(n):
    """1234567.5 -> '1234567.5', 80.0 -> '80'."""
    return ("%.2f" % n).rstrip("0").rstrip(".")


def show(field, value):
    """The value as text ('' = not set)."""
    if value in (None, ""):
        return ""
    if field["type"] == "yesno":
        return "Yes" if value else "No"
    return number_text(value) if field["type"] == "number" else str(value)


def clean(field, value):
    """The value to store (None = empty) or ValueError with a message."""
    label = field["label"]
    if value is None or str(value).strip() == "":
        return None
    t = field["type"]
    if t == "number":
        try:
            n = float(str(value).replace(",", "").replace(" ", ""))
        except ValueError:
            raise ValueError("%s must be a number." % label)
        if not abs(n) < 1e12:
            raise ValueError("%s is too large." % label)
        return round(n, 2)
    if t == "date":
        try:
            return dt.date.fromisoformat(str(value).strip()[:10]).isoformat()
        except ValueError:
            raise ValueError("%s must be a date like 2026-03-01." % label)
    if t == "yesno":
        v = str(value).strip().lower()
        if v in YES:
            return True
        if v in NO:
            return False
        raise ValueError("%s must be yes or no." % label)
    v = C.text(value, 200)
    if t == "choice":
        for c in field.get("choices") or []:
            if c.lower() == v.lower():
                return c
        raise ValueError("%s: %s isn't one of the choices." % (label, v))
    return v


def can_see(cx, e, field):
    if cx.is_admin:
        return True
    see = field.get("see") or []
    if cx.emp is not None and e == cx.emp:
        return "person" in see
    return "manager" in see and W.is_above(cx.emp, e)


def visible(cx, e):
    """[{id, label, type, choices, value, text, who}] this reader may see on this person."""
    vals = dict(e["custom"] or {})
    out = []
    for f in all_fields(cx.company):
        if can_see(cx, e, f):
            v = vals.get(f["id"])
            out.append({"id": f["id"], "label": f["label"], "type": f["type"], "choices": list(f.get("choices") or []),
                        "value": v, "text": show(f, v), "who": who(f) if cx.is_admin else ""})
    return out


def who(f):
    see = f.get("see") or []
    return "HR only" if not see else "HR, managers and the person" if len(see) == 2 else \
        "HR and managers" if "manager" in see else "HR and the person"


def set_values(cx, e, data, effective):
    """Store {field id: value} on one person, logging what changed. Returns how many changed."""
    vals, n, rows = dict(e["custom"] or {}), 0, []
    for f in all_fields(cx.company):
        if f["id"] not in data:
            continue
        v, old = clean(f, data[f["id"]]), vals.get(f["id"])
        if v == old:
            continue
        rows.append((f["label"], show(f, old), show(f, v) or "(empty)"))
        if v is None:
            vals.pop(f["id"], None)
        else:
            vals[f["id"]] = v
        n += 1
    if n:
        e["custom"] = vals
        for label, old, new in rows:
            W.log(cx.company, e, "custom", label, old, new, cx.name, effective=effective)
    return n


def _taken():
    from . import Reports, Staff
    return {x.lower() for x in Staff.LABELS.values()} | {x.lower() for _, x in Reports.FIELDS} | set(Staff.IMPORT_COLUMNS)


def _keep(company, fields):
    s = dict(company["settings"] or {})
    s["fields"] = fields
    company["settings"] = s


def _reply(cx):
    people = W.active_people(cx.company)
    out = []
    for f in all_fields(cx.company):
        out.append(dict(f, who=who(f), used=len([e for e in people if (e["custom"] or {}).get(f["id"]) is not None])))
    return C.ok(fields=out, people=len(people))


@anvil.server.callable(require_user=True)
def list_fields():
    cx = W.ctx()
    W.require_admin(cx)
    return _reply(cx)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def save_field(field_id, data):
    """Add a field (field_id None) or change its name, choices or who sees it. The type stays once people have values."""
    cx = W.ctx()
    W.require_admin(cx)
    if not isinstance(data, dict):
        return C.fail("Nothing to save.")
    fields = all_fields(cx.company)
    mine = next((f for f in fields if f["id"] == field_id), None)
    if field_id and mine is None:
        return C.fail("That field isn't there any more.")
    label = C.text(data.get("label"), 40)
    if len(label) < 2:
        return C.fail("Give the field a name.")
    if label.lower() in _taken():
        return C.fail("%s is already a field in the app. Choose another name." % label)
    if any(f["label"].lower() == label.lower() for f in fields if f is not mine):
        return C.fail("You already have a field called %s." % label)
    kind = data.get("type") if data.get("type") in TYPES else "text"
    choices = []
    if kind == "choice":
        given = data.get("choices")
        for c in (given if isinstance(given, list) else str(given or "").replace("\n", ",").split(","))[:60]:
            c = C.text(c, 60)
            if c and c.lower() not in [x.lower() for x in choices]:
                choices.append(c)
        if len(choices) < 2:
            return C.fail("Give at least two choices, separated by commas.")
    see = [w for w in ("manager", "person") if w in (data.get("see") or [])]
    if mine is None:
        if len(fields) >= MAX_FIELDS:
            return C.fail("That's the limit of %d fields. Delete one first." % MAX_FIELDS)
        fields.append({"id": _secrets.token_hex(4), "label": label, "type": kind, "choices": choices, "see": see})
    else:
        if kind != mine["type"] and any((e["custom"] or {}).get(mine["id"]) is not None
                                        for e in app_tables.employees.search(company=cx.company)):
            return C.fail("People already have values here, so the type can't change. Add a new field instead.")
        if label != mine["label"]:   # reports on past days look values up by this name
            for r in app_tables.changes.search(company=cx.company, kind="custom", field=mine["label"]):
                r["field"] = label
        mine.update(label=label, type=kind, choices=choices, see=see)
    _keep(cx.company, fields)
    return _reply(cx)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def delete_field(field_id):
    """Remove a field and everything stored in it, its history included."""
    cx = W.ctx()
    W.require_admin(cx)
    fields = all_fields(cx.company)
    mine = next((f for f in fields if f["id"] == field_id), None)
    if mine is None:
        return _reply(cx)
    for e in app_tables.employees.search(company=cx.company):
        vals = dict(e["custom"] or {})
        if vals.pop(field_id, None) is not None:
            e["custom"] = vals
    for r in list(app_tables.changes.search(company=cx.company, kind="custom", field=mine["label"])):
        r.delete()
    _keep(cx.company, [f for f in fields if f["id"] != field_id])
    W.log(cx.company, cx.me, "system", "Own fields", mine["label"], "(deleted)", W.name(cx.me))
    return _reply(cx)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def save_custom(emp_id, data, effective=None):
    """HR fills in a person's own fields."""
    cx = W.ctx()
    W.require_admin(cx)
    e = W.emp_in(cx, emp_id)
    if e is None or not isinstance(data, dict):
        return C.fail("That person isn't in your company.")
    from . import AsOf
    eff = AsOf.parse_day(effective) if effective else C.now().date()
    if eff is None:
        return C.fail("The effective date isn't a date.")
    if eff > C.now().date():
        return C.fail("Choose today or a day in the past.")
    try:
        n = set_values(cx, e, data, eff)
    except ValueError as err:
        return C.fail(str(err))
    return C.ok(changed=n)
