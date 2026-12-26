from anvil import *

from ._anvil_designer import ApproveTemplate
from ... import state
from ...Dialogs.DecideRequest import DecideRequest


class Approve(ApproveTemplate):
    """#approve/<request>: the link from a chat message. The server shows it only to the person, the managers above and HR."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self._id = args[0] if args else ""
        self.req_panel.add_event_handler("x-decide", self._decide)
        self.req_panel.add_event_handler("x-cancel", self._cancel)
        self._load()

    def _load(self):
        import anvil.server
        r = anvil.server.call("ask_status", self._id)
        ok = bool(r.get("ok"))
        self.found_part.visible, self.missing_part.visible = ok, not ok
        if not ok:
            self.missing_text.text = r.get("error") or ""
            return
        d = r["request"]
        self.req_panel.items = [dict(d, show_person=True)]
        self.left_line.visible = r["left"] is not None
        self.left_line.text = "%s left this year%s." % (state.days(r["left"]), ", with this request set aside" if d["status"] == "pending" else "") if r["left"] is not None else ""

    def _decide(self, req, approve, button=None, **event_args):
        r = state.call("decide_request", req["id"], True, "") if approve else alert(DecideRequest(req=req), buttons=[], role="app-dialog", large=True)
        if r:
            state.toast("Approved" if approve else "Declined", "ok")
        self._load()

    def _cancel(self, req, button=None, **event_args):
        if confirm("The days go back to the balance.", title="Cancel this time off?", buttons=[("Keep it", False), ("Cancel request", True)], role="app-dialog"):
            state.call("cancel_request", req["id"])
            self._load()
