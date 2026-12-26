"""Documents to sign: HR sends one file (or a copy of a policy as it reads today) to people, each signs in the app by typing their name.

This is a simple electronic signature: the record says who (the signed-in account), when, and exactly which file (SHA-256
fingerprint). It makes no promise about any law. The file of a request never changes: a new version is a new request. A
document somebody signed can't be deleted. Reminders show in the app only; nobody gets an email."""
import datetime as dt
import hashlib
import html
import io
import zipfile

import anvil
import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Workspace as W
from . import Access, Leave

FREE_MONTH = 10   # people asked per calendar month; signing, reminders and copies are never limited
MAX_FILE = 8 * 1024 * 1024
STATUS = {"waiting": "Not signed yet", "signed": "Signed", "declined": "Said no"}


def can_see(cx, e):
    """Who may open someone's signed documents: the person and HR, the same as their other files."""
    return W.can_private(cx, e)


def _asked_this_month(company):
    first = C.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return len([s for s in app_tables.signatures.search(company=company) if not s["is_demo"] and s["asked"] is not None and s["asked"] >= first])


def _sig(s, today=None):
    d, e, today = s["doc"], s["employee"], today or C.now().date()
    late = s["status"] == "waiting" and d["due"] is not None and d["due"] < today
    return {"id": s.get_id(), "doc_id": d.get_id(), "title": d["title"], "message": d["message"] or "", "file": d["file_name"],
            "size": d["size"] or 0, "sha": d["sha"], "due": C.iso(d["due"]), "from": d["by_name"] or "HR", "person": W.name(e),
            "person_id": e.get_id() if e is not None else None, "status": s["status"], "status_label": STATUS.get(s["status"], ""),
            "asked": C.iso(s["asked"]), "opened": C.iso(s["opened"]), "signed": C.iso(s["signed"]), "typed": s["typed_name"] or "",
            "reason": s["reason"] or "", "reminded": C.iso(s["reminded"]), "late": late, "closed": bool(d["closed"])}


def _doc(d, sigs):
    n = {k: len([s for s in sigs if s["status"] == k]) for k in STATUS}
    return {"id": d.get_id(), "title": d["title"], "file": d["file_name"], "sha": d["sha"], "due": C.iso(d["due"]), "by": d["by_name"] or "",
            "message": d["message"] or "", "created": C.iso(d["created"]), "closed": bool(d["closed"]), "total": len(sigs),
            "waiting": n["waiting"], "signed": n["signed"], "declined": n["declined"]}


def waiting_for(cx):
    """What this person still has to sign (Home)."""
    if cx.emp is None:
        return []
    return [_sig(s) for s in app_tables.signatures.search(company=cx.company, employee=cx.emp, status="waiting")
            if s["doc"] is not None and not s["doc"]["closed"]]


def signed_for(cx, e):
    if not can_see(cx, e):
        return []
    rows = [s for s in app_tables.signatures.search(company=cx.company, employee=e, status="signed") if s["doc"] is not None]
    return [_sig(s) for s in sorted(rows, key=lambda s: s["signed"], reverse=True)]


@anvil.server.callable(require_user=True)
def sign_overview():
    cx = W.ctx()
    mine = [_sig(s) for s in app_tables.signatures.search(tables.order_by("asked", ascending=False), company=cx.company, employee=cx.emp)
            if s["doc"] is not None and not (s["status"] == "waiting" and s["doc"]["closed"])]
    out = {"mine": mine, "is_admin": cx.is_admin, "own": not cx.viewing_as}
    if cx.is_admin:
        by: dict = {}
        for s in app_tables.signatures.search(company=cx.company):
            if s["doc"] is not None:
                by.setdefault(s["doc"].get_id(), []).append(s)
        out.update(docs=[_doc(d, by.get(d.get_id(), [])) for d in
                         app_tables.sign_docs.search(tables.order_by("created", ascending=False), company=cx.company)],
                   people=[{"id": e.get_id(), "name": W.name(e), "team": e["department"] or "", "account": e["user"] is not None}
                           for e in sorted(W.active_people(cx.company), key=lambda e: W.name(e).lower())],
                   policies=[{"id": p.get_id(), "title": p["title"]} for p in app_tables.policies.search(tables.order_by("title"), company=cx.company)],
                   free=FREE_MONTH, used=_asked_this_month(cx.company), locked=not W.pack_unlocked(cx))
    return C.ok(**out)


