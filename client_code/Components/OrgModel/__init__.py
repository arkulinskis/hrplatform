import json

from anvil import *
import anvil.js
from anvil.js import window

from ._anvil_designer import OrgModelTemplate


class OrgModel(OrgModelTemplate):
    """Wraps HR.model (theme/assets/hr-nd.js). Without WebGL the flat chart underneath stays."""

    def __init__(self, **properties):
        self._data, self._focus, self._selected, self._model = None, "", "", None
        self._pick = anvil.js.report_exceptions(self._on_pick)
        super().__init__(**properties)

    def _on_pick(self, emp_id):
        self._selected = emp_id
        self.raise_event("select", emp_id=emp_id)

    @handle("", "show")
    def form_show(self, **event_args):
        if self._model is None:
            self._model = window.HR.model(self.dom_nodes["host"], {"onSelect": self._pick})
            self._send()

    @handle("", "hide")
    def form_hide(self, **event_args):
        if self._model is not None:
            self._model.dispose()   # frees the graphics memory
            self._model = None

    def _send(self):
        if self._model is None or self._data is None:
            return
        text = json.dumps(self._data)
        window.HR.orgChart(self.dom_nodes["still"], text, {})
        self._model.focus(self._focus)
        self._model.select(self._selected)
        self._model.data(text)

    @handle("left_button", "click")
    def left_button_click(self, **event_args):
        if self._model is not None:
            self._model.turn(-0.45)

    @handle("right_button", "click")
    def right_button_click(self, **event_args):
        if self._model is not None:
            self._model.turn(0.45)

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value
        self._send()

    @property
    def focus(self):
        return self._focus

    @focus.setter
    def focus(self, value):
        self._focus = value or ""
        if self._model is not None:
            self._model.focus(self._focus)

    @property
    def selected(self):
        return self._selected

    @selected.setter
    def selected(self, value):
        self._selected = value or ""
        if self._model is not None:
            self._model.select(self._selected)
