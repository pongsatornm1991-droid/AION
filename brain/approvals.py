"""Approving or declining one of Nimit's code proposals from the dashboard.

Owner, 2026-12-19: "tell me through the brain dashboard, and let me approve there if Nimit asks". The dashboard is a
static page, so a button is a link that opens a pre-filled GitHub "new issue" form in this repository (title
`approve pr 12` / `decline pr 12`); the owner presses Submit. That click is the authentication: the workflow
(`nimit-approvals.yml`) acts ONLY on issues opened by the repository owner, never on anyone else's, and never reads
the issue body. Option ข is unchanged -- a person still decides -- but the decision no longer needs the PR page.

What an approval may do is narrow and checked by code here, not by the model:
  * the PR must be open, from a branch `nimit/proposal-*` in this same repository (not a fork);
  * every changed file must pass `code_proposals.path_allowed` (Nimit's own modules, new brain modules, tests; never the
    gates, publishers, workflows, core files or main.py);
  * the workflow then re-runs the whole deterministic suite on the merge result before merging.
Anything else is refused with a plain reason and left for a human to handle on GitHub.
"""

import json
import re
import subprocess
from urllib.parse import quote_plus

TITLE = re.compile(r"^(approve|decline) pr (\d{1,6})$")
BRANCH_PREFIX = "nimit/proposal-"


def parse(title):
    """("approve"|"decline", number) or None."""
    match = TITLE.match(str(title or "").strip().lower())
    return (match.group(1), int(match.group(2))) if match else None


def check(info, root="."):
    """(ok, reason) for the JSON of `gh pr view N --json state,headRefName,isCrossRepository,files`."""
    from brain.code_proposals import path_allowed

    if str(info.get("state", "")).upper() != "OPEN":
        return False, "PR นี้ไม่ได้เปิดอยู่แล้ว"
    if not str(info.get("headRefName", "")).startswith(BRANCH_PREFIX) or info.get("isCrossRepository"):
        return False, "PR นี้ไม่ใช่ข้อเสนอของนิมิต (ต้องมาจากสาขา nimit/proposal-* ในรีโปนี้) จึงไม่ดำเนินการให้"
    files = [f.get("path") for f in info.get("files") or [] if isinstance(f, dict)]
    if not files:
        return False, "ไม่พบรายการไฟล์ที่แก้ใน PR นี้"
    bad = [f for f in files if not path_allowed(f, root)]
    if bad:
        return False, "PR นี้แตะไฟล์นอกขอบเขตที่นิมิตแก้ได้: " + ", ".join(bad[:5])
    return True, "ผ่านการตรวจขอบเขตไฟล์"


def fetch_pr(number):
    out = subprocess.run(["gh", "pr", "view", str(int(number)), "--json", "state,headRefName,isCrossRepository,files"],
                         capture_output=True, text=True, timeout=60, check=True).stdout
    return json.loads(out)


def issue_link(repo, action, number):
    """A GitHub new-issue link, pre-filled, for the dashboard button."""
    title = quote_plus(f"{action} pr {int(number)}")
    body = quote_plus("กด Submit เพื่อยืนยัน (ระบบทำงานเฉพาะเมื่อ issue นี้เปิดโดยเจ้าของรีโป ไม่อ่านเนื้อหาในช่องนี้)")
    return f"https://github.com/{repo}/issues/new?title={title}&body={body}"
