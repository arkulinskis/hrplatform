"""The Planning pack on the page side: one payment covers every HR admin of the company, so the server decides
(Workspace.pack_unlocked) and a locked reply opens the offer here.

    pack.call(fn, *args)   like state.call, but {"ok": False, "locked": "Reports on a past date"} shows the offer
    pack.status()          {"gate", "unlocked", "price", "is_admin"}
"""
import anvil.server

from . import lifetime, state


def call(fn, *args):
    r = anvil.server.call(fn, *args)
    if isinstance(r, dict) and r.get("ok") is False:
        if r.get("locked"):
            lifetime.offer(r["locked"])
        else:
            state.toast(r.get("error") or "That didn't work.", "error")
        return None
    return r


def status():
    return anvil.server.call("pack_status")
