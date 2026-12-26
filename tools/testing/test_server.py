"""Server tests against the strict mock of Anvil (tools/testing/mock).

    python tools/testing/test_server.py          -> prints ALL OK, or the first failure

call(name, ...) runs a server function the way the browser does: by name, with require_user enforced,
and the reply must be JSON (a datetime or a row in a reply fails here, like it would break the page).
Add tests for every new server function: the happy path, bad input, and someone who isn't allowed.
"""
import datetime as dt
import importlib
import json
import os
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
_tmp = pathlib.Path(tempfile.mkdtemp())
shutil.copytree(PROJECT / "server_code", _tmp / "app")
(_tmp / "app" / "__init__.py").write_text("")
os.environ["ANVIL_APP_YAML"] = str(PROJECT / "anvil.yaml")  # the mock's tables follow the app's own schema
sys.path[:0] = [str(HERE / "mock"), str(_tmp)]
import anvil.server  # noqa: E402
import anvil.users  # noqa: E402
import anvil.secrets  # noqa: E402
anvil.secrets.SECRETS["admin_emails"] = "admin@example.com"  # the App Secret, faked
from anvil.tables import app_tables as T  # noqa: E402

M = {p.stem: importlib.import_module("app." + p.stem) for p in sorted((PROJECT / "server_code").glob("*.py"))}
now = dt.datetime.now(dt.timezone.utc)


def call(name, *args):
    r = anvil.server.call(name, *args)
    json.dumps(r)  # strict: must be JSON-able
    return r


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
    assert isinstance(r, dict) and r.get("ok"), (msg, r)
    return r


def bad(r, msg=""):
    assert isinstance(r, dict) and r.get("ok") is False and r.get("error"), (msg, r)
    return r


def person(email, name=None, **kw):
    return T.users.add_row(email=email, enabled=True, signed_up=now, display_name=name, **kw)


# ---------------------------------------------------------------------------------- accounts
admin = person("admin@example.com", "The Admin")
ana = person("ana@example.com", "Ana")
bob = person("bob@example.com")

as_user(None)
assert call("get_me") is None
assert denied("update_profile", "X")
as_user(admin)
assert call("get_me")["is_admin"] is True, "ADMIN_EMAILS become admins on first sign-in"
as_user(ana)
me = call("get_me")
assert me["name"] == "Ana" and me["is_admin"] is False
assert ana["last_seen"] is not None
as_user(bob)
assert call("get_me")["name"] == "Bob", "a name comes from the email when none is set"
bad(call("update_profile", " x "))
assert ok(call("update_profile", "  Bob   Stone "))["me"]["name"] == "Bob Stone"

# ---------------------------------------------------------------------------------- feedback
as_user(None)
bad(call("submit_feedback", "bug", "hi"))
ok(call("submit_feedback", "bug", "The button is broken", "guest@example.com", {"page": "#home", "evil": "x" * 9999}))
fb = T.feedback.search()[0]
assert fb["name"] == "Guest" and fb["email"] == "guest@example.com" and "evil" not in fb["context"] and fb["status"] == "new"
for i in range(4):
    ok(call("submit_feedback", "idea", "Idea number %d" % i))
bad(call("submit_feedback", "idea", "One too many this hour"), "rate limit")
as_user(ana)
ok(call("submit_feedback", "nonsense-kind", "Signed-in feedback"))
assert T.feedback.get(message="Signed-in feedback")["kind"] == "other"
assert denied("list_feedback")
as_user(admin)
lst = call("list_feedback")
assert lst["counts"]["new"] == 6 and len(lst["items"]) == 6
fid = lst["items"][0]["id"]
ok(call("set_feedback_status", fid, "done", "Fixed it"))
assert call("list_feedback", "done")["items"][0]["note"] == "Fixed it"
bad(call("set_feedback_status", fid, "weird"))
bad(call("set_feedback_status", "nope", "done"))
ok(call("delete_feedback", fid))
assert len(call("list_feedback")["items"]) == 5

# ---------------------------------------------------------------------------------- admin
as_user(ana)
for fn, args in [("admin_overview", ()), ("list_users", ()), ("set_admin", (bob.get_id(), True)), ("demo_load", ()), ("demo_remove", ())]:
    assert denied(fn, *args), fn
as_user(admin)
ov = call("admin_overview")
assert ov["users"] == 3 and ov["admins"] == 1 and ov["feedback_new"] == 5
assert len(call("list_users")["users"]) == 3 and len(call("list_users", "bob")["users"]) == 1
ok(call("set_admin", bob.get_id(), True))
assert bob["is_admin"] is True
bad(call("set_admin", admin.get_id(), False), "can't remove your own admin")
ok(call("set_enabled", bob.get_id(), False))
assert bob["enabled"] is False
bad(call("set_enabled", admin.get_id(), False))
ok(call("set_enabled", bob.get_id(), True))
ok(call("set_admin", bob.get_id(), False))
assert bob["is_admin"] is False