def _ask(cx, doc, emp_ids):
    """Requests for these people, skipping anyone who has one already. (people, reply when it isn't allowed)"""
    have = {s["employee"].get_id() for s in app_tables.signatures.search(doc=doc) if s["employee"] is not None} if doc is not None else set()
    people = []
    for i in dict.fromkeys(emp_ids if isinstance(emp_ids, list) else []):
        e = W.emp_in(cx, i)
        if e is not None and not W.has_left(e) and i not in have:
            people.append(e)
    if not people:
        return None, C.fail("Choose at least one person who doesn't have this document yet.")
    used = _asked_this_month(cx.company)
    if used + len(people) > FREE_MONTH and not W.pack_unlocked(cx):
        r = W.pack_locked("More than %d signature requests a month" % FREE_MONTH)
        r["error"] = "%d of %d free requests are used this month, and this would send %d more." % (used, FREE_MONTH, len(people))
        return None, r
    return people, None


@anvil.server.callable(require_user=True)
@tables.in_transaction
def sign_send(title, media, policy_id, message, due, emp_ids):
    """Send a file, or a policy as it reads right now, to people for their signature."""
    cx = W.ctx()
    W.require_admin(cx)
    title = C.text(title, 120)
    on = Leave._date(due) if due else None
    if due and on is None:
        return C.fail("The sign-by date isn't a date.")
    if on is not None and on < C.now().date():
        return C.fail("The sign-by date has passed already.")
    if policy_id:
        p = W.row_in(cx, app_tables.policies, policy_id)
        if p is None:
            return C.fail("That policy no longer exists.")
        title = title or p["title"]
        text = "%s\n%s\n\nCopy made on %s from the policy last changed on %s.\n\n%s\n" % (
            cx.company["name"], p["title"], C.iso(C.now())[:10], (C.iso(p["updated"]) or "")[:10], p["body"] or "")
        name = "".join(ch if ch.isalnum() else "-" for ch in p["title"].lower()).strip("-")[:60] or "policy"
        media = anvil.BlobMedia("text/plain; charset=utf-8", ("\ufeff" + text).encode("utf-8"), name=name + ".txt")
    if media is None or not hasattr(media, "get_bytes"):
        return C.fail("Choose a file or one of your policies.")
    if len(title) < 3:
        return C.fail("Give the document a title people will recognise.")
    data = media.get_bytes()
    if not data:
        return C.fail("That file is empty.")
    if len(data) > MAX_FILE:
        return C.fail("Files can be up to 8 MB.")
    people, no = _ask(cx, None, emp_ids)
    if people is None:
        return no
    d = app_tables.sign_docs.add_row(company=cx.company, title=title, media=media, file_name=C.text(media.name or "document", 120), size=len(data),
                                     sha=hashlib.sha256(data).hexdigest(), message=C.text(message, 600, True), due=on, by_name=cx.name,
                                     created=C.now(), closed=False, is_demo=False)
    app_tables.signatures.add_rows([dict(company=cx.company, doc=d, employee=e, status="waiting", asked=C.now(), is_demo=False) for e in people])
    return C.ok(id=d.get_id(), asked=len(people))


@anvil.server.callable(require_user=True)
def sign_doc(doc_id):
    """HR: one document and where each person stands."""
    cx = W.ctx()
    W.require_admin(cx)
    d = W.row_in(cx, app_tables.sign_docs, doc_id)
    if d is None:
        return C.fail("That document isn't here any more.")
    sigs = list(app_tables.signatures.search(doc=d))
    rows = sorted((_sig(s) for s in sigs if s["employee"] is not None), key=lambda x: (x["status"] == "signed", x["person"].lower()))
    have = {x["person_id"] for x in rows}
    return C.ok(doc=_doc(d, sigs), rows=rows, others=[{"id": e.get_id(), "name": W.name(e)} for e in
                                                     sorted(W.active_people(cx.company), key=lambda e: W.name(e).lower()) if e.get_id() not in have])


