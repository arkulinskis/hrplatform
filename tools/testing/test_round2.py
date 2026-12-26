"""Tests for the second New Dawn round: every server function tried by the wrong person, the access review, imports, leave rules,
signing, dates, payroll layouts, first week pages, the suggestion box and the who's away screen.

    python tools/testing/test_round2.py        -> prints ALL OK, or the first failure
"""
import datetime as dt
import hashlib
import importlib
import inspect
import io
import json
import os
import pathlib
import shutil
import sys
import tempfile
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
_tmp = pathlib.Path(tempfile.mkdtemp())
shutil.copytree(PROJECT / "server_code", _tmp / "app")
(_tmp / "app" / "__init__.py").write_text("")
os.environ["ANVIL_APP_YAML"] = str(PROJECT / "anvil.yaml")
sys.path[:0] = [str(HERE / "mock"), str(_tmp)]
import anvil  # noqa: E402
import anvil.secrets  # noqa: E402
import anvil.server  # noqa: E402
import anvil.users  # noqa: E402
anvil.secrets.SECRETS["admin_emails"] = "admin@example.com"
from anvil.tables import app_tables as T  # noqa: E402

M = {p.stem: importlib.import_module("app." + p.stem) for p in sorted((PROJECT / "server_code").glob("*.py"))}
now = dt.datetime.now(dt.timezone.utc)
today = now.date()


def call(name, *args):
    return anvil.server.call(name, *args)


def as_user(row):
    anvil.users.CURRENT[0] = row
    anvil.server.session.use(row.get_id() if row is not None else None)


def denied(name, *args):
    try:
        call(name, *args)
    except anvil.server.PermissionDenied:
        return True
    return False


def ok(r, msg=""):
    assert isinstance(r, dict) and r.get("ok", True) is not False, (msg, r)
    return r


def bad(r, msg=""):
    assert isinstance(r, dict) and r.get("ok") is False and r.get("error"), (msg, r)
    return r


def person(email):
    return T.users.add_row(email=email, enabled=True, signed_up=now, display_name=email.split("@")[0].title())


def account(emp, email):
    """Give a sample person an account the way an invite does."""
    as_user(hr)
    code = ok(call("invite_code", emp.get_id()))["code"]
    u = person(email)
    as_user(u)
    ok(call("join_company", code))
    return u


def emp(first):
    return next(e for e in T.employees.search(company=co) if e["first_name"] == first)


hr = person("hr@example.com")
as_user(hr)
ok(call("create_company", "Acme Robotics", "Canada", "CAD", "Head of People", True))
co = T.companies.get(name="Acme Robotics")
me = T.employees.get(user=hr)
kwame, lena, bart, marc, noor = emp("Kwame"), emp("Lena"), emp("Bartholomew"), emp("Marc"), emp("Noor")
u_kwame, u_lena, u_marc, u_noor = [account(e, n + "@example.com") for e, n in ((kwame, "kwame"), (lena, "lena"), (marc, "marc"), (noor, "noor"))]
rival = person("rival@example.com")
as_user(rival)
ok(call("create_company", "Rival Ltd", "Canada", "CAD", "Boss", False))
other = T.companies.get(name="Rival Ltd")
stranger = person("stranger@example.com")
marc["end_date"] = today - dt.timedelta(days=1)

# ---------------------------------------------------------------- private data gets marks nobody else may ever see
as_user(hr)
kwame.update(address="MARK-address", phone="MARK-phone", personal_email="MARK-mail", emergency={"name": "MARK-emergency"}, hr_notes="MARKHR-notes", pay_rate=137913.0,
             birthday=dt.date(1961, 3, 4))
kind = T.leave_types.search(company=co)[0]
nxt = today + dt.timedelta(days=(7 - today.weekday()) + 28)
as_user(u_kwame)
q1 = ok(call("request_time_off", kind.get_id(), nxt.isoformat(), nxt.isoformat(), "MARK-note", None, ""))["request"]
as_user(u_lena)
ok(call("decide_request", q1["id"], False, "MARK-answer"))
as_user(u_kwame)
q2 = ok(call("request_time_off", kind.get_id(), (nxt + dt.timedelta(days=1)).isoformat(), (nxt + dt.timedelta(days=1)).isoformat(), "MARK-note", None, ""))["request"]
as_user(hr)
permit = ok(call("save_date", None, kwame.get_id(), "permit", "MARK-permit", (today + dt.timedelta(days=20)).isoformat(), 30))["date"]
paper = anvil.BlobMedia("text/plain", b"The text to sign.", name="paper.txt")
doc = ok(call("sign_send", "MARK-contract", paper, None, "Please", None, [kwame.get_id(), noor.get_id()]))
sig = T.signatures.get(doc=T.sign_docs.get_by_id(doc["id"]), employee=kwame)
week = ok(call("save_first_week", kwame.get_id(), {"hello": "MARK-hello", "plan": []}, None))

