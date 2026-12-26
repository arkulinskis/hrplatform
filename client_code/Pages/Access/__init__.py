from anvil import *

from ._anvil_designer import AccessTemplate
from ... import router, state

TABS = ["people", "log", "review"]
TONES = {"refused": "bad", "export": "warn", "file": "brand", "review": "good"}


class Access(AccessTemplate):
    """#access/<people|log|review>, HR admins: the live "who can see what", the log nobody can change, the yearly sign-off."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        hr = state.is_hr()
        self.denied_box.visible, self.main_box.visible = not hr, hr
        self._lines: list = []
        if not hr:
            return
        tab = args[0] if args and args[0] in TABS else "people"
        for name, link, part in (("people", self.tab_people, self.people_part), ("log", self.tab_log, self.log_part), ("review", self.tab_review, self.review_part)):
            link.classes["on"] = part.visible = name == tab
            state.set_attr(link, "aria-current", "page" if name == tab else None)
        d = state.call("access_overview")
        if d is None:
            return
        self._d = d
        if tab == "people":
            self.person_box.items = [(p["name"], p["id"]) for p in d["people"]]
            self.person_box.selected_value = args[1] if len(args) > 1 and args[1] in [p["id"] for p in d["people"]] else d["pick"]
            self._matrix()
        elif tab == "log":
            self.log_line.text = ("Recorded since %s. A line is kept for %d days and is deleted after that, the next time someone opens the workspace. "
                                  "Nobody can change or remove a line, HR admins included. It holds who, when and what: no address, device or place." % (
                                      state.fmt_date(d["since"]) or "today", d["keep_days"]))
            self._log()
        else:
            self._review(d)

    def _matrix(self):
        r = state.call("access_matrix", self.person_box.selected_value)
        if r is None:
            return
        self.matrix_line.text = "Who can see this about %s today" % r["name"]
        self.matrix_panel.items = [{"title": x["label"], "sub": x["who"] or ", ".join(x["names"]), "badge": "Everyone" if x["wide"] else
                                    "Nobody" if not x["names"] else state.plural(len(x["names"]), "person", "people"),
                                    "tone": "warn" if x["wide"] else ""} for x in r["rows"]]

    @handle("person_box", "change")
    def person_box_change(self, **event_args):
        self._matrix()

    def _log(self):
        r = state.call("access_lines", self.kind_box.selected_value or "", len(self._lines))
        if r is None:
            return
        if not self.kind_box.items:
            self.kind_box.items = [("Everything", "")] + [(k["label"], k["key"]) for k in r["kinds"]]
        self._lines += [{"title": x["who"], "sub": "%s · %s" % (state.when(x["when"]), x["what"]), "badge": x["label"], "tone": TONES.get(x["kind"], "")}
                        for x in r["items"]]
        self.log_panel.items = self._lines
        self.no_log.visible = not self._lines
        self.more_button.visible = len(self._lines) < r["total"]

    @handle("kind_box", "change")
    def kind_box_change(self, **event_args):
        self._lines = []
        self._log()

    @handle("more_button", "click")
    def more_button_click(self, **event_args):
        self._log()

    @handle("csv_button", "click")
    def csv_button_click(self, **event_args):
        r = state.call("access_csv")
        if r:
            state.download_text(r["csv"], r["name"], "text/csv")

    def _review(self, d):
        self.due_line.text = ("The next review is due on %s. It was due by now if this date has passed." if d["is_due"] else "The next review is due on %s.") % state.fmt_date(d["due"])
        if d["is_due"]:
            self.due_line.text = "This review is due since %s. It takes about ten minutes." % state.fmt_date(d["due"])

        def who(x):
            seen = "last sign-in %s" % state.fmt_date(x["last"]) if x["last"] else "no sign-in recorded since %s" % state.fmt_date(d["since"]) if x["account"] else "has no account yet"
            return {"title": x["name"], "sub": " · ".join(t for t in (x["sub"], seen) if t), "href": router.href("person", x["id"])}
        self.admins_panel.items = [who(x) for x in d["admins"]]
        self.managers_panel.items = [who(x) for x in d["managers"]]
        self.links_panel.items = [{"title": x["what"], "sub": "%s: %s" % (x["who"], x["note"])} for x in d["links"]]
        self.no_links.visible = not d["links"]
        self.exports_line.text = "%s recorded%s." % (state.plural(d["exports"], "export"), "" if d["since"] is None else " since %s" % state.fmt_date(d["since"]))
        self.roles_panel.items = [{"title": x["person"], "sub": "%s to %s, by %s, %s" % (x["old"] or "none", x["new"] or "none", x["by"], state.fmt_date(x["when"]))}
                                  for x in d["roles"]]
        self.no_roles.visible = not d["roles"]
        self.sign_part.visible = d["can_sign"]
        self.past_panel.items = [{"title": "%s, signed by %s" % (state.fmt_date(x["when"]), x["by"]), "sub": " · ".join(t for t in (
            "HR admins: %s" % ", ".join(x["facts"].get("admins", [])), "%d managers" % x["facts"].get("managers", 0),
            "%d open addresses" % x["facts"].get("links", 0), "%d exports" % x["facts"].get("exports", 0), x["note"]) if t)} for x in d["reviews"]]
        self.no_past.visible = not d["reviews"]

    @handle("sign_button", "click")
    def sign_button_click(self, **event_args):
        ticks = {"admins": self.t_admins, "managers": self.t_managers, "links": self.t_links, "exports": self.t_exports, "roles": self.t_roles}
        r = state.call("access_sign_off", [k for k, b in ticks.items() if b.checked], self.note_box.text or "")
        if r:
            state.toast("Signed. The next one is due on %s." % state.fmt_date(r["due"]), "ok")
            router.go("access", "review")
