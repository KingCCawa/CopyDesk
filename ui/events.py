"""One Qt wake-up per burst. Producers never access a widget."""
from collections import deque
from queue import Empty
from threading import Lock

from PySide6.QtCore import QObject, Signal


class EventChannel(QObject):
    ready = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self._lock = Lock()
        self._items = deque()

    def put(self, event):
        with self._lock:
            wake = not self._items
            self._items.append(event)
        if wake:
            try:
                self.ready.emit()
            except RuntimeError:
                # A daemon worker completed after the main window was destroyed.
                pass

    def wake_if_pending(self):
        # Also continue the burst if a previous UI handler raised.
        with self._lock:
            pending = bool(self._items)
        if pending:
            self.ready.emit()

    def get_nowait(self):
        with self._lock:
            if not self._items:
                raise Empty
            return self._items.popleft()
