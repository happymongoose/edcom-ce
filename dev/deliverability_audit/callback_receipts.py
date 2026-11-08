"""Bounded accounting for replayable callbacks in disposable native fixtures."""
from collections import Counter
import hashlib
import json

class CallbackLedger:
    def __init__(self):
        self._seen = {"admission": {}, "finish": {}}
        self._raw = Counter()
        self._outcomes = Counter()

    def record(self, kind, document):
        if kind not in self._seen:
            raise ValueError("Unknown callback kind")
        attempt = document.get("attempt_id")
        if not isinstance(attempt, str) or not attempt:
            raise ValueError("Missing attempt identity")
        if kind == "finish" and document.get("outcome") not in {"sent", "rejected", "unknown"}:
            raise ValueError("Invalid terminal outcome")
        self._raw[kind] += 1
        digest = hashlib.sha256(json.dumps(document, sort_keys=True, separators=(",", ":")).encode()).digest()
        prior = self._seen[kind].get(attempt)
        if prior is not None:
            if prior != digest:
                raise ValueError("Conflicting callback replay")
            return False
        self._seen[kind][attempt] = digest
        if kind == "finish":
            self._outcomes[document["outcome"]] += 1
        return True

    def summary(self):
        return {
            "admission_attempts": len(self._seen["admission"]),
            "finish_attempts": len(self._seen["finish"]),
            "admission_callbacks": self._raw["admission"],
            "finish_callbacks": self._raw["finish"],
            "replayed_admissions": self._raw["admission"] - len(self._seen["admission"]),
            "replayed_finishes": self._raw["finish"] - len(self._seen["finish"]),
            "sent": self._outcomes["sent"],
            "rejected": self._outcomes["rejected"],
            "unknown": self._outcomes["unknown"],
        }