# ---------------------------------------------------------------------------------- demo company (public careers page)
as_user(None)
cp = ok(call("careers_page", "larkspur"))
assert M["DemoData"].state() == "loaded" and cp["demo"] and len(cp["jobs"]) == 3, "demo company loads on first visit"
bad(call("careers_page", "no-such-company"))
job0 = cp["jobs"][0]["id"]
ok(call("apply_to_job", job0, {"name": "Bot", "email": "b@x.y", "website": "spam", "ms": 9000}))
ok(call("apply_to_job", job0, {"name": "Too Fast", "email": "f@x.y", "ms": 100}))
assert not T.candidates.search(name="Bot") and not T.candidates.search(name="Too Fast"), "spam guards drop silently"
bad(call("apply_to_job", job0, {"name": "X", "email": "nope", "ms": 9000}))
ok(call("apply_to_job", job0, {"name": "Real Person", "email": "real@x.y", "ms": 9000, "cover": "Hi"}))
ok(call("apply_to_job", job0, {"name": "Real Person", "email": "real@x.y", "ms": 9000}))
assert len(T.candidates.search(name="Real Person")) == 1, "no duplicate applications"
as_user(admin)
ok(call("demo_load"))
ok(call("demo_load"))
assert len(T.companies.search(is_demo=True)) == 1, "reloading replaces the demo company instead of doubling it"
ok(call("demo_remove"))
assert not T.companies.search(is_demo=True) and M["DemoData"].state() == "removed"
as_user(None)
bad(call("careers_page", "larkspur"))
assert M["DemoData"].state() == "removed", "removed demo data doesn't come back by itself"

# ---------------------------------------------------------------------------------- workspace: create, sample, invite, join
hr = person("hr@example.com", "Harriet Ross")
eve = person("eve@example.com", "Eve Stone")
mal = person("mal@example.com", "Mallory Outsider")
assert denied("get_home"), "guests can't open the dashboard"
as_user(hr)
assert call("get_me")["company"] is None
assert denied("list_people"), "no company yet"
bad(call("create_company", " "))
co = ok(call("create_company", "Acme Robotics", "Canada", "CAD", "Head of People", True))["company"]
bad(call("create_company", "Again"), "one company per account")
me = call("get_me")
assert me["company"] == "Acme Robotics" and me["role"] == "admin" and me["has_sample"]
ppl = call("list_people")
assert len(ppl["people"]) >= 25 and ppl["can_add"]
assert any(p["name"].startswith("Bart ") for p in ppl["people"]), "preferred names are used"
home = call("get_home")
assert home["is_admin"] and home["stats"]["headcount"] > 10 and home["needs"], "sample gives the HR lead things to do"
kinds = {n["kind"] for n in home["needs"]}
assert {"approval", "review", "survey"} <= kinds, kinds
priya = [p for p in ppl["people"] if p["name"] == "Priya Raman"][0]
inv = ok(call("invite_code", priya["id"]))
as_user(mal)
bad(call("join_company", "wrong-code"))
as_user(eve)
ok(call("join_company", inv["code"]))
bad(call("join_company", inv["code"]), "already in a company")
me_eve = call("get_me")
assert me_eve["company"] == "Acme Robotics" and me_eve["role"] == "employee" and me_eve["emp_name"] == "Priya Raman"
as_user(mal)
assert denied("list_people")

