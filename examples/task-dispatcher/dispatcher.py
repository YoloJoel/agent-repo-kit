"""In-memory task dispatcher with dynamic default retries and reentrancy rules."""

from dataclasses import dataclass

from config import UNSET, normalize_retries, validate_default_retries


@dataclass
class _Entry:
    id: int
    topic: str
    handler: object
    retries: object


class TaskDispatcher:
    """Single-threaded in-memory event task dispatcher."""

    def __init__(self, default_retries=1, audit_sink=None):
        self.default_retries = validate_default_retries(default_retries)
        self.audit_sink = audit_sink
        self._entries = []
        self._next_id = 1
        self.succeeded_count = 0
        self.failed_count = 0
        self.audit_failures = 0
        self.last_errors = {}

    def register(self, topic, handler, *, retries=UNSET):
        if not isinstance(topic, str) or not topic.strip():
            raise ValueError("topic must be a non-empty string")
        if not callable(handler):
            raise ValueError("handler must be callable")
        if retries is not UNSET:
            normalize_retries(retries, self.default_retries)
        entry_id = self._next_id
        self._next_id += 1
        self._entries.append(_Entry(id=entry_id, topic=topic, handler=handler, retries=retries))
        return entry_id

    def unregister(self, entry_id):
        for index, entry in enumerate(self._entries):
            if entry.id == entry_id:
                del self._entries[index]
                return True
        return False

    def update_default_retries(self, default_retries):
        self.default_retries = validate_default_retries(default_retries)
        return self.default_retries

    def active_ids(self, topic=None):
        return [
            entry.id
            for entry in self._entries
            if topic is None or entry.topic == topic
        ]

    def _is_active(self, entry_id):
        return any(entry.id == entry_id for entry in self._entries)

    def dispatch(self, topic, payload):
        snapshot = [entry for entry in self._entries if entry.topic == topic]
        delivered = []
        failed_ids = []

        for entry in snapshot:
            if not self._is_active(entry.id):
                continue
            max_attempts = 1 + normalize_retries(entry.retries, self.default_retries)
            attempts = 0
            while attempts < max_attempts:
                attempts += 1
                try:
                    result = entry.handler(payload)
                except RuntimeError as exc:
                    if not self._is_active(entry.id) or attempts >= max_attempts:
                        self.failed_count += 1
                        self.last_errors[entry.id] = str(exc)
                        failed_ids.append(entry.id)
                        break
                else:
                    self.succeeded_count += 1
                    delivered.append((entry.id, result))
                    break

        if self.audit_sink is not None:
            try:
                self.audit_sink(
                    {
                        "topic": topic,
                        "delivered": len(delivered),
                        "failed": len(failed_ids),
                    }
                )
            except Exception:
                self.audit_failures += 1
                raise

        return {"delivered": [item for _, item in delivered], "failed_ids": failed_ids}
