from anvil import *

from ._anvil_designer import WeekPageTemplate
from ... import state


class WeekPage(WeekPageTemplate):
    """The first week page itself (FirstWeek._page), the same in the preview, behind the private address and after signing in."""

    def __init__(self, **properties):
        super().__init__(**properties)
        p = self.item
        self.hello_h.text = "Welcome to %s, %s" % (p["company"], p["first"])
        state.heading(self.hello_h, 1 if p.get("top") else 2)
        self.start.text = "Your first day is %s." % state.weekday_date(p["start"], True)
        for key, label, part in (("hello", self.hello, self.hello), ("where", self.where, self.where_part), ("bring", self.bring, self.bring_part),
                                 ("ask", self.ask, self.ask_part)):
            label.text, part.visible = p[key], bool(p[key])
        self.plan_panel.items, self.plan_part.visible = p["plan"], bool(p["plan"])
        self.people_panel.items = [{"title": x["name"], "sub": x["title"]} for x in p["people"]]
        self.people_part.visible = bool(p["people"])
        self.docs_panel.items, self.docs_part.visible = p["docs"], bool(p["docs"])
