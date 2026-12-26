from anvil import *

from ._anvil_designer import WelcomeTemplate
from ... import state
import anvil.server


class Welcome(WelcomeTemplate):
    """#welcome/<key>: a new hire's first week page without an account. It ends on its date."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        r = anvil.server.call("welcome_page", args[0] if args else "")
        ok = bool(r.get("ok"))
        self.ok_part.visible, self.bad_part.visible = ok, not ok
        if ok:
            self.page_panel.items = [dict(r["page"], top=True)]
            self.until.text = "This private page closes after %s. Please don't pass the link on." % state.fmt_date(r["until"])
        else:
            self.bad_text.text = r.get("error") or ""