@anvil.server.callable(require_user=True)
@tables.in_transaction
def sign_add(doc_id, emp_ids):
    cx = W.ctx()
    W.require_admin(cx)
    d = W.row_in(cx, app_tables.sign_docs, doc_id)
    if d is None or d["closed"]:
        return C.fail("This document isn't collecting signatures any more.")
    people, no = _ask(cx, d, emp_ids)
    if people is None:
        return no
    app_tables.signatures.add_rows([dict(company=cx.company, doc=d, employee=e, status="waiting", asked=C.now(), is_demo=False) for e in people])
    return C.ok(asked=len(people))


@anvil.server.callable(require_user=True)
def sign_remind(doc_id):
    """Put this document at the top of Home, marked, for everyone who hasn't signed. No email is sent."""
    cx = W.ctx()
    W.require_admin(cx)
    d = W.row_in(cx, app_tables.sign_docs, doc_id)
    if d is None:
        return C.fail("That document isn't here any more.")
    n = 0
    for s in app_tables.signatures.search(doc=d, status="waiting"):
        s["reminded"] = C.now()
        n += 1
    return C.ok(reminded=n)


@anvil.server.callable(require_user=True)
def sign_close(doc_id):
    """Stop collecting: nobody new can sign. What was signed stays."""
    cx = W.ctx()
    W.require_admin(cx)
    d = W.row_in(cx, app_tables.sign_docs, doc_id)
    if d is not None:
        d["closed"] = True
    return C.ok()


@anvil.server.callable(require_user=True)
@tables.in_transaction
def sign_delete(doc_id):
    """Take back a document nobody signed. Once there is a signature, it is a record and stays."""
    cx = W.ctx()
    W.require_admin(cx)
    d = W.row_in(cx, app_tables.sign_docs, doc_id)
    if d is None:
        return C.ok()
    rows = list(app_tables.signatures.search(doc=d))
    if any(s["status"] == "signed" and not s["is_demo"] for s in rows):
        return C.fail("Someone has signed this, so it stays on file. You can stop collecting instead.")
    for s in rows:
        s.delete()
    d.delete()
    return C.ok()


# ------------------------------------------------------------------------------------------- the person signing
def _own(cx, sig_id):
    s = W.row_in(cx, app_tables.signatures, sig_id)
    return s if s is not None and s["doc"] is not None and cx.emp is not None and s["employee"] == cx.emp else None


@anvil.server.callable(require_user=True)
def sign_get(sig_id):
    cx = W.ctx()
    s = _own(cx, sig_id)
    if s is None:
        return C.fail("This document was sent to someone else, or was taken back. You're signed in as %s." % cx.name)
    return C.ok(sig=_sig(s), name=cx.name, own=not cx.viewing_as)


@anvil.server.callable(require_user=True)
def sign_file(sig_id=None, doc_id=None):
    """The exact file: for the person asked (noted as opened), or for HR."""
    cx = W.ctx()
    if sig_id:
        s = _own(cx, sig_id)
        if s is None:
            return None
        if s["opened"] is None and not cx.viewing_as:
            s["opened"] = C.now()
        return s["doc"]["media"]
    d = W.row_in(cx, app_tables.sign_docs, doc_id)
    return d["media"] if d is not None and cx.is_admin else None


