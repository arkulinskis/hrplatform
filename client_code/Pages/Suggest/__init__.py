from anvil import *

from ._anvil_designer import SuggestTemplate
from ... import state
from anvil.js import window


class Suggest(SuggestTemplate):
    """#suggest: write without a name; the secret key of each thread stays in this browser (server_code/Suggest.py)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self._slot = "box." + str((state.me() or {}).get("company") or "")
        self._d: dict = {}
        self.mine_panel.add_event_handler("x-write", self._more)
        self.mine_panel.add_event_handler("x-key", self._key)
        self.mine_panel.add_event_handler("x-forget", self._forget)
        self.hr_panel.add_event_handler("x-write", self._reply)
        self.hr_panel.add_event_handler("x-done", self._done)
        self._load()

    def _keys(self):
        return [str(k) for k in (state.store_get(self._slot) or [])]

    def _load(self):
        own = not (state.me() or {}).get("viewing_as")
        d = state.call("suggest_state", self._keys() if own else [])
        if d is None:
            return
        self._d = d
        self.write_part.visible, self.closed_part.visible = d["open"] and d["own"], not (d["open"] and d["own"])
        self.closed_text.text = "Suggestions can't be written while you preview as someone else." if not d["own"] else \
            "The box opens when %d people outside HR have an account. Now it is %d: with fewer it would be easy to guess who wrote." % (d["need"], d["have"])
        self.mine_panel.items = [dict(t, can_write=d["open"]) for t in d["mine"]]
        self.mine_part.visible = bool(d["mine"])
        self.hr_part.visible = d["is_admin"]
        if d["is_admin"]:
            self.hr_panel.items = d["threads"]
            self.no_hr.visible = not d["threads"]

    @handle("send_button", "click")
    def send_button_click(self, **event_args):
        key = str(window.HR.secret())
        self.send_button.enabled = False
        try:
            if state.call("suggest_send", self.text_box.text or "", key):
                state.store_set(self._slot, self._keys() + [key])
                self.text_box.text = ""
                state.toast("On its way, without your name", "ok")
                self._load()
        finally:
            self.send_button.enabled = True

    def _more(self, item, text, **event_args):
        if state.call("suggest_send", text, item["key"]):
            self._load()

    def _key(self, item, **event_args):
        state.copy(item["key"], "Key copied. Whoever has it can read this thread.")

    def _forget(self, item, **event_args):
        if confirm("Copy the key first if you want to read the answer later. HR keeps the message.", title="Remove it from this browser?",
                   buttons=[("Keep it", False), ("Remove", True)], role="app-dialog"):
            state.store_set(self._slot, [k for k in self._keys() if k != item["key"]])
            self._load()

    @handle("key_button", "click")
    def key_button_click(self, **event_args):
        k = (self.key_box.text or "").strip().lower()
        if not k or k in self._keys():
            return
        r = state.call("suggest_state", [k])
        if r and r["mine"]:
            state.store_set(self._slot, self._keys() + [k])
            self.key_box.text = ""
            self._load()
        else:
            state.toast("No thread opens with that key.", "error")

    def _reply(self, item, text, **event_args):
        if state.call("suggest_reply", item["id"], text):
            state.toast("Sent. The writer sees it on this page.", "ok")
            self._load()

    def _done(self, item, **event_args):
        if state.call("suggest_done", item["id"], item["status"] != "done"):
            self._load()