# ---------------------------------------------------------------------------------- people: permissions on one profile
as_user(eve)
lena = [p for p in ppl["people"] if p["name"] == "Lena Fischer"][0]
kwame = [p for p in ppl["people"] if p["name"] == "Kwame Mensah"][0]
other = ok(call("get_person", lena["id"]))["person"]
assert "pay_rate" not in other and "phone" not in other and "hr_notes" not in other and not other["history"], "colleagues see no private fields"
mine = ok(call("get_person", priya["id"]))["person"]
assert mine["can_private"] and "pay_rate" in mine and "hr_notes" not in mine and mine["balances"]
bad(call("update_person", lena["id"], "personal", {"phone": "1"}), "can't edit a colleague")
ok(call("update_person", priya["id"], "personal", {"phone": "+1 514 555 0199", "pronouns": "she/her"}))
bad(call("update_person", priya["id"], "pay", {"pay_rate": 999999}), "can't give yourself a raise")
bad(call("update_person", priya["id"], "personal", {"first_name": ""}))
assert denied("add_person", {"first_name": "X"})
as_user(hr)
lena_full = ok(call("get_person", lena["id"]))["person"]
assert "pay_rate" in lena_full and "hr_notes" in lena_full
r = ok(call("update_person", kwame["id"], "pay", {"pay_rate": "150000"}, "2026-12-01"))
assert r["changed"] == 1 and r["person"]["pay_rate"] == 150000
assert T.changes.search(field="Pay rate", new="150000")[0]["effective"].isoformat() == "2026-12-01"
bad(call("update_person", kwame["id"], "pay", {"pay_rate": "lots"}))
# a change dated in the future waits for its day, and only HR sees it
soon = (now.date() + dt.timedelta(days=20)).isoformat()
kwr = T.employees.get_by_id(kwame["id"])
bad(call("update_person", kwame["id"], "pay", {"pay_rate": "lots"}, soon))
r = ok(call("update_person", kwame["id"], "pay", {"pay_rate": "160000"}, soon))
assert r["waiting"] == 1 and kwr["pay_rate"] == 150000 and not T.changes.search(field="Pay rate", new="160000")
r = ok(call("update_person", kwame["id"], "job", {"title": "Principal Engineer", "work_email": "kw@acme.example"}, soon))
assert kwr["title"] != "Principal Engineer" and kwr["work_email"] == "kw@acme.example", "an email address counts at once"
assert [w["section"] for w in r["person"]["planned"]] == ["pay", "job"]
as_user(kwr["user"] or eve)
assert "changes" not in call("get_home")
assert "planned" not in call("get_person", kwame["id"])["person"], "nobody outside HR sees what is waiting"
assert denied("cancel_planned", kwame["id"], r["person"]["planned"][0]["id"])
as_user(hr)
kw_title = kwr["title"]
assert [c["text"] for c in call("get_home")["changes"] if c["person_id"] == kwame["id"]] == ["Pay rate changes", "Job title changes"]
ok(call("cancel_planned", kwame["id"], r["person"]["planned"][1]["id"])); bad(call("cancel_planned", kwame["id"], "nope"))
kwr["planned"] = {"items": [dict(kwr["planned"]["items"][0], on=now.date().isoformat())]}
call("list_people")
assert kwr["pay_rate"] == 160000 and kwr["pay_effective"] == now.date() and kwr["title"] == kw_title and not kwr["planned"]["items"]
assert T.changes.search(field="Pay rate", new="160000")[0]["old"] == "150000"
ok(call("update_person", kwame["id"], "pay", {"pay_rate": "150000"}))
for row in list(T.changes.search(employee=kwr, field="Pay rate")):   # leave the record as the later checks expect it
    if row["new"] == "160000" or row["old"].startswith("160000"):
        row.delete()
kwr["pay_effective"] = dt.date(2026, 12, 1)
bad(call("update_person", lena["id"], "job", {"manager": kwame["id"]}), "no loops in the reporting line")
as_user(eve)
kw = ok(call("get_person", kwame["id"]))["person"]
assert "pay_rate" not in kw
as_user(hr)
newbie = ok(call("add_person", {"first_name": "Zed", "last_name": "Newman", "work_email": "zed@acme.example",
                                "title": "Engineer", "start_date": "2099-01-04", "manager": lena["id"]}))["person"]
assert newbie["status"] == "onboarding"
bad(call("add_person", {"first_name": "Dup", "work_email": "zed@acme.example"}), "emails are unique per company")
bad(call("add_person", {"first_name": ""}))
prev = ok(call("import_people", "First name,Last name,Email,Title,Manager email\nAda,Byron,ada@acme.example,Analyst,zed@acme.example\n,NoFirst,x@y.z,Thing,\nBad,Mail,not-an-email,X,", False))
assert prev["total"] == 3 and prev["problems"] == 2
imp = ok(call("import_people", "First name,Last name,Email,Title,Manager email\nAda,Byron,ada@acme.example,Analyst,zed@acme.example\n", True))
assert imp["added"] == 1 and T.employees.get(work_email="ada@acme.example")["manager"]["first_name"] == "Zed"
bad(call("import_people", "Foo,Bar\n1,2"), "needs a name column")
org = call("org_chart")
assert len(org["nodes"]) >= 25 and org["open_roles"]
marc = [p for p in ppl["people"] if p["name"] == "Marc Lefebvre"][0]
bad(call("terminate", marc["id"], {}), "needs a last day")
t = ok(call("terminate", newbie["id"], {"end_date": "2099-03-01", "reason": "Resignation", "regretted": False}))
assert t["person"]["status"] == "onboarding", "a future last day doesn't end employment yet"
me_row = T.employees.get(user=hr)
bad(call("terminate", me_row.get_id(), {"end_date": "2026-01-01"}), "can't offboard yourself")
ok(call("set_status", lena["id"], "leave"))
ok(call("set_status", lena["id"], "active"))
bad(call("set_status", lena["id"], "terminated"))
asset = ok(call("save_asset", kwame["id"], {"kind": "Laptop", "name": "Dell XPS", "serial": "X1"}))["asset"]
assert ok(call("return_asset", asset["id"]))["asset"]["returned"]
assert len(call("audit_log")["items"]) > 5

# ---------------------------------------------------------------------------------- view as
as_user(eve)
bad(call("view_as", lena["id"]), "only real HR admins can preview")
as_user(hr)
ok(call("view_as", priya["id"]))
assert call("get_me")["viewing_as"] == "Priya Raman" and call("get_me")["role"] == "employee"
assert denied("audit_log"), "previewing as an employee really has employee rights"
ok(call("view_as", None))
assert call("get_me")["viewing_as"] is None

