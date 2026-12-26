"""Bring in a vacation spreadsheet (HR): balances (days a year, carried over, taken, left) or a list of dates off.

Two steps on the same text: leave_import_check() shows every row with what would happen, leave_import_apply() does it. People are
matched by email or by their exact name; anything less certain waits until HR picks the person. Dates written 03/04 are only read
once the order is certain or chosen. Balances arrive as corrections with a reason, never as a silent new number, and the
whole import can be undone (every row carries the import's batch id)."""
import csv
import datetime as dt
import difflib
import io
import re
import secrets as _secrets
import xml.etree.ElementTree as ET
import zipfile

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Workspace as W
from . import Dates, Leave

MAX_ROWS = 1500
MAX_TEXT = 400000
HEADS = {
    "name": "name|full name|employee|employee name|person|employe|nom|nom complet|nom de l'employe|staff",
    "first": "first name|first|given name|prenom",
    "last": "last name|last|surname|family name|nom de famille",
    "email": "email|e-mail|work email|courriel|email address",
    "type": "type|leave type|kind|type of leave|absence type|type de conge|category",
    "allowance": "allowance|entitlement|days a year|days per year|annual days|yearly allowance|annual allowance|droit|jours par annee|annual",
    "carried": "carried over|carry over|carryover|carry-over|carried|brought forward|from last year|report|reporte",
    "taken": "taken|used|days taken|days used|pris|utilise|utilises|jours pris",
    "left": "left|remaining|balance|days left|days remaining|available|solde|restant|jours restants",
    "start": "start|from|start date|first day|date from|begin|debut|date de debut|du|date",
    "end": "end|to|until|end date|last day|date to|fin|date de fin|au",
    "days": "days|number of days|duration|jours|nb jours|nombre de jours|total days",
    "part": "part|half|half day|am/pm|morning/afternoon|demi-journee|period",
}
WHICH = {n: k for k, names in HEADS.items() for n in names.split("|")}
LABELS = {"name": "Name", "first": "First name", "last": "Last name", "email": "Email", "type": "Type", "allowance": "Days a year", "carried": "Carried over",
          "taken": "Taken", "left": "Left", "start": "First day", "end": "Last day", "days": "Days", "part": "Half day"}
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