@anvil.server.callable(require_user=True)
@tables.in_transaction
def sign_now(sig_id, typed_name, agree=False):
    cx = W.ctx()
    s = _own(cx, sig_id)
    if s is None:
        return C.fail("This document was sent to someone else, or was taken back.")
    if cx.viewing_as:
        return C.fail("Nobody can sign for someone else. Go back to yourself first.")
    d = s["doc"]
    if s["status"] == "signed":
        return C.fail("You signed this already.")
    if d["closed"]:
        return C.fail("HR stopped collecting signatures for this document.")
    if s["opened"] is None:
        return C.fail("Open the document first, so you know what you sign.")
    typed = C.text(typed_name, 120)
    if len(typed) < 3:
        return C.fail("Type your full name.")
    if agree is not True:
        return C.fail("Tick the box to say you agree.")
    sha = hashlib.sha256(d["media"].get_bytes()).hexdigest()
    if sha != d["sha"]:
        return C.fail("The file doesn't match its fingerprint, so it can't be signed. Ask HR to send it again.")
    s.update(status="signed", signed=C.now(), typed_name=typed, account=cx.user["email"], sha=sha, reason=None)
    W.log(cx.company, cx.emp, "personal", "Signed document", "", d["title"], cx.name)
    return C.ok(sig=_sig(s))


@anvil.server.callable(require_user=True)
@tables.in_transaction
def sign_decline(sig_id, reason):
    cx = W.ctx()
    s = _own(cx, sig_id)
    if s is None or cx.viewing_as or s["status"] != "waiting":
        return C.fail("This can't be answered any more.")
    reason = C.text(reason, 400, True)
    if len(reason) < 3:
        return C.fail("Tell HR in a few words why not, or what should change.")
    s.update(status="declined", reason=reason)
    return C.ok(sig=_sig(s))


def _record(s, whole):
    d, e, h = s["doc"], s["employee"], html.escape
    when = s["signed"].astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    rows = [("Document", d["title"]), ("File", d["file_name"]), ("Fingerprint of the file (SHA-256)", s["sha"]), ("Signed by", s["typed_name"]),
            ("Person on record", (("%s %s" % (e["first_name"] or "", e["last_name"] or "")).strip() if e is not None else "")), ("Account", s["account"] or ""),
            ("Opened", s["opened"].astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC") if s["opened"] else ""),
            ("Signed", when), ("Sent by", d["by_name"] or ""), ("Company", d["company"]["name"]),
            ("Check today", "The file in this package matches the fingerprint." if whole else "WARNING: the file no longer matches the fingerprint.")]
    return ("<!doctype html><meta charset=utf-8><title>Signature record</title><style>body{font:16px/1.5 sans-serif;max-width:720px;margin:40px auto;"
            "padding:0 20px;color:#111;background:#fff}th{text-align:left;vertical-align:top;padding:8px 24px 8px 0;width:220px}td{padding:8px 0;"
            "overflow-wrap:anywhere}tr{border-top:1px solid #ccc}</style><h1>Signature record</h1><table>%s</table><p>This is a simple electronic "
            "signature: the signed-in person typed their name and ticked that they read the document and agree to sign it electronically. "
            "Any change to the file, even one letter, gives another fingerprint. This record is not legal advice and makes no promise about how a "
            "court or authority would treat it.</p>" % "".join("<tr><th>%s<td>%s" % (h(a), h(str(b or ""))) for a, b in rows)).encode("utf-8")


@anvil.server.callable(require_user=True)
def sign_copy(sig_id):
    """The signed copy: a zip with the exact file and the signature record. For the person and HR."""
    cx = W.ctx()
    s = W.row_in(cx, app_tables.signatures, sig_id)
    if s is None or s["doc"] is None or s["status"] != "signed" or s["employee"] is None or not can_see(cx, s["employee"]):
        return None
    d = s["doc"]
    if s["employee"] != cx.me:
        Access.log(cx.company, cx.me, "file", "Took a signed copy of %s, %s" % (d["title"], W.name(s["employee"])))
    if d["media"] is None:
        return None
    data = d["media"].get_bytes()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in d["file_name"] or "document").lstrip(".") or "document", data)
        z.writestr("signature-record.html", _record(s, hashlib.sha256(data).hexdigest() == s["sha"]))
    name = "".join(ch if ch.isalnum() else "-" for ch in ("%s %s" % (d["title"], W.name(s["employee"]))).lower())[:80].strip("-")
    return anvil.BlobMedia("application/zip", buf.getvalue(), name=name + "-signed.zip")
