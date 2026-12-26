from anvil import *

from ._anvil_designer import ThreadCardTemplate
from ... import state


class ThreadCard(ThreadCardTemplate):
    """A suggestion thread, for its writer (item["key"] is the secret key) or for HR (item["id"]). Raises x-write(item, text),
    x-done(item), x-key(item), x-forget(item) on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        mine = bool(it.get("key"))
        lines = []
        for m in it["messages"]:
            if m["from"] == "hr":
                who = "%s (HR)%s" % (m["by"] or "HR", "" if mine else ", " + state.fmt_date(m["on"]))
            elif mine:
                who = "You" + ("" if m["arrived"] else ", not with HR yet")
            else:
                who = "Someone in the company, arrived in the week of %s" % state.fmt_date(m["on"])
            lines.append({"who": who, "text": m["text"], "hr": m["from"] == "hr"})
        self.lines.items = lines
        done = it["status"] == "done"
        self.state_badge.text = "Sample" if it.get("sample") else "Done" if done else "Open"
        self.state_badge.role = ["badge"] + ([] if done or it.get("sample") else ["badge-brand"])
        self.when.visible = False
        self.key_button.visible = self.forget_button.visible = mine
        self.done_button.visible = not mine
        self.done_button.text = "Open again" if done else "Mark as done"
        self.write_part.visible = it.get("can_write", True)
        self.send_button.text = "Add to this thread" if mine else "Reply"

    @handle("send_button", "click")
    def send_button_click(self, **event_args):
        self.parent.raise_event("x-write", item=self.item, text=self.text_box.text or "", button=self.send_button)

    @handle("done_button", "click")
    def done_button_click(self, **event_args):
        self.parent.raise_event("x-done", item=self.item)

    @handle("key_button", "click")
    def key_button_click(self, **event_args):
        self.parent.raise_event("x-key", item=self.item)

    @handle("forget_button", "click")
    def forget_button_click(self, **event_args):
        self.parent.raise_event("x-forget", item=self.item)
