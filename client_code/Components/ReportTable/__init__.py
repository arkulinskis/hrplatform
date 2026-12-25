import json

from anvil import *
from anvil.js import window

from ._anvil_designer import ReportTableTemplate


class ReportTable(ReportTableTemplate):
    """Wraps HR.table (the first 500 rows; the CSV has them all)."""

    def __init__(self, **properties):
        self._data = None
        super().__init__(**properties)

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, value):
        self._data = value
        window.HR.table(self.dom_nodes["host"], json.dumps(value))
