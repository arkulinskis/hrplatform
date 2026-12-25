from anvil import *

from ._anvil_designer import LandingTemplate
from ... import lifetime, state

# The hero's example company (fictional) at four moments: (id, name, tone, team, first stop, last stop,
# {stop: (title, manager)}) - the newest entry at or before a stop counts, the way the real change history works.
STOPS = ["1 January 2024", "1 January 2025", "1 January 2026", "today"]
CAST = [
    ("a", "Amara Okafor", 0, "Leadership", 0, 3, {0: ("Chief Executive", None)}),
    ("b", "Mateus Silva", 2, "Engineering", 0, 3, {0: ("Engineer", "a"), 1: ("CTO", "a")}),
    ("c", "Grace Kim", 4, "Sales", 0, 3, {0: ("Account Executive", "a"), 1: ("Head of Sales", "a")}),
    ("e", "Lena Fischer", 1, "Engineering", 0, 3, {0: ("Engineer", "a"), 1: ("Senior Engineer", "b"), 3: ("Engineering Manager", "b")}),
    ("d", "Priya Raman", 3, "People", 1, 3, {1: ("People Partner", "a")}),
    ("g", "Oliver Bennett", 2, "Sales", 1, 3, {1: ("Account Executive", "c")}),
    ("p", "Peter Lindqvist", 5, "Sales", 1, 2, {1: ("Account Executive", "c")}),
    ("k", "Kwame Mensah", 4, "Engineering", 1, 3, {1: ("Backend Engineer", "b"), 3: ("Senior Engineer", "e")}),
    ("f", "Noor Haddad", 5, "Design", 2, 3, {2: ("Design Lead", "b")}),
    ("h", "Mei Chen", 0, "Sales", 2, 3, {2: ("Customer Success", "c")}),
    ("s", "Sofia Marchetti", 1, "Engineering", 2, 3, {2: ("Frontend Engineer", "b"), 3: ("Frontend Engineer", "e")}),
    ("y", "Yuki Tanaka", 3, "Engineering", 2, 3, {2: ("Backend Engineer", "b"), 3: ("Backend Engineer", "e")}),
    ("j", "Jonah Reyes", 4, "Engineering", 3, 3, {3: ("Backend Engineer", "e")}),
    ("n", "Hana Novak", 1, "Design", 3, 3, {3: ("Brand Designer", "f")}),
    ("r", "\u00c9mile Gagnon", 2, "Design", 2, 3, {2: ("Product Designer", "f")}),
]


def company_at(stop):
    nodes = []
    for pid, name, tone, team, first, last, jobs in CAST:
        if first <= stop <= last:
            title, boss = jobs[max(k for k in jobs if k <= stop)]
            nodes.append({"id": pid, "name": name, "title": title, "department": team, "tone": tone, "manager_id": boss,
                          "initials": state.initials(name), "status": "active"})
    roles = [{"title": "Senior Engineer", "department": "Engineering", "manager_id": "e"}] if stop == 3 else []
    return {"company": "Larkspur Studio", "nodes": nodes, "open_roles": roles}


# The app's video on the Addanapp YouTube channel (APP_MAKER/youtube/manifest.json), shown in the Watch section.
YT_VIDEO = "MbQhTMMJ4Uo"
# The step-by-step how-to video (APP_MAKER/youtube/watch_both.py), the second frame in the Watch section.
YT_HOWTO = "Z7Noj3Y56Pc"


class Landing(LandingTemplate):
    """#landing, the front page for visitors (Persuade mode): the 3D company model with an example company you can see on
    four days, any-date reports, balances, steps, the rest, FAQ. Static copy lives in the template."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.dom_nodes["yt_cover"].addEventListener("click", self._play)
        self.dom_nodes["yt_cover_howto"].addEventListener("click", self._play_howto)
        me = state.me()
        self.guest_cta.visible = not me
        self.member_cta.visible = bool(me)
        if me:
            state.set_attr(self.band_link, "href", "#home")
        state.live(self.stop_text)
        self._stop(3)
        if lifetime.gate_on():
            s = lifetime.status()
            self.price_answer.text = ("Yes: records, time off, hiring, reviews, today's reports, one re-org draft and every export are free in early "
                                      "access. The Planning pack is $%g once per company, not a subscription. It adds reports and "
                                      "the org chart on past dates, comparing two dates, carrying out re-org plans, and more saved reports." % s["price"])

    def _stop(self, stop):
        d = company_at(stop)
        self.model.data = d
        for i, b in enumerate((self.y0, self.y1, self.y2, self.y3)):
            b.classes["on"] = i == stop
        self.stop_text.text = "An example company, %s: %s" % (STOPS[stop], state.plural(len(d["nodes"]), "person", "people"))

    def stop_click(self, event):
        self._stop(int(event.currentTarget.getAttribute("data-stop")))

    def _play(self, event):
        """Swap the video's cover for YouTube's player (privacy-enhanced); nothing loads from YouTube before this click."""
        self.dom_nodes["yt_frame"].innerHTML = (
            '<iframe src="https://www.youtube-nocookie.com/embed/' + YT_VIDEO + '?autoplay=1&rel=0&playsinline=1" '
            'title="HR Platform video" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe>')


    def _play_howto(self, event):
        """Swap the how-to video's cover for YouTube's player (privacy-enhanced); nothing loads from YouTube before this click."""
        self.dom_nodes["yt_frame_howto"].innerHTML = (
            '<iframe src="https://www.youtube-nocookie.com/embed/' + YT_HOWTO + '?autoplay=1&rel=0&playsinline=1" '
            'title="HR Platform how-to video" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe>')