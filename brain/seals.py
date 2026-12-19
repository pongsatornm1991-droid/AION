"""Sealed forecasts: the public can check that Nimit never edits a prediction after the fact.

Owner, 2026-12-19 ("do it all"). When Nimit makes a forecast, a SHA-256 of its exact content (id, claim, probability,
dates) is appended to `content/seals/<YYYY-MM>.jsonl` in the public repository -- only the hash and the dates, not the
claim -- and the workflow commits it, so git's own timestamp shows the hash existed before the outcome was known. When
the forecast is judged, the plain text that produces the hash is appended as a "reveal" line; anyone can run
sha256 on it and compare. Nothing here is a secret and nothing is ever rewritten: lines are only appended.
"""

import hashlib
import json
from pathlib import Path

DIR = "content/seals"


def canonical(record):
    return "|".join(str(x) for x in (record["id"], record["claim"], f"{float(record['probability']):.2f}", record["made_on"], record["due_on"]))


def digest(record):
    return hashlib.sha256(canonical(record).encode("utf-8")).hexdigest()


def verify(record):
    """True if the record still matches the seal it was given when made."""
    return bool(record.get("seal")) and record["seal"] == digest(record)


class Seals:
    def __init__(self, root="."):
        self.root = Path(root)

    def _file(self, day):
        return self.root / DIR / f"{str(day)[:7]}.jsonl"

    def _lines(self, path):
        if not path.exists():
            return []
        out = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    def _append(self, path, row):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")

    def sync(self, made, resolved):
        """Append a seal line for every forecast not yet sealed and a reveal line for every judged one not yet revealed.
        Returns (new_seals, new_reveals)."""
        sealed = revealed = 0
        for pid, record in sorted(made.items()):
            if not record.get("seal"):
                continue
            path = self._file(record["made_on"])
            rows = self._lines(path)
            if not any(r.get("seal") == record["seal"] and "reveal" not in r for r in rows):
                self._append(path, {"seal": record["seal"], "made_on": record["made_on"], "due_on": record["due_on"]})
                sealed += 1
            result = resolved.get(pid)
            if result and not any(r.get("seal") == record["seal"] and "reveal" in r for r in self._lines(path)) and verify(record):
                self._append(path, {"seal": record["seal"], "reveal": canonical(record), "outcome": result["outcome"],
                                    "resolved_on": result["resolved_on"]})
                revealed += 1
        return sealed, revealed