IDS = {"emp_id": kwame.get_id(), "employee_id": kwame.get_id(), "person_id": kwame.get_id(), "req_id": q2["id"], "request_id": q2["id"], "date_id": permit["id"], "doc_id": doc["id"],
       "sig_id": sig.get_id(), "public_id": "sample", "emp_ids": [kwame.get_id()], "user_id": u_kwame.get_id()}


def row_of(table):
    r = getattr(T, table).search(company=co) if table != "users" else []
    return r[0].get_id() if len(r) else "nope"


GUESS = {"job_id": "jobs", "candidate_id": "candidates", "cand_id": "candidates", "checklist_id": "checklists", "task_id": "tasks", "policy_id": "policies", "plan_id": "plans",
         "holiday_id": "holidays", "type_id": "leave_types", "review_id": "reviews", "cycle_id": "cycles", "goal_id": "goals", "asset_id": "assets", "file_id": "files",
         "survey_id": "surveys", "ann_id": "announcements", "announcement_id": "announcements", "import_id": "leave_imports"}


def arg(p):
    n = p.name
    if n in IDS:
        return IDS[n]
    if n in GUESS:
        try:
            return row_of(GUESS[n])
        except Exception:
            return "nope"
    if n in ("data", "layout", "options", "changes", "spec", "fields", "values", "answers"):
        return {"title": "x", "cols": [{"head": "A", "source": "rate"}], "fields": ["pay_rate"]}
    if n in ("start", "a", "s"):
        return (today - dt.timedelta(days=20)).isoformat()
    if n in ("end", "b", "e", "day", "until", "due", "due_date", "date"):
        return today.isoformat()
    if n in ("checks", "keys", "items"):
        return []
    if n.endswith("_id") or n == "id":
        return kwame.get_id()
    if p.default is not inspect.Parameter.empty and p.default is not None:
        return p.default
    return "some words here"


def text_of(r):
    if hasattr(r, "get_bytes"):
        return r.get_bytes().decode("latin-1")
    return json.dumps(r, default=str)


ODD: dict = {}


