from anvil import *

from ._anvil_designer import SignTemplate
from ... import pack, router, state
import anvil.media
import anvil.server


class Sign(SignTemplate):
    """#sign: my documents, and for HR what was sent. #sign/<request>: read and sign one. #sign/doc/<id>: HR sees who signed
    (server_code/Signing.py)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        args = list(args)
        self._id = args[-1] if args else ""
        self._file, self._people = None, []
        mode = "doc" if args[:1] == ["doc"] and state.is_hr() else "one" if args and args[0] != "doc" else "list"
        self.list_part.visible, self.one_part.visible, self.doc_part.visible = mode == "list", mode == "one", mode == "doc"
        self.missing_part.visible = False
        for x in (self.one_title, self.doc_title):
            state.heading(x, 1)
        if mode == "list":
            state.set_control_attr(self.due_box, "type", "date")
            self.done_panel.add_event_handler("x-act", self._copy)
            self.docs_panel.add_event_handler("x-act", self._see)
            self.todo_panel.add_event_handler("x-act", self._read)
            self._list()
        elif mode == "one":
            self._one()
        else:
            self.sig_panel.add_event_handler("x-act", self._copy)
            self._doc()

    # ---- the list
    def _list(self):
        d = state.call("sign_overview")
        if d is None:
            return
        self._d = d
        todo, done = [x for x in d["mine"] if x["status"] == "waiting"], [x for x in d["mine"] if x["status"] != "waiting"]
        self.todo_part.visible, self.done_part.visible, self.nothing.visible = bool(todo), bool(done), not d["mine"]
        self.todo_panel.items = [{"title": x["title"], "sub": "From %s%s" % (x["from"], ", sign by %s" % state.fmt_date(x["due"]) if x["due"] else ""), "href": router.href("sign", x["id"]),
                                  "badge": "Late" if x["late"] else "Reminder" if x["reminded"] else "", "tone": "bad" if x["late"] else "warn", "id": x["id"], "acts": [("open", "Read and sign")]} for x in todo]
        self.done_panel.items = [{"id": x["id"], "title": x["title"], "sub": "Signed on %s" % state.fmt_date(x["signed"]) if x["signed"] else "You said no: " + x["reason"],
                                  "href": router.href("sign", x["id"]), "acts": [("copy", "Signed copy")] if x["signed"] else []} for x in done]
        self.hr_part.visible, self.form_part.visible = d["is_admin"], False
        if not d["is_admin"]:
            return
        self.docs_panel.items = [{"id": x["id"], "title": x["title"], "sub": " · ".join(t for t in (
            "%d of %d signed" % (x["signed"], x["total"]), "%d said no" % x["declined"] if x["declined"] else "", "sign by %s" % state.fmt_date(x["due"]) if x["due"] else "",
            "sent %s by %s" % (state.fmt_date(x["created"]), x["by"])) if t), "badge": "Stopped" if x["closed"] else "All signed" if x["signed"] == x["total"] else "%d waiting" % x["waiting"],
            "tone": "good" if x["signed"] == x["total"] else "" if x["closed"] else "warn", "acts": [("see", "See who")]} for x in d["docs"]]
        self.no_docs.visible = not d["docs"]

    def _read(self, item, **event_args):
        router.go("sign", item["id"])

    def _see(self, item, **event_args):
        router.go("sign", "doc", item["id"])

    def _copy(self, item, **event_args):
        m = anvil.server.call("sign_copy", item["id"])
        if m is None:
            state.toast("There is no signed copy to open.", "error")
        else:
            anvil.media.download(m)

    @handle("new_button", "click")
    def new_button_click(self, **event_args):
        d = self._d
        self.form_part.visible, self.new_button.visible = True, False
        self.policy_box.items = [("Choose a policy", "")] + [(p["title"], p["id"]) for p in d["policies"]]
        teams = sorted({p["team"] for p in d["people"] if p["team"]})
        self.quick_box.items = [("Choose", ""), ("Everyone", "*"), ("Nobody", "-")] + [(t, "t:" + t) for t in teams]
        self._people = [{"id": p["id"], "team": p["team"], "label": p["name"] + ("" if p["account"] else " (no account yet)"), "on": False} for p in d["people"]]
        self.people_panel.items = self._people
        self.used_line.text = "Signature requests this month: %d. %s" % (d["used"], "%d a month are free, more need the Planning pack. Signing and copies are never limited." % d["free"]
                                                                         if d["locked"] else "Your Planning pack has no monthly limit.")
        state.focus(self.title_box)

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.form_part.visible, self.new_button.visible = False, True

    @handle("quick_box", "change")
    def quick_box_change(self, **event_args):
        v = self.quick_box.selected_value
        if v:
            for p in self._people:
                p["on"] = v == "*" or v == "t:%s" % p["team"]
            self.people_panel.items = self._people

    @handle("file_box", "change")
    def file_box_change(self, file, **event_args):
        self._file = file
        self.file_name.text = file.name if file is not None else ""
        if file is not None:
            self.policy_box.selected_value = ""

    @handle("policy_box", "change")
    def policy_box_change(self, **event_args):
        if self.policy_box.selected_value:
            self._file, self.file_name.text = None, ""
            self.file_box.clear()

    @handle("send_button", "click")
    def send_button_click(self, **event_args):
        self.send_button.enabled = False
        try:
            r = pack.call("sign_send", self.title_box.text or "", self._file, self.policy_box.selected_value or None, self.message_box.text or "",
                          self.due_box.text or None, [p["id"] for p in self._people if p["on"]])
        finally:
            self.send_button.enabled = True
        if r:
            state.toast("Sent to %s. They see it on Home." % state.plural(r["asked"], "person", "people"), "ok")
            router.go("sign", "doc", r["id"])

    # ---- one document, for the person asked
    def _one(self):
        r = anvil.server.call("sign_get", self._id)
        if not r.get("ok"):
            self.one_part.visible, self.missing_part.visible, self.missing_text.text = False, True, r.get("error") or ""
            return
        s = r["sig"]
        self.one_title.text = s["title"]
        self.one_meta.text = "From %s on %s%s. File: %s." % (s["from"], state.fmt_date(s["asked"]), ", sign by %s" % state.fmt_date(s["due"]) if s["due"] else "", s["file"])
        self.one_message.text, self.one_message.visible = s["message"], bool(s["message"])
        self.paper.visible = self.no_part.visible = False
        self.sha.text = "Fingerprint of this exact file (SHA-256): " + s["sha"]
        waits = s["status"] == "waiting" and not s["closed"]
        self.sign_part.visible, self.signed_part.visible = (waits or s["status"] == "declined" and not s["closed"]) and r["own"], s["status"] == "signed"
        self.signed_line.text = "Signed by %s on %s." % (s["typed"], state.when(s["signed"])) if s["signed"] else ""
        self.no_button.visible = waits
        if s["status"] == "declined":
            self.one_meta.text += " You told HR you can't sign this: %s" % s["reason"]
        self.sign_button.enabled = bool(s["opened"])

    @handle("open_button", "click")
    def open_button_click(self, **event_args):
        m = anvil.server.call("sign_file", self._id)
        if m is None:
            return state.toast("The file can't be opened.", "error")
        if (m.content_type or "").startswith("text/plain") and m.length < 200000:
            self.paper.visible, self.paper_text.text = True, m.get_bytes().decode("utf-8", "replace").lstrip("\ufeff")
            self.open_button.visible = False
        else:
            anvil.media.download(m)
        self.sign_button.enabled = True

    @handle("sign_button", "click")
    def sign_button_click(self, **event_args):
        if state.call("sign_now", self._id, self.name_box.text or "", bool(self.agree_box.checked)):
            state.toast("Signed. You can download your copy.", "ok")
            self._one()

    @handle("no_button", "click")
    def no_button_click(self, **event_args):
        self.no_part.visible = True
        state.focus(self.reason_box)

    @handle("reason_button", "click")
    def reason_button_click(self, **event_args):
        if state.call("sign_decline", self._id, self.reason_box.text or ""):
            state.toast("HR sees your answer", "ok")
            self._one()

    @handle("copy_button", "click")
    def copy_button_click(self, **event_args):
        self._copy({"id": self._id})

    # ---- one document, for HR
    def _doc(self):
        r = state.call("sign_doc", self._id)
        if r is None:
            self.doc_part.visible, self.missing_part.visible = False, True
            return
        d = r["doc"]
        self.doc_title.text = d["title"]
        self.doc_meta.text = "%d of %d signed%s. File: %s. Sent on %s by %s.%s" % (d["signed"], d["total"], ", sign by %s" % state.fmt_date(d["due"]) if d["due"] else "", d["file"],
                                                                                 state.fmt_date(d["created"]), d["by"], " Collecting was stopped." if d["closed"] else "")
        self.doc_sha.text = "Fingerprint of the file (SHA-256): " + d["sha"]
        tones = {"signed": "good", "declined": "bad", "waiting": "warn"}
        self.sig_panel.items = [{"id": x["id"], "title": x["person"], "badge": x["status_label"], "tone": tones[x["status"]], "sub": "Signed %s as %s" % (
            state.when(x["signed"]), x["typed"]) if x["signed"] else x["reason"] or " · ".join(t for t in (
                "opened %s" % state.fmt_date(x["opened"]) if x["opened"] else "not opened yet", "reminded %s" % state.fmt_date(x["reminded"]) if x["reminded"] else "") if t),
            "acts": [("copy", "Signed copy")] if x["signed"] else []} for x in r["rows"]]
        live = not d["closed"]
        self.remind_button.visible, self.close_button.visible = live and d["waiting"] > 0, live
        self.delete_button.visible = d["signed"] == 0
        self.add_part.visible = live and bool(r["others"])
        self.add_box.items = [("Choose a person", "")] + [(p["name"], p["id"]) for p in r["others"]]

    @handle("remind_button", "click")
    def remind_button_click(self, **event_args):
        r = state.call("sign_remind", self._id)
        if r:
            state.toast("%s see it at the top of Home" % state.plural(r["reminded"], "person will", "people will"), "ok")
            self._doc()

    @handle("file_button", "click")
    def file_button_click(self, **event_args):
        m = anvil.server.call("sign_file", None, self._id)
        if m is not None:
            anvil.media.download(m)

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        if confirm("Nobody else can sign this document. What was signed stays.", title="Stop collecting?", buttons=[("Keep going", False), ("Stop", True)], role="app-dialog"):
            state.call("sign_close", self._id)
            self._doc()

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        if confirm("It disappears for everyone you sent it to. Nobody signed it yet.", title="Take it back?", buttons=[("Keep it", False), ("Take it back", True)], role="app-dialog"):
            if state.call("sign_delete", self._id):
                router.go("sign")

    @handle("add_button", "click")
    def add_button_click(self, **event_args):
        if self.add_box.selected_value and pack.call("sign_add", self._id, [self.add_box.selected_value]):
            self._doc()