# ---------------------------------------------------------------------------------- time off
as_user(eve)
ov = call("timeoff_overview")
vac = [t for t in ov["types"] if t["name"] == "Vacation"][0]
unpaid = [t for t in ov["types"] if t["name"] == "Unpaid"][0]
assert not ov["approvals"], "an employee has nothing to approve"
bad(call("request_time_off", vac["id"], "2099-06-10", "2099-06-01"), "end before start")
bad(call("request_time_off", vac["id"], "2099-06-06", "2099-06-07"), "a weekend is 0 days")
bad(call("request_time_off", vac["id"], "2099-06-01", "2099-08-30"), "more than the allowance")
rq = ok(call("request_time_off", vac["id"], "2099-06-01", "2099-06-05", "Beach"))["request"]
assert rq["days"] == 5 and rq["status"] == "pending"
bad(call("request_time_off", vac["id"], "2099-06-03", "2099-06-04"), "overlaps")
ok(call("request_time_off", unpaid["id"], "2099-07-01", "2099-08-30"), "no limit on unpaid")
assert call("count_days", "2026-12-21", "2026-12-27") == 4, "Christmas Day is a holiday (Boxing Day 2026 is a Saturday)"
bad(call("decide_request", rq["id"], True), "can't approve your own")
as_user(hr)
appr = call("timeoff_overview")["approvals"]
assert any(a["id"] == rq["id"] for a in appr)
ok(call("decide_request", rq["id"], True, "Enjoy"))
bad(call("decide_request", rq["id"], False), "already answered")
assert denied("save_holiday", "X", "2026-01-01") is False
bad(call("save_holiday", "Dup", "2026-12-25"), "one holiday per day")
lt = ok(call("save_leave_type", None, "Volunteering", 2, True, "sky"))["type"]
ok(call("delete_leave_type", lt["id"]))
bad(call("delete_leave_type", vac["id"]), "used types can't be deleted")
as_user(eve)
assert denied("save_leave_type", None, "X", 1)
ok(call("cancel_request", rq["id"]))
out = call("timeoff_overview", "2026-01-01")["out"]
assert isinstance(out, list)

# ---------------------------------------------------------------------------------- hiring
as_user(eve)
hv = call("hiring_overview")
assert not hv["jobs"] and hv["open_roles"], "employees see open roles, not candidates"
as_user(hr)
hv = call("hiring_overview")
j = [x for x in hv["jobs"] if x["counts"]["applied"]][0]
assert j["counts"]["applied"] >= 1
board = ok(call("get_job", j["id"]))
assert len(board["columns"]) == 6
cand = board["columns"][0]["candidates"][0]
as_user(eve)
bad(call("get_job", j["id"]))
bad(call("get_candidate", cand["id"]))
as_user(hr)
assert ok(call("get_candidate", cand["id"]))["candidate"]["cover"] is not None
ok(call("move_candidate", cand["id"], "interview"))
bad(call("move_candidate", cand["id"], "hired"), "use Hire")
ok(call("rate_candidate", cand["id"], 4))
assert ok(call("add_note", cand["id"], "Great call"))["candidate"]["notes"][0]["text"] == "Great call"
bad(call("add_note", cand["id"], " "))
hired = ok(call("hire_candidate", cand["id"], "2099-02-01"))
assert hired["employee"]["status"] == "onboarding"
assert T.checklists.get(employee=T.employees.get_by_id(hired["employee"]["id"]), kind="onboarding") is not None
bad(call("hire_candidate", cand["id"], "2099-02-01"), "already hired")
nj = ok(call("save_job", None, {"title": "Chief Snack Officer", "status": "open", "department": "Operations"}))["job"]
ok(call("add_candidate", nj["id"], {"name": "Sam Snack", "source": "Referral"}))
bad(call("save_job", None, {"title": ""}))
assert ok(call("careers_page", co["slug"]))["jobs"], "the company's own careers page lists open jobs"

# ---------------------------------------------------------------------------------- onboarding
ob = call("onboarding_overview")
assert ob["open"] and ob["my_tasks"]
cl = ok(call("get_checklist", ob["open"][0]["id"]))
task = cl["tasks"][0]
assert ok(call("tick_task", task["id"], True))["task"]["done"]
assert not ok(call("tick_task", task["id"], False))["task"]["done"]
ok(call("add_task", ob["open"][0]["id"], "Book a team lunch", "manager", "2099-01-10"))
bad(call("add_task", ob["open"][0]["id"], " "))
as_user(eve)
bad(call("tick_task", task["id"], True), "HR tasks are for HR")
bad(call("get_checklist", ob["open"][0]["id"]), "not someone else's checklist")