def sweep(user, skip=()):
    """{name: text of the reply} for every function, called with this company's real ids. PermissionDenied is a good answer."""
    out = {}
    for name, (f, need) in sorted(anvil.server.CALLABLES.items()):
        if name in skip:
            continue
        as_user(user)
        args = [arg(p) for p in inspect.signature(f).parameters.values() if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        try:
            out[name] = text_of(call(name, *args))
        except anvil.server.PermissionDenied:
            pass
        except (AttributeError, TypeError, ValueError, KeyError) as e:   # nonsense arguments: an error tells nothing
            ODD.setdefault(name, repr(e)[:90])
            assert "MARK" not in repr(e)
    return out


def snapshot():
    out = {}
    for t in ("employees", "leave_requests", "leave_adjustments", "leave_types", "holidays", "sign_docs", "signatures", "reminders", "welcomes", "suggestions", "companies",
              "changes", "leave_imports", "access_reviews", "goals", "policies"):
        rows = getattr(T, t).search() if t == "companies" else getattr(T, t).search(company=co)
        out[t] = sorted(repr([r.get_id()] + [(c, (r[c].get_id() if hasattr(r[c], "get_id") else r[c])) for c in sorted(dict(r))]) for r in rows if t != "companies" or r == co)
    return out


# stranger, leaver, HR of another company, signed-out visitor: nothing of this company is told, nothing changes
ACCOUNT = ("create_company", "join_company", "demo_load", "demo_remove")
for who in (None, stranger, u_marc, rival):
    before = snapshot()
    said = sweep(who, ACCOUNT)
    after = snapshot()
    for t in before:
        assert before[t] == after[t], (who and who["email"], "changed", t)
    for name, text in said.items():
        assert "MARK" not in text and "137913" not in text and "Kwame" not in text.replace("kwame@", ""), (who and who["email"], name, text[:400])

# a colleague: may use the app, but sees none of the private marks and changes nobody else's record
before = snapshot()
said = sweep(u_noor, ACCOUNT)
for name, text in said.items():
    hit = [m for m in ("MARK-address", "MARK-phone", "MARK-mail", "MARK-emergency", "MARKHR", "137913", "MARK-note", "MARK-answer", "MARK-permit", "MARK-hello", "1961") if m in text]
    assert not hit, ("colleague", name, hit, text[:300])
after = snapshot()
for t in ("employees", "leave_adjustments", "leave_types", "holidays", "sign_docs", "reminders", "welcomes", "companies", "leave_imports", "access_reviews", "policies"):
    a, b = [[x for x in s[t] if noor.get_id() not in x and marc.get_id() not in x] for s in (before, after)]
    assert a == b, ("colleague changed", t, set(b) - set(a))

# the manager: pay and time off, but no address, no HR notes; and the person: everything but HR notes, the permit date and the plan
said = sweep(u_lena, ACCOUNT + ("decide_request", "cancel_request", "update_person", "delete_date", "finish_date", "save_date", "save_first_week", "first_week_link"))
for name, text in said.items():
    hit = [m for m in ("MARK-address", "MARK-phone", "MARK-mail", "MARK-emergency", "MARKHR", "1961") if m in text]
    assert not hit, ("manager", name, hit)
assert "137913" in said["get_person"] and "MARK-permit" in said["dates_overview"]
said = sweep(u_kwame, ACCOUNT + ("sign_now", "sign_decline", "cancel_request"))
for name, text in said.items():
    hit = [m for m in ("MARKHR", "MARK-permit") if m in text]
    assert not hit, ("the person", name, hit)
kwame.update(address="MARK-address")

# ---------------------------------------------------------------- the access review says what the rules say
as_user(hr)
d = ok(call("access_overview"))
rows = {r["label"]: r for r in ok(call("access_matrix", kwame.get_id()))["rows"]}
names = lambda k: " | ".join(rows[k]["names"])  # noqa: E731
assert rows["Name, job, team, manager, start date, work email"]["wide"]
assert "Lena" in names("Pay") and "Kwame" in names("Pay") and "Noor" not in names("Pay")
assert "Lena" not in names("Personal details: address, phone, birth year, emergency contact")
assert "Lena" in names("Probation, permit and renewal dates") and "Kwame" not in names("Probation, permit and renewal dates")
assert "Kwame" not in names("HR notes, and changes planned for later") and "HR: " in names("HR notes, and changes planned for later")
log = call("access_lines")
assert log["total"] and any(x["kind"] == "refused" for x in call("access_lines", "refused")["items"]), "a leaver who tries is noted"
assert not [n for n in anvil.server.CALLABLES if "log" in n and ("delete" in n or "clear" in n)]
assert not any("sugg" in (r["what"] or "").lower() for r in T.access_log.search())
old = T.access_log.add_row(company=co, person=me, kind="export", what="old", when=now - dt.timedelta(days=401))
n = len(T.access_log.search(company=co, kind="export"))
ok(call("export_people_csv", True))
ok(call("payroll_export", (today - dt.timedelta(days=30)).isoformat(), today.isoformat()))
call("access_overview")
assert len(T.access_log.search(company=co, kind="export")) == n + 1, "two more, the old one gone"
bad(call("access_sign_off", ["admins"]))
r = ok(call("access_sign_off", [k["key"] for k in d["checks"]], "fine"))
assert r["due"] > (today + dt.timedelta(days=360)).isoformat() and call("access_overview")["reviews"][0]["note"] == "fine"
csv_text = ok(call("run_report", {"fields": ["title"]}, today.isoformat()))
assert csv_text["csv"] is None and ok(call("run_report", {"fields": ["title"]}, today.isoformat(), True))["csv"]

was = call("get_company")["departments"]
ok(call("save_list", "departments", was + ["Legal A"], was))
ok(call("save_list", "departments", was[1:] + ["Legal B"], was))
assert call("get_company")["departments"] == was[1:] + ["Legal A", "Legal B"], "two people changing the same list both keep their change"
ok(call("save_list", "departments", was))

# ---------------------------------------------------------------- time off import
D = M["Dates"]
assert D.parse("03/04/2027", "dmy") == dt.date(2027, 4, 3) and D.parse("03/04/2027", "mdy") == dt.date(2027, 3, 4) and D.parse("31.12.2026", "dmy") == dt.date(2026, 12, 31) and D.parse("31.12.2026", "mdy") is None
assert D.order_of(["03/04/2027"]) == "unsure" and D.order_of(["13/04/2027", "02/03/2027"]) == "dmy" and D.order_of(["13/04/2027", "02/13/2027"]) == "mixed"
as_user(u_noor)
assert denied("leave_import_check", None, "Name\tLeft\nKwame Mensah\t3") and denied("leave_import_apply", "x") and denied("leave_import_undo", "x")
as_user(hr)
vac = next(t for t in T.leave_types.search(company=co) if t["name"] == "Vacation")


def left(e):
    return next(b for b in M["Leave"].balances(e) if b["type_id"] == vac.get_id())["left"]


was = {e.get_id(): left(e) for e in (kwame, lena, bart)}
sheet = "Vacation 2026\n\nNom;Droit;Reporté;Pris;Solde;Notes\nKwame Mensah;20;2,5;4,5;18;secret remark\nFischer, Lena;25;0;30;-5;\nBart Wolfe;15;0;1;14;\nNobody Known;10;0;0;10;\nKwame Mensah;1;1;1;1;\n"
c = ok(call("leave_import_check", None, sheet))
assert c["mode"] == "balances" and "secret remark" not in json.dumps(c["rows"]) and c["ignored"] == ["Notes"], c["ignored"]
by = {(r["name"], r["line"]): r for r in c["rows"]}
assert by[("Kwame Mensah", 2)]["ok"] and "twice" in by[("Kwame Mensah", 6)]["issues"] and by[("Fischer, Lena", 3)]["ok"]
b = by[("Bart Wolfe", 4)]
assert not b["ok"] and b["person_id"] is None, "an unsure name is never matched by itself"
opt = {"people": {b["key"]: bart.get_id(), by[("Nobody Known", 5)]["key"]: "skip"}}
r = ok(call("leave_import_apply", sheet, opt))
assert r["done"] == 3 and r["skipped"] == 2, r
pend = {e.get_id(): next(b for b in M["Leave"].balances(e) if b["type_id"] == vac.get_id())["pending"] for e in (kwame, lena, bart)}
used = next(b for b in M["Leave"].balances(kwame) if b["type_id"] == vac.get_id())["used"]   # days in the app the file doesn't know are never given back
assert used > 4.5 and "more than the file" in by[("Kwame Mensah", 2)]["notes"]
assert abs(left(kwame) - (18 - (used - 4.5) - pend[kwame.get_id()])) < 0.01, (left(kwame), used, pend)
assert abs(left(lena) - (-5 - pend[lena.get_id()])) < 0.01, left(lena)
bu = next(b for b in M["Leave"].balances(bart) if b["type_id"] == vac.get_id())["used"]
assert abs(left(bart) - (14 - max(0, bu - 1) - pend[bart.get_id()])) < 0.01, left(bart)
assert "already imported" in call("leave_import_check", None, sheet, opt)["rows"][0]["issues"]
u = ok(call("leave_import_undo", r["imports"][0]["id"]))
assert {e.get_id(): left(e) for e in (kwame, lena, bart)} == was and u["imports"][0]["status"] == "undone"
bad(call("leave_import_undo", r["imports"][0]["id"]))
mon = today + dt.timedelta(days=(7 - today.weekday()) + 63)
hol = {h["date"] for h in T.holidays.search(company=co)}
while any(mon + dt.timedelta(days=i) in hol for i in range(5)):
    mon += dt.timedelta(days=7)
f = lambda d: d.strftime("%d/%m/%Y")  # noqa: E731
sheet = "Employee,Start,End,Days,Half day,Type\n%s,%s,%s,2.5,,Vacation\n%s,%s,%s,0.5,afternoon,Vacation\n%s,%s,%s,1,,Nonsense\n" % (
    kwame["work_email"], f(mon), f(mon + dt.timedelta(days=2)), "Lena Fischer", f(mon), f(mon), "Lena Fischer", f(mon + dt.timedelta(days=1)), f(mon + dt.timedelta(days=1)))
sheet = sheet.replace("Employee,", "Email,").replace("Lena Fischer", lena["work_email"])
c = ok(call("leave_import_check", None, sheet, {"order": "dmy"}))
assert [x["ok"] for x in c["rows"]] == [True, True, False], c["rows"]
r = ok(call("leave_import_apply", sheet, {"order": "dmy"}))
got = sorted((x["start"], x["end"], x["days"], x["part"]) for x in T.leave_requests.search(company=co) if x["batch"] and x["employee"] == kwame)
assert got == [(mon, mon + dt.timedelta(days=1), 2, None), (mon + dt.timedelta(days=2), mon + dt.timedelta(days=2), .5, "am")], got
assert [x["part"] for x in T.leave_requests.search(company=co) if x["batch"] and x["employee"] == lena] == ["pm"]
assert "already in the app" in call("leave_import_check", None, sheet, {"order": "dmy"})["rows"][0]["issues"]
ok(call("leave_import_undo", r["imports"][0]["id"]))
assert not [x for x in T.leave_requests.search(company=co) if x["batch"]]
c = ok(call("leave_import_check", None, "Name,Start\nKwame Mensah,03/04/%d\n" % (today.year + 1)))
assert not c["ready"] and not c["good"], "two ways to read a date: nothing is ready until HR chooses"
assert "error" in bad(call("leave_import_check", None, "hello\nworld"))
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>Name</t></si><si><t>Left</t></si><si><t>Lena Fischer</t></si></sst>')
    z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>'
               '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="C2"><v>7.5</v></c></row></sheetData></worksheet>')
