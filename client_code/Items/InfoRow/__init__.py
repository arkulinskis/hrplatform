from anvil import *

from ._anvil_designer import InfoRowTemplate
from ... import state


class InfoRow(InfoRowTemplate):
    """One line of any list: {title, sub?, href?, badge?, tone? (good, warn, bad, brand), acts?: [(key, text)] up to 3}.
    A button raises x-act(key, item, button) on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        self.title.text = it["title"]
        self.sub.text, self.sub.visible = it.get("sub") or "", bool(it.get("sub"))
        if it.get("href"):
            state.set_attr(self.link, "href", it["href"])
        self.badge.text, self.badge.visible = it.get("badge") or "", bool(it.get("badge"))
        if it.get("tone"):
            self.badge.role = ["badge", "badge-" + it["tone"]]
        acts = it.get("acts") or []
        self.acts.visible = bool(acts)
        self._keys = [k for k, _ in acts]
        for i, b in enumerate((self.a1, self.a2, self.a3)):
            b.visible = i < len(acts)
            if b.visible:
                b.text = acts[i][1]
                state.set_control_attr(b, "aria-label", "%s: %s" % (acts[i][1], it["title"]))

    def _go(self, i, button):
        self.parent.raise_event("x-act", key=self._keys[i], item=self.item, button=button)

    @handle("a1", "click")
    def a1_click(self, **event_args):
        self._go(0, self.a1)

    @handle("a2", "click")
    def a2_click(self, **event_args):
        self._go(1, self.a2)

    @handle("a3", "click")
    def a3_click(self, **event_args):
        self._go(2, self.a3)