# ---------------------------------------------------------------------------------- performance, kudos, pulse
pv = call("performance_overview")
assert pv["to_write"] and pv["kudos"] and pv["survey"]
rv = pv["to_write"][0]
bad(call("save_review", rv["id"], {"0": "Good"}, 0, True), "needs a rating to submit")
ok(call("save_review", rv["id"], {"0": "Good year"}, 0, False))
ok(call("save_review", rv["id"], {"0": "Good year"}, 4, True))
assert ok(call("get_review", rv["id"]))["editable"]
ok(call("give_kudos", lena["id"], "Be kind", "Thanks for the help!"))
bad(call("give_kudos", priya["id"], "Be kind", "Me me me"), "no self-kudos")
g = ok(call("save_goal", None, None, "Learn Spanish", "2099-01-01", 10))["goal"]
ok(call("save_goal", g["id"], None, "Learn Spanish", "2099-01-01", 100))
assert T.goals.get_by_id(g["id"])["status"] == "done"
bad(call("save_goal", None, lena["id"], "Lena's goal"), "can't set a colleague's goal")
ok(call("answer_survey", pv["survey"]["id"], 9, "Nice place"))
bad(call("answer_survey", pv["survey"]["id"], 9), "one answer each")
assert not T.survey_answers.search(comment="Nice place")[0]["survey"] is None
assert "employee" not in [c["name"] for c in T.survey_answers.list_columns()], "answers are anonymous"
assert denied("start_cycle", "X")
as_user(hr)
cyc = call("performance_overview")["cycles"][0]
st = ok(call("cycle_status", cyc["id"]))
assert st["rows"] and "1" in st["distribution"]
new_cycle = ok(call("start_cycle", "Spring reviews"))
assert new_cycle["reviews"] > 20
ok(call("close_cycle", new_cycle["cycle"]["id"]))
sv = ok(call("start_survey", ""))["survey"]
assert not sv["visible"], "results stay hidden under 3 answers"
ok(call("view_as", priya["id"]))
bad(call("answer_survey", sv["id"], 5), "no anonymous answers while previewing")
ok(call("view_as", None))

# ---------------------------------------------------------------------------------- policies, announcements
dv = call("docs_overview")
pol = [p for p in dv["policies"] if p["require_ack"]][0]
ok(call("acknowledge", pol["id"]))
assert ok(call("get_policy", pol["id"]))["policy"]["acked"]
np_ = ok(call("save_policy", None, "Pets at work", "Dogs are welcome on Fridays.", True))["policy"]
ok(call("save_policy", np_["id"], "Pets at work", "Dogs and cats are welcome on Fridays.", True))
bad(call("save_policy", None, "X", "short"))
ok(call("post_announcement", "Pizza Friday", "In the kitchen at noon", True))
assert call("docs_overview")["announcements"][0]["title"] == "Pizza Friday", "pinned first"
as_user(eve)
assert denied("post_announcement", "Hack", "x")
assert ok(call("get_policy", np_["id"]))["policy"]["acked"] is False

# ---------------------------------------------------------------------------------- reports, export, settings
assert denied("get_reports")
as_user(hr)
rep = call("get_reports")
assert rep["headcount"] > 10 and len(rep["trend"]) == 12 and rep["by_department"]
csvp = ok(call("export_people_csv", True))
assert csvp["csv"].startswith("First name") and "Pay rate" in csvp["csv"]
pay = ok(call("payroll_export", "2099-06-01", "2099-06-30"))
assert pay["count"] > 10
bad(call("payroll_export", "2099-06-30", "2099-06-01"))
exp = ok(call("export_company"))
assert '"employees"' in exp["json"] and "invite_code" not in exp["json"]
# reports on any day (New Dawn)
opt = call("report_options")
vkey = [f["key"] for f in opt["fields"] if f["label"] == "Vacation days left"][0]
rr = ok(call("run_report", {"fields": ["title", "manager", "pay_year", vkey, "bogus"], "group": "department"}))
assert rr["count"] > 10 and len(rr["head"]) == 5 and rr["groups"] and rr["groups"][0]["pay"]
kid = T.employees.get(work_email="ada@acme.example")
hist = T.employees.search(first_name="Kwame")[0]
kw_old = T.changes.search(employee=hist, field="Pay rate", new="150000")[0]
AO = M["AsOf"]
tl = AO.Timeline(hist["company"])
assert tl.value(hist, "pay_rate", kw_old["effective"]) == 150000
assert tl.value(hist, "pay_rate", kw_old["effective"] - dt.timedelta(days=1)) == float(kw_old["old"]), "a raise counts from its own day"
long_ago = (now.date() - dt.timedelta(days=400)).isoformat()
past = ok(call("run_report", {"fields": ["title", vkey], "filters": {}}, long_ago))
assert 0 < past["count"] < rr["count"], "people who had not started are not in an old report"
bad(call("run_report", {}, "2099-01-01"))
cmp_ = ok(call("compare_days", long_ago, None, True))
assert cmp_["joined"] and cmp_["left"] and cmp_["moved"] and cmp_["pay"] and cmp_["after"] - cmp_["before"] == len(cmp_["joined"]) - len(cmp_["left"])
bad(call("compare_days", "2026-05-01", "2026-04-01"))
old_org = call("org_chart", long_ago)
assert 0 < len(old_org["nodes"]) < len(call("org_chart")["nodes"])
ok(call("save_report", "Headcount", {"fields": ["title"], "group": "location"}))
ok(call("save_report", "headcount", {"fields": ["title", "status"]}))
assert len(ok(call("save_report", "Pay", {"fields": ["pay"]}))["saved"]) == 2
# the pack: checked on the server, one buyer covers the company
anvil.secrets.SECRETS["stripe_secret_key"] = "sk_test_x"
assert call("pack_status")["gate"] and not call("pack_status")["unlocked"]
assert bad(call("run_report", {}, long_ago))["locked"] and bad(call("compare_days", long_ago))["locked"]
assert bad(call("org_chart", long_ago))["locked"] and bad(call("save_report", "Third", {}))["locked"]
ok(call("save_report", "Pay", {"fields": ["pay_year"]})), "changing a saved one stays possible"
ok(call("run_report", {"fields": ["title"]}))
buyer = T.lifetime_purchases.add_row(user=hr, email="hr@example.com", status="paid", created=now)
ok(call("run_report", {}, long_ago))
buyer.delete()
del anvil.secrets.SECRETS["stripe_secret_key"]
ok(call("delete_report", "Pay"))
as_user(eve)
for fn, args in [("run_report", ({},)), ("report_options", ()), ("compare_days", (long_ago,)), ("save_report", ("X1", {})),
                 ("delete_report", ("X1",)), ("org_chart", (long_ago,)), ("adjust_balance", (priya["id"], vac["id"], 1, "why"))]:
    assert denied(fn, *args), fn