c = ok(call("leave_import_check", anvil.BlobMedia("application/zip", buf.getvalue(), name="x.xlsx")))
assert c["rows"][0]["ok"] and "7.5 days after" in c["rows"][0]["text"], c["rows"]
bad(call("leave_import_check", anvil.BlobMedia("application/zip", b"PK broken", name="x.xlsx")))

# ---------------------------------------------------------------- Québec
Q = M["Quebec"]
assert Q.minimum(dt.date(2026, 4, 1), 2026)[0] == 1 and Q.minimum(dt.date(2025, 5, 1), 2026)[0] == 10 and Q.minimum(dt.date(2023, 5, 1), 2026)[0] == 15
assert Q.minimum(dt.date(2023, 5, 2), 2026)[0] == 10 and Q.minimum(dt.date(2026, 5, 1), 2026)[0] == 0 and Q.minimum(dt.date(2025, 5, 20), 2026)[0] == 10
assert [d.isoformat() for d, _ in Q.holidays(2027)] == ["2027-01-01", "2027-03-26", "2027-05-24", "2027-06-24", "2027-07-01", "2027-09-06", "2027-10-11", "2027-12-25"]
assert [d.isoformat() for d, _ in Q.holidays(2029, "monday")][1:5] == ["2029-04-02", "2029-05-21", "2029-06-24", "2029-07-02"]
as_user(hr)
adj = len(T.leave_adjustments.search(company=co))
assert not ok(call("quebec_overview"))["on"]
bad(call("quebec_holidays"))
ok(call("quebec_set", True, "friday", vac.get_id()))
o = ok(call("quebec_overview"))
assert o["on"] and o["people"] and len(T.leave_adjustments.search(company=co)) == adj, "turning it on changes no balance"
assert all(r["url"].startswith("https://www.cnesst.gouv.qc.ca/") for r in o["rules"])
ok(call("quebec_holidays"))
assert all(h["have"] for h in ok(call("quebec_overview"))["holidays"])
vac["allowance"] = 5
low = [p for p in ok(call("quebec_overview"))["people"] if p["gap"]]
assert low
ok(call("quebec_raise", [low[0]["id"]]))
assert next(p for p in ok(call("quebec_overview"))["people"] if p["id"] == low[0]["id"])["gap"] == 0
vac["allowance"] = 20