# ------------------------------------------------------------------------------------------- reading the file
def _xlsx(data):
    """The first sheet of an .xlsx as rows of text (only the standard library is available). ValueError when it isn't one."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("This file can't be read. Save it as .xlsx or .csv, or paste the rows.")
    with z:
        names = {i.filename: i.file_size for i in z.infolist()}

        def part(name):
            if names[name] > 30 * 1024 * 1024:
                raise ValueError("That workbook is too large. Copy only the vacation rows into a new one.")
            raw = z.read(name)
            if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                raise ValueError("This file can't be read.")
            return ET.fromstring(raw)
        sheets = sorted((n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)), key=lambda n: int(re.findall(r"\d+", n)[0]))
        if not sheets:
            raise ValueError("There is no sheet in that file.")
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = ["".join(t.text or "" for t in si.iter(NS + "t")) for si in part("xl/sharedStrings.xml").iter(NS + "si")]
        rows = []
        for r in part(sheets[0]).iter(NS + "row"):
            cells: dict = {}
            for c in r.iter(NS + "c"):
                m = re.match(r"^([A-Z]{1,3})", c.get("r") or "")
                col = 0
                for ch in m.group(1) if m else "":
                    col = col * 26 + ord(ch) - 64
                col = col or len(cells) + 1
                v = c.find(NS + "v")
                kind = c.get("t")
                txt = "".join(t.text or "" for t in c.iter(NS + "t")) if kind == "inlineStr" else (v.text or "" if v is not None else "")
                if kind == "s" and txt.isdigit() and int(txt) < len(shared):
                    txt = shared[int(txt)]
                if col <= 60:
                    cells[col] = txt
            rows.append([cells.get(i, "") for i in range(1, max(cells) + 1)] if cells else [])
            if len(rows) > MAX_ROWS + 50:
                break
        return rows


def _text(rows):
    buf = io.StringIO()
    csv.writer(buf, delimiter="\t").writerows(rows)
    return buf.getvalue()


def _table(text):
    sample = text[:3000]
    delim = max("\t;,", key=lambda d: sample.count(d) + (0.5 if d == "\t" else 0))
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=delim)]
    rows = [r for r in rows if any(r)]
    for i, r in enumerate(rows[:10]):   # titles above the real header row are common
        head = [WHICH.get(Dates.plain(c).replace("_", " ").rstrip(":")) for c in r]
        if len([h for h in head if h]) >= 2 and any(h in ("name", "first", "email") for h in head):
            return head, rows[i + 1:], r
    return None, [], rows[0] if rows else []


# ------------------------------------------------------------------------------------------- people
def _name_keys(e):
    out = set()
    for f in (e["first_name"], e["preferred_name"]):
        if f and e["last_name"]:
            out |= {Dates.plain("%s %s" % (f, e["last_name"])), Dates.plain("%s, %s" % (e["last_name"], f)), Dates.plain("%s %s" % (e["last_name"], f))}
        elif f:
            out.add(Dates.plain(f))
    return out


def _match(people, d, chosen):
    """(person or None, how, key, suggestions)"""
    shown = d.get("name") or ("%s %s" % (d.get("first", ""), d.get("last", ""))).strip() or d.get("email", "")
    key = Dates.plain("%s|%s" % (shown, d.get("email", "")))
    if key in chosen:
        if chosen[key] == "skip":
            return None, "skip", key, []
        e = next((p for p in people if p.get_id() == chosen[key]), None)
        if e is not None:
            return e, "you chose", key, []
    mail = Dates.plain(d.get("email"))
    hit = [p for p in people if mail and Dates.plain(p["work_email"]) == mail]
    if len(hit) == 1:
        return hit[0], "email", key, []
    want = Dates.plain(shown)
    hit = [p for p in people if want and want in _name_keys(p)]
    if len(hit) == 1:
        return hit[0], "name", key, []
    if hit:
        return None, "several people have this name", key, [p.get_id() for p in hit]
    near = sorted(((max(difflib.SequenceMatcher(None, want, k).ratio() for k in _name_keys(p) or [""]), p.get_id()) for p in people), reverse=True)
    return None, "not found", key, [i for score, i in near[:3] if score >= 0.6]


# ------------------------------------------------------------------------------------------- working it out
def _options(opt):
    o = opt if isinstance(opt, dict) else {}
    given = o.get("people")
    return {"order": o.get("order") if o.get("order") in ("dmy", "mdy") else "", "type_id": o.get("type_id") or "",
            "included": o.get("included", True) is not False,
            "people": {str(k): str(v) for k, v in given.items() if v} if isinstance(given, dict) else {}}


def _work(cx, text, opt):
    """Every row read, matched and worked out. Writes nothing."""
    head, rows, first = _table(text)
    if head is None:
        raise ValueError("No header row found. It needs a name (or email) column, and for example Days a year, Carried over, Taken, Left, or "
                         "First day and Last day. The first row reads: %s" % (", ".join(c for c in first[:8] if c) or "nothing"))
    if len(rows) > MAX_ROWS:
        raise ValueError("That's more than %d rows. Split the file." % MAX_ROWS)
    has = set(h for h in head if h)
    mode = "dates" if "start" in has else "balances"
    if mode == "balances" and not has & {"allowance", "carried", "taken", "left"}:
        raise ValueError("No numbers found. Name the columns Days a year, Carried over, Taken or Left, or First day and Last day for a list of dates.")
    today = C.now().date()
    people = W.active_people(cx.company)
    kinds = list(app_tables.leave_types.search(tables.order_by("order"), company=cx.company))
    pick = next((t for t in kinds if t.get_id() == opt["type_id"]), None)
    if pick is None:
        pick = next((t for t in kinds if "vacation" in Dates.plain(t["name"]) or "vacances" in Dates.plain(t["name"])), kinds[0] if kinds else None)
    raw = [{h: r[i] for i, h in enumerate(head) if h and i < len(r) and r[i]} for r in rows]
    order = Dates.order_of([v for d in raw for v in (d.get("start"), d.get("end")) if v]) if mode == "dates" else "fine"
    use = opt["order"] or (order if order in ("dmy", "mdy") else "dmy")
    ready = mode != "dates" or bool(opt["order"]) or order not in ("unsure", "mixed")
    hol = Leave.holiday_dates(cx.company)
    reqs: dict = {}
    adj: dict = {}
    for tab, store in ((app_tables.leave_requests, reqs), (app_tables.leave_adjustments, adj)):
        for r in tab.search(company=cx.company):
            if r["employee"] is not None:
                store.setdefault(r["employee"].get_id(), []).append(r)
    out = []
    done = set()
    planned: dict = {}
    for n, d in enumerate(raw, start=2):
        e, how, key, near = _match(people, d, opt["people"])
        row = {"line": n, "name": d.get("name") or ("%s %s" % (d.get("first", ""), d.get("last", ""))).strip() or d.get("email", ""), "key": key, "how": how,
               "near": near, "emp": e, "person": W.name(e) if e is not None else "", "issues": [], "notes": [], "text": "", "adds": [], "books": []}
        out.append(row)
        if how == "skip":
            continue
        if e is None:
            row["issues"].append("choose the person")
        t = pick
        if d.get("type"):
            want = Dates.plain(d["type"])
            t = next((x for x in kinds if Dates.plain(x["name"]) == want), None) or next((x for x in kinds if len(want) > 2 and (want in Dates.plain(x["name"]) or Dates.plain(x["name"]) in want)), None)
        if t is None:
            row["issues"].append("no type of time off called %s" % (d.get("type") or "Vacation"))
        row["type"] = t["name"] if t is not None else ""
        if mode == "balances":
            _balance(row, d, e, t, today, opt, reqs, adj, kinds, done)
        else:
            _booking(row, d, e, t, today, use if ready else None, hol, reqs, adj, planned)
        row["ok"] = not row["issues"]
    return {"mode": mode, "rows": out, "order": order, "use": use, "ready": ready, "type": pick, "kinds": kinds, "people": people,
            "columns": [LABELS[h] for h in head if h], "ignored": [c for c, h in zip(first, head) if c and not h]}


def _num(row, d, key):
    if not d.get(key):
        return None
    n = Dates.number(d[key])
    if n is None or abs(n) > 400:
        row["issues"].append("%s isn't a number of days: %s" % (LABELS[key], d[key][:20]))
        return None
    return round(n, 2)


def _balance(row, d, e, t, today, opt, reqs, adj, kinds, done):
    allow, carry, taken, left = (_num(row, d, k) for k in ("allowance", "carried", "taken", "left"))
    if allow is None and carry is None and taken is None and left is None and not row["issues"]:
        row["issues"].append("no numbers in this row")
    if e is None or t is None or row["issues"]:
        return
    if not t["allowance"]:
        row["issues"].append("%s has no yearly limit, so it has no balance" % t["name"])
        return
    i, ti = e.get_id(), t.get_id()
    if (i, ti) in done:
        row["issues"].append("this person is in the file twice")
        return
    done.add((i, ti))
    mine = adj.get(i, [])
    if any(a["batch"] and a["leave_type"] == t and a["year"] == today.year for a in mine):
        row["issues"].append("already imported this year: undo that import first")
        return
    b = next(x for x in Leave.balances(e, today.year, None, kinds, reqs.get(i, []), mine) if x["type_id"] == ti)
    a_, c_ = b["base"] if allow is None else allow, b["carried"] if carry is None else carry
    inside = b["used"] if opt["included"] else 0   # days already in this app that the sheet's "taken" counts too
    if taken is not None:
        before = max(0, taken - inside)
    elif left is not None and opt["included"]:
        before = max(0, a_ + c_ - left - inside)   # only "left" given: the rest of the year was taken before
    else:
        before = 0
    if taken is not None and taken < inside:
        row["notes"].append("the app has %s taken this year, more than the file" % Leave.C_days(b["used"]))
    adds = [("Days a year in your spreadsheet: %g" % a_, a_ - b["base"]), ("Carried over from last year: %g" % c_, c_ - b["carried"]),
            ("Taken before the import: %g" % before, -before)]
    if left is not None and taken is not None:
        diff = left - (a_ + c_ - taken)
        if abs(diff) >= 0.01:
            adds.append(("To match the %g days left in your spreadsheet" % left, diff))
            row["notes"].append("the file's own numbers give %g left, it says %g; the app follows %g" % (a_ + c_ - taken, left, left))
    if b["adjusted"]:
        row["notes"].append("has corrections of %+g already, which stay" % b["adjusted"])
    row["adds"] = [(why, round(n, 2)) for why, n in adds if abs(n) >= 0.01]
    after = b["left"] + sum(n for _, n in row["adds"])
    row["text"] = "%s left now, %s after the import" % (Leave.C_days(round(b["left"], 2)), Leave.C_days(round(after, 2)))
    row["after"] = round(after, 2)
    if after < 0:
        row["notes"].append("below zero")


HALF = re.compile(r"\b(half|demi|0[.,]5)\b")


def _booking(row, d, e, t, today, order, hol, reqs, adj, planned):
    if order is None:
        row["issues"].append("choose the date order above")
        return
    a = Dates.parse(d.get("start"), order)
    b = Dates.parse(d.get("end"), order) if d.get("end") else a
    if a is None or b is None:
        row["issues"].append("can't read the date %s" % (d.get("start") if a is None else d.get("end")))
        return
    if b < a:
        row["issues"].append("the last day is before the first")
        return
    if (b - a).days > 370 or not today.year - 3 <= a.year <= today.year + 2:
        row["issues"].append("the dates are far away or longer than a year: %s to %s" % (a, b))
        return
    given = _num(row, d, "days")
    word = Dates.plain(d.get("part"))
    part = "pm" if re.search(r"\b(pm|afternoon|apres-midi)\b", word) else "am" if re.search(r"\b(am|morning|matin)\b", word) else ""
    count = Leave.working_days(a, b, hol)
    if not count:
        row["issues"].append("only weekends or holidays")
        return
    half = (given is not None and given % 1 == 0.5) or (a == b and (bool(part) or bool(HALF.search(word))))
    books: list = [(a, b, count, None)]
    if half and count == 1:
        books = [(b if a == b else next(x for x in _days(a, b) if Leave.working_days(x, x, hol)),) * 2 + (0.5, part or "am")]
    elif half:   # 2.5 days: whole days, and half of the last one
        last = [x for x in _days(a, b) if Leave.working_days(x, x, hol)]
        books = [(a, last[-2], count - 1, None), (last[-1], last[-1], 0.5, part or "am")]
    if half and not part:
        row["notes"].append("half a day: the morning is used, the file doesn't say")
    total = sum(x[2] for x in books)
    if given is not None and abs(given - total) >= 0.01:
        row["notes"].append("the file says %g days, the app counts %g working days" % (given, total))
    row["text"] = "%s to %s, %s" % (a.isoformat(), b.isoformat(), Leave.C_days(total)) if a != b else "%s, %s" % (a.isoformat(), Leave.C_days(total))
    if e is None or t is None or row["issues"]:
        return
    i = e.get_id()
    for r in reqs.get(i, []):
        if r["status"] in ("approved", "pending") and r["start"] is not None and r["end"] is not None and not (r["end"] < a or r["start"] > b):
            row["issues"].append("already in the app (%s to %s)" % (r["start"], r["end"]))
            return
    if any(not (y < a or x > b) for x, y in planned.get(i, [])):
        row["issues"].append("overlaps another row of this file")
        return
    if a <= today and any(x["batch"] and x["leave_type"] == t and x["year"] == a.year and (x["reason"] or "").startswith("Taken before") for x in adj.get(i, [])):
        row["issues"].append("already counted as taken in the balances you imported")
        return
    planned.setdefault(i, []).append((a, b))
    row["books"] = books


def _days(a, b):
    return [a + dt.timedelta(days=i) for i in range((b - a).days + 1)]


def _read(media, text):
    if media is not None:
        data = media.get_bytes()
        if len(data) > 5 * 1024 * 1024:
            raise ValueError("Files can be up to 5 MB.")
        if data[:2] == b"PK":
            return _text(_xlsx(data))
        if data[:4] == b"\xd0\xcf\x11\xe0":
            raise ValueError("This is an old .xls file. Open it and save it as .xlsx or .csv.")
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("cp1252", "replace")   # what Excel writes on Windows
    return str(text or "")


def _imports(cx):
    return [{"id": r.get_id(), "when": C.iso(r["created"]), "by": r["by_name"] or "", "what": r["summary"] or "", "status": r["status"]}
            for r in app_tables.leave_imports.search(tables.order_by("created", ascending=False), company=cx.company)[:20]]


@anvil.server.callable(require_user=True)
def leave_imports():
    cx = W.ctx()
    W.require_admin(cx)
    return C.ok(imports=_imports(cx))


@anvil.server.callable(require_user=True)
def leave_import_check(media=None, text="", options=None):
    """The check screen. Returns the text too (an .xlsx becomes text once), so the next steps send only that."""
    cx = W.ctx()
    W.require_admin(cx)
    try:
        text = _read(media, text)
        if not text.strip():
            return C.fail("Choose a file or paste the rows first.")
        if len(text) > MAX_TEXT:
            return C.fail("That's too much at once. Split the file.")
        w = _work(cx, text, _options(options))
    except (ValueError, ET.ParseError, KeyError, csv.Error) as err:
        return C.fail(str(err) if isinstance(err, ValueError) and not isinstance(err, UnicodeError) else "This file can't be read. Paste the rows instead.")
    rows = [{"line": r["line"], "name": r["name"], "key": r["key"], "how": r["how"], "near": r["near"], "person": r["person"], "type": r.get("type", ""),
             "person_id": r["emp"].get_id() if r["emp"] is not None else None, "ok": bool(r.get("ok")), "skip": r["how"] == "skip",
             "text": r["text"], "issues": ", ".join(r["issues"]), "notes": ". ".join(r["notes"])} for r in w["rows"]]
    return C.ok(text=text, mode=w["mode"], rows=rows, order=w["order"], use=w["use"], ready=w["ready"], columns=w["columns"], ignored=w["ignored"][:12],
                good=len([r for r in rows if r["ok"]]), type_id=w["type"].get_id() if w["type"] is not None else None,
                types=[{"id": t.get_id(), "name": t["name"]} for t in w["kinds"]],
                people=[{"id": e.get_id(), "name": W.name(e)} for e in sorted(w["people"], key=lambda e: W.name(e).lower())])


@anvil.server.callable(require_user=True)
@tables.in_transaction
def leave_import_apply(text, options=None):
    """Do what the check screen showed: the good rows, all together or not at all."""
    cx = W.ctx()
    W.require_admin(cx)
    try:
        w = _work(cx, str(text or "")[:MAX_TEXT], _options(options))
    except ValueError as err:
        return C.fail(str(err))
    good = [r for r in w["rows"] if r.get("ok")]
    if not good:
        return C.fail("There is no row to import yet.")
    batch, now, year = _secrets.token_hex(8), C.now(), C.now().year
    fix: list = []
    off: list = []
    for r in good:
        e = r["emp"]
        t = next(x for x in w["kinds"] if x["name"] == r["type"])
        for why, n in r["adds"]:
            fix.append(dict(company=cx.company, employee=e, leave_type=t, year=year, days=n, reason=why, by_name=cx.name, created=now,
                            is_demo=bool(e["is_demo"]), batch=batch))
        for a, b, n, part in r["books"]:
            off.append(dict(company=cx.company, employee=e, leave_type=t, start=a, end=b, days=n, part=part, note="", status="approved",
                            decided_by_name=cx.name, decided_at=now, created=now, is_demo=bool(e["is_demo"]), batch=batch))
    app_tables.leave_adjustments.add_rows(fix)
    app_tables.leave_requests.add_rows(off)
    what = "%d %s, %s" % (len(good), "row" if len(good) == 1 else "rows", "balances" if w["mode"] == "balances" else "%s off" % Leave.C_days(sum(float(x["days"]) for x in off)))
    app_tables.leave_imports.add_row(company=cx.company, by_name=cx.name, created=now, kind=w["mode"], status="in", batch=batch, summary=what)
    W.log(cx.company, None, "time", "Time off import", "", what, cx.name)
    return C.ok(done=len(good), skipped=len(w["rows"]) - len(good), what=what, imports=_imports(cx))


@anvil.server.callable(require_user=True)
@tables.in_transaction
def leave_import_undo(import_id):
    """Take a whole import back: every correction and every day off it added, nothing else."""
    cx = W.ctx()
    W.require_admin(cx)
    r = W.row_in(cx, app_tables.leave_imports, import_id)
    if r is None or r["status"] != "in" or not r["batch"]:
        return C.fail("This import was taken back already.")
    n = 0
    for tab in (app_tables.leave_adjustments, app_tables.leave_requests):
        for x in list(tab.search(company=cx.company, batch=r["batch"])):
            x.delete()
            n += 1
    r["status"] = "undone"
    W.log(cx.company, None, "time", "Time off import", r["summary"], "Taken back", cx.name)
    return C.ok(removed=n, imports=_imports(cx))
