"""Nimit writes code for its own thinking modules -- as a proposal a human merges.

Owner, 2026-12-15: interested in the AI writing code itself, because that is how
it can evolve. Decision (option ข, unchanged): anything touching code stays
human-approved. So this lane writes code but never ships it:

  propose  (job 1, has the AI key + memory, no write access to the repo)
      picks one open problem Nimit itself recorded (category `self_improvement`),
      asks the model which of ALLOWED_MODULES it concerns, then for exact
      search/replace edits. Code -- not the model -- checks every edit.
  verify   (job 2, no secrets)
      applies the edits to a fresh checkout, runs the whole deterministic test
      suite, and only if it passes pushes a branch `nimit/proposal-<id>` and
      opens a pull request. Nothing is merged by this lane, ever.

What an edit may touch: ALLOWED_MODULES (Nimit's reading, forecasting, dreaming
and drawing modules), brand-new `brain/<name>.py` files, and `tests/test_*.py`.
It can never touch: the claim-safety gate, the evaluator, identity disclosure,
publishing mode, tool lifecycle, publishers, providers, workflows, core/ files,
main.py or this file -- those are simply not on the list.

Limits: MAX_EDITS edits, MAX_CHANGED_LINES changed lines, every `old` string must
occur exactly once in the current file, the result must parse as Python, and one
proposal is written per run at most. A proposal that fails the tests is dropped.
"""

import ast
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

CATEGORY = "code_proposals"
ALLOWED_MODULES = (
    "brain/world_news.py", "brain/open_data.py", "brain/frame_compare.py", "brain/watch.py",
    "brain/predictions.py", "brain/night_dream.py", "brain/brush_macros.py", "brain/content_evolution.py",
)
# never creatable or editable, even if the name is free in a given checkout: the gates and everything that publishes
PROTECTED = frozenset(
    f"brain/{name}.py" for name in (
        "social", "evaluator", "identity_disclosure", "publishing_mode", "tools", "persona", "claim_safety", "correction",
        "code_proposals", "provider_credit", "production_control", "autonomy", "policy", "lifecycle", "credentials", "secrets",
        "approvals", "inbox", "seals", "calibration", "dashboard", "interests", "lessons", "continuity", "memory_graph", "graph_view", "monthly_report", "ai_study", "evolution_loop", "self_tests", "ask_channel", "own_voice", "own_inquiry", "own_goals", "own_essay", "lab_common", "football_lab", "energy_lab", "quantum_lab", "quantum_room", "world", "world_games", "world_page", "match", "game_clip", "sensors", "public_window", "public_dashboard", "charts", "data_clip", "thought_brief", "claude_clips", "comment_reply", "reels", "youtube", "visual_content",
    )
)
NEW_MODULE = re.compile(r"^brain/[a-z][a-z0-9_]{2,40}\.py$")
TEST_FILE = re.compile(r"^tests/test_[a-z0-9_]{2,40}\.py$")
MAX_EDITS = 4
MAX_CHANGED_LINES = 150
MAX_SOURCE_CHARS = 40000


class ProposalError(ValueError):
    pass


def path_allowed(path, root):
    """An existing file only if it is on ALLOWED_MODULES; otherwise a new brain module or a test file."""
    if not isinstance(path, str) or ".." in path or path.startswith(("/", "\\")) or "\\" in path:
        return False
    exists = (Path(root) / path).exists()
    if path in PROTECTED:
        return False
    if path in ALLOWED_MODULES:
        return True
    if TEST_FILE.match(path):
        return True
    return bool(NEW_MODULE.match(path)) and not exists


def check_edits(edits, root):
    """Validate a list of {"path","old","new"} against the working tree. Returns [(path, new_text)]; raises ProposalError."""
    if not isinstance(edits, list) or not 1 <= len(edits) <= MAX_EDITS:
        raise ProposalError(f"need 1-{MAX_EDITS} edits")
    texts, changed = {}, 0
    for edit in edits:
        if not isinstance(edit, dict) or not path_allowed(edit.get("path"), root):
            raise ProposalError(f"path not allowed: {edit.get('path') if isinstance(edit, dict) else edit!r}")
        path, old, new = edit["path"], edit.get("old") or "", edit.get("new")
        if not isinstance(new, str) or old == new:
            raise ProposalError(f"empty or no-op edit for {path}")
        if path not in texts:
            target = Path(root) / path
            texts[path] = target.read_text(encoding="utf-8").replace("\r\n", "\n") if target.exists() else ""
        if old:
            if texts[path].count(old) != 1:
                raise ProposalError(f"old text must occur exactly once in {path} (found {texts[path].count(old)})")
            texts[path] = texts[path].replace(old, new)
        elif texts[path]:
            raise ProposalError(f"{path} exists: give the text to replace")
        else:
            texts[path] = new
        changed += abs(len(new.splitlines()) - len(old.splitlines())) + max(len(new.splitlines()), len(old.splitlines()))
    if changed > MAX_CHANGED_LINES:
        raise ProposalError(f"too large: {changed} changed lines (limit {MAX_CHANGED_LINES})")
    for path, text in texts.items():
        try:
            ast.parse(text)
        except SyntaxError as exc:
            raise ProposalError(f"{path} does not parse: {exc.msg} line {exc.lineno}")
    return sorted(texts.items())