# ---------------------------------------------------------------- ask from a chat, approve
as_user(u_noor)
r = ok(call("ask_read", "vacation 5 to 7 jan", today.isoformat()))
assert r["start"][5:] == "01-05" and r["end"][5:] == "01-07" and r["type_id"] == vac.get_id()
r = ok(call("ask_read", "something odd", today.isoformat()))
assert not r["start"] and not r["type_id"]
bad(call("ask_status", q2["id"]), "a colleague with the link learns nothing")
as_user(u_lena)
assert ok(call("ask_status", q2["id"]))["request"]["can_decide"]

# ---------------------------------------------------------------- the wall screen
as_user(hr)
key = ok(call("away_link", "create"))["key"]
T.leave_requests.add_row(company=co, employee=kwame, leave_type=kind, start=today, end=today + dt.timedelta(days=9), days=5, status="approved", note="MARK-note", created=now)
as_user(None)
b = json.dumps(ok(call("away_board", key, today.isoformat())))
feed = anvil.server.ENDPOINTS["/away"](key=key).body
for text in (b, feed if isinstance(feed, str) else feed.decode()):
    assert "Kwame" in text and "Mensah" not in text and "MARK" not in text and not any(t["name"] in text for t in T.leave_types.search(company=co)), text
as_user(hr)
new = ok(call("away_link", "create"))["key"]
bad(call("away_board", key))
ok(call("away_link", "off"))
bad(call("away_board", new))
assert anvil.server.ENDPOINTS["/away"](key=new).status == 404

