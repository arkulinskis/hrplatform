from anvil import *

from ._anvil_designer import AskTemplate
from ... import router, state
from ...Dialogs.RequestTimeOff import RequestTimeOff


class Ask(AskTemplate):
    """#ask/<words>: a request from a chat link (server_code/Ask.py). Opening the link only fills in the form; the person presses Send."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self._words = args[0] if args else ""
        self.text_box.text = self._words
        self.sent_part.visible = self.heard.visible = False
        self.link_label.text = state.app_url("ask", "vacation 5 to 7 jan").replace("%20", "+")
        self.wait_panel.add_event_handler("x-act", self._copy_wait)
        self._waiting()

    def _waiting(self):
        d = state.call("timeoff_overview")
        rows = [r for r in d["mine"] if r["status"] == "pending"] if d else []
        self.wait_panel.items = [{"title": state.date_range(r["start"], r["end"]), "sub": state.days(r["days"]), "req": r, "acts": [("copy", "Copy message")]} for r in rows]
        self.no_wait.visible = not rows

    def _message(self, r):
        """Without the type: a chat is no place for the reason."""
        return "Time off request, %s (%s). Could you answer it here? %s" % (state.date_range(r["start"], r["end"]), state.days(r["days"]), state.app_url("approve", r["id"]))

    def _copy_wait(self, item, **event_args):
        state.copy(self._message(item["req"]), "Message copied")

    @handle("", "show")
    def form_show(self, **event_args):
        if self._words:
            self._words = ""
            state.later(self._open)

    @handle("text_box", "pressed_enter")
    def text_box_pressed_enter(self, **event_args):
        self._open()

    @handle("go_button", "click")
    def go_button_click(self, **event_args):
        self._open()

    def _open(self):
        r = state.call("ask_read", (self.text_box.text or "").replace("+", " "), state.today_iso())
        if r is None:
            return
        missing = [t for t, v in (("the type", r["type_id"]), ("the dates", r["start"])) if not v]
        self.heard.visible = bool(missing)
        self.heard.text = "I couldn't read %s in that. Fill it in on the form." % " and ".join(missing)
        req = alert(RequestTimeOff(types=r["types"], balances=r["balances"], prefill=r), buttons=[], role="app-dialog", large=True)
        if not req:
            return
        self.heard.visible = False
        if req.get("status") == "pending" and req.get("mine"):
            self.message.text = self._message(req)
            self.sent_part.visible = True
            state.toast("Request sent%s" % (" to %s" % r["boss"] if r["boss"] else ""), "ok")
        else:
            state.toast("Time off saved", "ok")
        self._waiting()

    @handle("copy_button", "click")
    def copy_button_click(self, **event_args):
        state.copy(self.message.text, "Message copied")

    @handle("link_button", "click")
    def link_button_click(self, **event_args):
        state.copy(self.link_label.text, "Link copied")