def apply_edits(edits, root):
    """Write validated edits into the working tree (LF endings). Returns the paths written."""
    written = []
    for path, text in check_edits(edits, root):
        target = Path(root) / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    return written


def _json(raw):
    return json.loads(raw[raw.find("{"):raw.rfind("}") + 1])


class CodeProposals:
    def __init__(self, memory, provider, root=".", now=None):
        self.memory, self.provider, self.root = memory, provider, Path(root)
        self._now = now

    def _ledger(self):
        seen = set()
        for entry in self.memory.all(CATEGORY):
            try:
                seen.add(json.loads(entry.get("content") or "").get("problem_id"))
            except (TypeError, ValueError, AttributeError):
                continue
        return seen

    def problem(self):
        """The newest self_improvement note Nimit wrote that has not become a proposal yet: (id, text) or None."""
        seen = self._ledger()
        for entry in sorted(self.memory.all("self_improvement"), key=lambda e: e.get("timestamp", ""), reverse=True):
            text = (entry.get("content") or "").strip()
            pid = str(entry.get("id") or hashlib.sha1(text.encode("utf-8")).hexdigest()[:10])
            if text and pid not in seen:
                return pid, text[:2500]
        return None

    def _read(self, path):
        target = self.root / path
        return target.read_text(encoding="utf-8").replace("\r\n", "\n")[:MAX_SOURCE_CHARS] if target.exists() else ""

    def propose(self):
        """One proposal, or a reason there is none. {"stage", "proposal"?}. The proposal is returned, not applied."""
        found = self.problem()
        if not found:
            return {"stage": "no-open-problem"}
        pid, problem = found
        listing = "\n".join(f"- {p}" for p in ALLOWED_MODULES)
        try:
            pick = _json(str(self.provider.generate(
                "คุณคือนิมิต กำลังจะเขียนโค้ดแก้ปัญหาที่ตัวเองบันทึกไว้ เลือกโมดูลที่เกี่ยวข้องที่สุดจากรายการนี้เท่านั้น "
                "ถ้าไม่มีโมดูลไหนเกี่ยวข้อง ให้ตอบ null\n"
                f"ปัญหาที่บันทึกไว้:\n{problem}\n\nโมดูลที่แก้ได้:\n{listing}\n\n"
                'ตอบเป็น JSON อย่างเดียว: {"module": "brain/....py" หรือ null}') or ""))
            module = pick.get("module")
        except Exception as exc:
            return {"stage": "draft-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        if module not in ALLOWED_MODULES:
            self._record(pid, "not-code", "no allowed module concerns this problem")
            return {"stage": "not-a-code-problem"}
        test_path = "tests/test_" + Path(module).stem + ".py"
        prompt = (
            "You are Nimit, an AI that maintains its own Python modules. Fix the recorded problem with the SMALLEST safe change.\n"
            "Rules: Python 3.11, standard library plus what the file already imports, no new dependencies, no network calls added, "
            "never claim consciousness or feelings, never touch safety gates. Output exact search/replace edits: each `old` must "
            "appear EXACTLY ONCE in the file as given (copy it verbatim, with enough surrounding lines to be unique). "
            f"At most {MAX_EDITS} edits, at most ~{MAX_CHANGED_LINES} changed lines. You may add or extend tests in `{test_path}` "
            "(for a new test file give old=\"\"). Allowed paths: the module below, its test file, or one new brain/<name>.py. "
            "If no safe small change fixes it, answer {\"edits\": []}.\n\n"
            f"PROBLEM:\n{problem}\n\nFILE {module}:\n{self._read(module)}\n\n"
            f"CURRENT {test_path} (may be empty):\n{self._read(test_path)[:12000]}\n\n"
            'Answer JSON only: {"summary": "one sentence in English", "why": "why this fixes it", '
            '"edits": [{"path": "...", "old": "...", "new": "..."}]}')
        try:
            data = _json(str(self.provider.generate(prompt) or ""))
            edits = data.get("edits") or []
        except Exception as exc:
            return {"stage": "draft-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        if not edits:
            self._record(pid, "no-change", "the model saw no safe small change")
            return {"stage": "no-safe-change"}
        try:
            check_edits(edits, self.root)
        except ProposalError as exc:
            self._record(pid, "rejected", str(exc)[:200])
            return {"stage": "rejected", "error": str(exc)}
        proposal = {
            "id": f"{(self._now or datetime.now(timezone.utc)):%Y%m%d}-{pid}"[:40], "problem_id": pid,
            "summary": str(data.get("summary") or "")[:200], "why": str(data.get("why") or "")[:600],
            "module": module, "edits": edits,
        }
        self._record(pid, "proposed", proposal["summary"], proposal_id=proposal["id"], why=proposal["why"],
                     module=module, branch="nimit/proposal-" + proposal["id"])
        return {"stage": "proposed", "proposal": proposal}

    def _record(self, pid, status, note, **extra):
        self.memory.remember(category=CATEGORY, memory_type="action", source="code-proposals", importance=3,
                             content=json.dumps({"problem_id": pid, "status": status, "note": note, **extra}, ensure_ascii=False),
                             tags=["code-proposal", status])