# ---------------------------------------------------------------- signing
as_user(u_noor)
bad(call("sign_get", sig.get_id())), bad(call("sign_now", sig.get_id(), "Noor Haddad", True))
assert call("sign_file", sig.get_id()) is None and call("sign_file", None, doc["id"]) is None and call("sign_copy", sig.get_id()) is None
as_user(u_kwame)
sig["opened"] = None
bad(call("sign_now", sig.get_id(), "Kwame Mensah", True), "open it first")
assert call("sign_file", sig.get_id()).get_bytes() == b"The text to sign."
bad(call("sign_now", sig.get_id(), "Kwame Mensah", False))
ok(call("sign_now", sig.get_id(), "Kwame Mensah", True))
bad(call("sign_now", sig.get_id(), "Kwame Mensah", True))
assert sig["sha"] == hashlib.sha256(b"The text to sign.").hexdigest()
z = zipfile.ZipFile(io.BytesIO(call("sign_copy", sig.get_id()).get_bytes()))
assert z.read("paper.txt") == b"The text to sign." and sig["sha"] in z.read("signature-record.html").decode() and "matches the fingerprint" in z.read("signature-record.html").decode()
as_user(hr)
bad(call("sign_delete", doc["id"]), "a signed document stays")
assert ok(call("sign_remind", doc["id"]))["reminded"] == 1
as_user(u_noor)
assert any(n["kind"] == "sign" and "reminded" in n["sub"] for n in call("get_home")["needs"])
as_user(hr)
many = [e.get_id() for e in T.employees.search(company=co) if e["status"] == "active"][:11]
M["Workspace"].pack_unlocked = lambda cx: False
r = bad(call("sign_send", "Another paper", paper, None, "", None, many))
assert r["locked"] and call("sign_overview")["used"] == 2, r

# ---------------------------------------------------------------- dates
as_user(u_lena)
bad(call("save_date", None, noor.get_id(), "probation", "", today.isoformat()), "not your report")
fd = ok(call("dates_link"))["feed"].split("key=")[1]
body = anvil.server.ENDPOINTS["/dates"](key=fd).body
assert "MARK-permit" not in body and "a date to check" in body and "Kwame" in body
boss = kwame["manager"]
kwame["manager"] = noor
assert "Kwame" not in anvil.server.ENDPOINTS["/dates"](key=fd).body, "the address follows what the person may see today"
kwame["manager"] = boss
r = ok(call("finish_date", permit["id"], (today + dt.timedelta(days=400)).isoformat()))
bad(call("finish_date", permit["id"]))
assert len(T.reminders.search(employee=kwame, done_on=None)) == 1

# ---------------------------------------------------------------- payroll layouts
as_user(hr)
st = ok(call("payroll_setup"))
lay = {"name": "Our provider", "cols": [{"head": "ID", "source": "email"}, {"head": "Code", "source": "fixed", "fixed": "=1+1"}, {"head": "Rate", "source": "rate"}, {"head": "Off", "source": "paid"},
                                        {"head": "Hours off", "source": "paid_h"}], "decimal": ",", "sep": "semicolon", "hours": "7,5"}