# the company's own fields
as_user(eve)
for fn, args in [("list_fields", ()), ("save_field", (None, {})), ("delete_field", ("x",)), ("save_custom", ("x", {}))]:
    assert denied(fn, *args), fn
as_user(hr)
bad(call("save_field", None, {"label": "Pay rate"})); bad(call("save_field", None, {"label": "Size", "type": "choice", "choices": "S"}))
ok(call("save_field", None, {"label": "Size", "type": "choice", "choices": "S, M, L", "see": ["person", "manager"]}))
ok(call("save_field", None, {"label": "Risk note", "type": "text", "see": []}))
fl = ok(call("save_field", None, {"label": "Budget", "type": "number", "see": ["manager"]}))["fields"]
size, risk, bud = [f["id"] for f in fl]
evee = T.employees.get(user=eve)
bad(call("save_custom", evee.get_id(), {size: "XXL"})); bad(call("save_custom", evee.get_id(), {bud: "lots"}))
ok(call("save_custom", evee.get_id(), {size: "m", risk: "keep an eye", bud: "1234567.5"}))
assert [f["text"] for f in call("get_person", evee.get_id())["person"]["custom"]] == ["M", "keep an eye", "1234567.5"]
as_user(eve)
mine = call("get_person", evee.get_id())["person"]
assert [f["label"] for f in mine["custom"]] == ["Size"], "the person sees only what is shared with them"
assert "Risk note" not in json.dumps(mine) and "keep an eye" not in json.dumps(mine) and "Budget" not in json.dumps(mine)
as_user(hr)
r = ok(call("run_report", {"fields": ["cf:" + size, "cf:" + bud], "group": "cf:" + size}))
assert r["head"] == ["Name", "Size", "Budget"] and any(g["name"] == "M" for g in r["groups"])
r = ok(call("run_report", {"fields": ["cf:" + size]}, (now.date() - dt.timedelta(days=1)).isoformat()))
assert all(x["cells"][1] == "" for x in r["rows"]), "yesterday nobody had a size"
ok(call("save_field", size, {"label": "T-shirt", "type": "choice", "choices": ["S", "M", "L", "XL"], "see": ["person"]}))
bad(call("save_field", size, {"label": "T-shirt", "type": "number"}))
assert T.changes.search(employee=evee, kind="custom", field="T-shirt")
assert "T-shirt" in ok(call("export_people_csv"))["csv"].splitlines()[0]
csv_ = "First name,Email,T-shirt\nNew,new1@acme.example,L\nWrong,new2@acme.example,Huge\nEve,%s,XL\n" % evee["work_email"]
prev = ok(call("import_people", csv_, False))
assert prev["problems"] == 1 and prev["updates"] == 1 and "T-shirt" in prev["mapped"]
imp = ok(call("import_people", csv_, True))
assert imp["added"] == 1 and imp["updated"] == 1 and imp["skipped"] == 1
assert T.employees.get(work_email="new1@acme.example")["custom"][size] == "L" and evee["custom"][size] == "XL"
ok(call("delete_field", risk))
assert risk not in evee["custom"] and not T.changes.search(employee=evee, field="Risk note")
# re-org planner: private drafts, consequences, carried out on a day
as_user(eve)
for fn, args in [("list_plans", ()), ("new_plan", ()), ("get_plan", ("x",)), ("plan_move", ("x", "y", {})), ("plan_undo", ("x", "y")),
                 ("plan_role", ("x", {})), ("plan_details", ("x",)), ("delete_plan", ("x",)), ("schedule_plan", ("x", "2099-01-01")),
                 ("unschedule_plan", ("x",))]:
    assert denied(fn, *args), fn
