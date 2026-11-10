import copy
import threading


class ResultManager:
    """Bounded latest-result storage, ready for a metadata-only API subscriber."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._result: dict = {}

    def publish(self, result: dict) -> None:
        with self._lock:
            self._result = copy.deepcopy(result)

    def latest(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._result)