s, e = (today - dt.timedelta(days=90)).isoformat(), (today + dt.timedelta(days=14)).isoformat()
p = ok(call("payroll_preview", lay, s, e))
assert p["control"]["ok"] and p["control"]["paid"] > 0 and p["rows"][0][1].startswith("'="), p["control"]
if st["locked"]:
    assert call("payroll_save", lay).get("locked") and call("payroll_file", lay, s, e).get("locked")
M["Workspace"].pack_unlocked = lambda cx: True
r = ok(call("payroll_save", lay))
bad(call("payroll_save", dict(lay)), "same name twice")
n = len(T.access_log.search(company=co, kind="export"))
file = ok(call("payroll_file", r["layouts"][0], s, e))
assert file["csv"].startswith("ID;Code;Rate;Off;Hours off") and len(T.access_log.search(company=co, kind="export")) == n + 1
bad(call("payroll_preview", lay, e, s))

# ---------------------------------------------------------------- first week
as_user(u_noor)
bad(call("first_week", kwame.get_id()))
kwame["start_date"], keep = today, kwame["start_date"]
as_user(u_lena)
ok(call("save_first_week", kwame.get_id(), {"hello": "Hi", "plan": [{"day": 9, "title": "Lunch"}], "people": [lena.get_id()], "docs": []}, (today + dt.timedelta(days=5)).isoformat()))
wk = ok(call("first_week_link", kwame.get_id()))["key"]
as_user(None)
w = json.dumps(ok(call("welcome_page", wk)))
assert "Lena" in w and "Fischer" not in w and "Mensah" not in w and "@" not in w and "137913" not in w, w
T.welcomes.get(token=wk)["until"] = today - dt.timedelta(days=1)
bad(call("welcome_page", wk))
kwame["start_date"] = keep

# ---------------------------------------------------------------- the suggestion box
as_user(u_noor)
k = "ab" * 24
S = M["Suggest"]
st = ok(call("suggest_state", []))
assert not st["open"] and st["have"] == 3, st
bad(call("suggest_send", "Please fix the zebra lamp", k), "closed under five people")
extra = [account(emp(n), n.lower() + "@example.com") for n in ("Yuki", "Diego", "Grace", "Oliver")]
as_user(u_noor)
lines = len(T.access_log.search(company=co))
ok(call("suggest_state", [k]))
ok(call("suggest_send", "Please fix the zebra lamp", k))
t = T.suggestions.get(key_hash=hashlib.sha256(k.encode()).hexdigest())
assert "noor" not in json.dumps(dict(t), default=str).lower() and set(t["messages"][0]) == {"from", "text", "week"}
assert len(T.access_log.search(company=co)) <= lines + 1 and k not in json.dumps([dict(x) for x in T.suggestions.search()], default=str)
as_user(hr)
assert not [x for x in ok(call("suggest_state"))["threads"] if not x["sample"]], "nothing arrives in the week it was written"
assert "zebra" not in json.dumps(call("export_company"), default=str)
ms = t["messages"]
ms[0]["week"] = (today - dt.timedelta(days=today.weekday() + 7)).isoformat()
t["messages"] = ms
for r in T.access_log.search(company=co, kind="signin"):
    r["when"] = now - dt.timedelta(days=60)
assert not [x for x in ok(call("suggest_state"))["threads"] if not x["sample"]], "too few people came by since"
for x in [u_noor, u_lena] + extra:
    M["Access"].log(co, T.employees.get(user=x), "signin", "x")
as_user(hr)
th = [x for x in ok(call("suggest_state"))["threads"] if not x["sample"]]
assert len(th) == 1 and th[0]["messages"][0]["on"] == (today - dt.timedelta(days=today.weekday())).isoformat() and "week" not in t["messages"][0]
ok(call("suggest_reply", th[0]["id"], "Ordered a new one."))
as_user(u_noor)
assert ok(call("suggest_state", [k]))["mine"][0]["messages"][1]["text"] == "Ordered a new one."
assert not ok(call("suggest_state", ["cd" * 24]))["mine"] and denied("suggest_reply", th[0]["id"], "x")

if "-v" in sys.argv:
    print("raised on nonsense arguments:", ODD)
print("ALL OK (%d functions tried as a visitor, a stranger, a leaver, another company's HR, a colleague, a manager and the person)" % len(anvil.server.CALLABLES))