as_user(hr)
smp = [p for p in ok(call("list_plans"))["plans"] if p["sample"]][0]
v = ok(call("get_plan", smp["id"]))["plan"]
assert len(v["changes"]) == 3 and v["roles"] and any("becomes a manager" in g["text"] for g in v["gaps"])
assert v["pay"]["total0"] != v["pay"]["total1"] and [r for r in v["pay"]["rows"] if r["team"] == "Platform"][0]["n1"] == 4
pid = ok(call("new_plan", "Sales under the CTO"))["id"]
byname = {n["name"]: n["id"] for n in v["today"]["nodes"]}
grace, mateus, amara, oliver = byname["Grace Kim"], byname["Mateus Silva"], byname["Amara Okafor"], byname["Oliver Bennett"]
v = ok(call("plan_move", pid, grace, {"manager": mateus, "title": "VP Sales"}))["plan"]
assert len(v["changes"]) == 1 and "VP Sales" in v["changes"][0]["text"]
assert "below" in bad(call("plan_move", pid, mateus, {"manager": oliver}))["error"]
bad(call("plan_move", pid, grace, {"manager": grace})); bad(call("plan_move", pid, "nope", {}))
assert not ok(call("plan_move", pid, oliver, {"title": "X"}))["plan"]["today"]["nodes"] == []
assert len(ok(call("plan_undo", pid, oliver))["plan"]["changes"]) == 1
bad(call("plan_role", pid, {"title": "Rep", "pay": "lots"}))
v = ok(call("plan_role", pid, {"title": "Sales Rep", "pay": "70000", "manager": grace, "department": "Sales"}))["plan"]
assert v["roles"][0]["manager_name"] == "Grace Kim" and v["draft"]["open_roles"]
# another HR admin can't see it until it is shared; view-as never opens someone else's
other = T.employees.search(first_name="Kwame")[0]
u2 = T.users.add_row(email="hr2@example.com", company=other["company"], enabled=True)
other.update(user=u2, role="admin")
as_user(u2)
bad(call("get_plan", pid)); assert pid not in [p["id"] for p in call("list_plans")["plans"]]
assert pid not in ok(call("export_company"))["json"]
ok(call("view_as", T.employees.get(user=hr).get_id())); bad(call("get_plan", pid)); ok(call("view_as", None))
as_user(hr)
ok(call("plan_details", pid, None, True))
as_user(u2)
ok(call("get_plan", pid)); bad(call("delete_plan", pid)); bad(call("plan_details", pid, None, False))
other.update(user=None, role="employee")
as_user(hr)
anvil.secrets.SECRETS["stripe_secret_key"] = "sk_test_x"
tmr = now.date() + dt.timedelta(days=1)
assert bad(call("schedule_plan", pid, tmr.isoformat()))["locked"] and bad(call("new_plan", "Second"))["locked"]
del anvil.secrets.SECRETS["stripe_secret_key"]
bad(call("schedule_plan", pid, "2020-01-01"))
assert ok(call("schedule_plan", pid, tmr.isoformat()))["plan"]["status"] == "scheduled"
gk = T.employees.get_by_id(grace)
assert gk["manager"].get_id() == amara and gk["title"] == "Head of Sales", "nothing changes before the day"
bad(call("plan_move", pid, grace, {"title": "Y"}))
row = T.org_drafts.get_by_id(pid)
row["apply_on"] = now.date()
call("list_people")
assert row["status"] == "applied" and gk["manager"].get_id() == mateus and gk["title"] == "VP Sales"
assert T.changes.search(employee=gk, field="Manager", new="Mateus Silva")[0]["effective"] == now.date()
assert T.jobs.search(title="Sales Rep")[0]["status"] == "draft"
bad(call("unschedule_plan", pid)); ok(call("delete_plan", pid))
# a plan whose move would now make a loop is skipped, not written
pid = ok(call("new_plan"))["id"]
gk["manager"] = T.employees.get_by_id(amara)
ok(call("plan_move", pid, mateus, {"manager": grace}))
gk["manager"] = T.employees.get_by_id(mateus)
r = ok(call("schedule_plan", pid, now.date().isoformat()))["plan"]
assert r["status"] == "applied" and r["result"]["skipped"] and T.employees.get_by_id(mateus)["manager"].get_id() == amara
gk.update(manager=T.employees.get_by_id(amara), title="Head of Sales")
# balances: half days, part years, carry-over, corrections, the calendar link
half = ok(call("request_time_off", vac["id"], "2099-09-01", "2099-09-01", "", None, "am"))["request"]
assert half["days"] == 0.5 and half["part"] == "am"
bad(call("request_time_off", vac["id"], "2099-09-01", "2099-09-01", "", None, "am"))
ok(call("request_time_off", vac["id"], "2099-09-01", "2099-09-01", "", None, "pm"))
bad(call("request_time_off", vac["id"], "2099-09-02", "2099-09-03", "", None, "pm"))
LV = M["Leave"]
pr, vt = T.employees.get_by_id(priya["id"]), T.leave_types.get_by_id(vac["id"])
y = now.year
keep = (pr["start_date"], vt["allowance"], pr["company"]["created"])
pr["start_date"], vt["allowance"], vt["prorate"], vt["carry_max"] = dt.date(y, 7, 2), 20, True, 5
assert LV.entitlement(pr, vt, y) == 10 and LV.entitlement(pr, vt, y - 1) == 0
pr["start_date"] = dt.date(y - 3, 1, 1)
b0 = [b for b in LV.balances(pr) if b["type_id"] == vac["id"]][0]
assert b0["carried"] == 0, "no carry-over from a year the app never saw"
pr["company"]["created"] = now.replace(year=y - 2)
assert [b for b in LV.balances(pr) if b["type_id"] == vac["id"]][0]["carried"] == 5
as_user(hr)
bad(call("adjust_balance", priya["id"], vac["id"], "lots", "why"))
adj = ok(call("adjust_balance", priya["id"], vac["id"], "-1.5", "Taken before we moved here"))
assert [b for b in adj["balances"] if b["type_id"] == vac["id"]][0]["adjusted"] == -1.5
pr["start_date"], vt["allowance"], pr["company"]["created"] = keep
vt["prorate"], vt["carry_max"] = False, 0
assert all("clash" in a for a in call("timeoff_overview")["approvals"])
as_user(eve)
assert ok(call("calendar_link"))["urls"] is None
key = ok(call("calendar_link", "create"))["urls"]["all"].split("key=")[1]
feed = anvil.server.ENDPOINTS["/calendar"]
cal = feed(key=key)
assert cal.status == 200 and "is out" in cal.body and "Sick" not in cal.body and "Vacation" not in cal.body
assert feed(key="x" * 30).status == 404 and feed().status == 404
# someone who leaves later keeps their team until the last day has passed
as_user(hr)
boss = T.employees.get_by_id(lena["id"]); team = [e for e in T.employees.search(manager=boss) if e["status"] != "terminated"]
assert team, "the check needs a manager with reports"
above = boss["manager"]
ok(call("terminate", lena["id"], {"end_date": (now.date() + dt.timedelta(days=9)).isoformat(), "reason": "Resignation"}))
assert all(e["manager"] == boss for e in team)
boss["end_date"] = now.date() - dt.timedelta(days=1)
call("list_people")
assert boss["status"] == "terminated" and all(e["manager"] == above for e in team)
assert T.changes.search(employee=team[0], field="Manager", old=call("get_person", lena["id"])["person"]["name"])
for e in team:
    e["manager"] = boss
boss.update(end_date=None, status="active", termination=None)
# leavers: no access after the last day, statuses move by themselves
as_user(hr)
pr["end_date"] = now.date() - dt.timedelta(days=1)
as_user(eve)
assert denied("list_people") and call("get_me")["company"] is None and feed(key=key).status == 404
as_user(hr)
call("list_people")
assert pr["status"] == "terminated"
pr.update(end_date=None, status="active")
ok(call("save_list", "departments", ["Leadership", "People", "Engineering", "Design", "Sales", "Operations", "Legal"]))
bad(call("save_list", "departments", []))
ok(call("save_list", "onboarding", [{"title": "Say hello", "role": "manager", "day": 0}, {"title": ""}]))
assert call("get_company")["onboarding"] == [{"title": "Say hello", "role": "manager", "day": 0}]
bad(call("save_list", "nonsense", ["x"]))
ok(call("save_company", "Acme Robotics Inc.", "Canada", "USD"))
n_before = len(T.employees.search(company=T.companies.get(slug=co["slug"])))
rem = ok(call("remove_sample"))
assert rem["removed"] > 100
left = T.employees.search(company=T.companies.get(slug=co["slug"]))
assert all(not e["is_demo"] for e in left) and len(left) < n_before
assert T.employees.get(user=eve) is None or not T.employees.get(user=eve)["is_demo"]
call("get_home"); call("list_people"); call("timeoff_overview"); call("performance_overview"); call("get_reports")

# ---------------------------------------------------------------------------------- Privacy & Terms
if "legal_server" in M:
    as_user(ana)
    st = call("legal_state")
    assert st["signedIn"] and st["accepted_version"] is None
    ok(call("legal_accept", st["version"], "signup"))
    assert ana["legal_source"] == "signup" and call("legal_state")["accepted_version"] == st["version"]

# ---------------------------------------------------------------------------------- schema check (App Board): names only, never data
r = anvil.server.ENDPOINTS["/schema-check"](tables="users, employees,no_such_table")
json.dumps(r)
assert "email" in r["tables"]["users"] and "title" in r["tables"]["employees"] and r["tables"]["no_such_table"] is None, r

# ---------------------------------------------------------------------------------- every callable is covered by a permission check
# A callable that changes data without require_user / a C.require_* check is a security hole. List the public ones here.
PUBLIC = {"away_board", "welcome_page", "log_client_error", "get_me", "session_ping", "submit_feedback", "legal_state", "legal_accept",
          "careers_page", "apply_to_job", "lifetime_status", "lifetime_confirm"}
for name, (f, need) in sorted(anvil.server.CALLABLES.items()):
    if name in PUBLIC:
        continue
    assert need, "%s is callable by anyone: add require_user=True (or list it in PUBLIC in test_server.py)" % name

print("ALL OK (%d server functions)" % len(anvil.server.CALLABLES))
