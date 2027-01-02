"""Count the squares viewers typed under the last turn of the public match (brain/match.py).

    python tools/count_votes.py --out votes.json

Writes only {"clip": id, "votes": [[column, row, voices]]}. No name, id or comment text is stored or printed.
"""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain import match
from tools.render_game_clip import load_state
from tools.render_pending_brief import CLIPS


def _graph(base, object_id, fields, token):
    import requests
    response = requests.get(f"{base}/{object_id}/comments", params={"fields": fields, "limit": 200, "access_token": token}, timeout=30)
    payload = response.json()
    if response.status_code >= 400 or "error" in payload:
        raise RuntimeError(f"HTTP {response.status_code}")
    return payload.get("data") or []


def facebook_comments(video_id):
    """[(person, text)] under a reel, without the Page's own answers."""
    from tools.facebook import GRAPH_API_BASE
    own = os.getenv("FACEBOOK_PAGE_ID")
    rows = _graph(GRAPH_API_BASE, video_id, "id,message,from", os.environ["FACEBOOK_PAGE_ACCESS_TOKEN"])
    people = [(str((r.get("from") or {}).get("id") or r.get("id")), r.get("message")) for r in rows]
    return [(f"fb:{who}", text) for who, text in people if who != own]


def instagram_comments(media_id):
    from tools.instagram import GRAPH_API_BASE
    own = (os.getenv("INSTAGRAM_USERNAME") or "aion_i.robot").lower()
    rows = _graph(GRAPH_API_BASE, media_id, "id,text,username", os.environ["INSTAGRAM_ACCESS_TOKEN"])
    return [(f"ig:{r.get('username') or r.get('id')}", r.get("text")) for r in rows if str(r.get("username") or "").lower() != own]


def count(root=None, fetchers=None):
    root = Path(root or ROOT)
    current = load_state(root)["match"]
    if not current or current["status"] != "playing" or not current.get("last_clip"):
        return None
    try:
        record = json.loads((root / CLIPS / "published" / f"{current['last_clip']}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    fetchers = fetchers or {"facebook": facebook_comments, "instagram": instagram_comments}
    comments = []
    for platform, fetch in fetchers.items():
        object_id = ((record.get("platforms") or {}).get(platform) or {}).get("url")
        if not object_id:
            continue
        try:
            comments += fetch(object_id)
        except Exception as exc:                           # one platform's trouble must not lose the other's voices
            print(f"::warning title=votes::{platform} comments could not be read ({type(exc).__name__})")
    rules = current["rules"]
    return {"clip": current["last_clip"], "votes": match.tally(comments, rules["w"], rules["h"])}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    result = count() or {"clip": "", "votes": []}
    Path(args.out).write_text(json.dumps(result), encoding="utf-8")
    print(f"{sum(v[2] for v in result['votes'])} voice(s) on {len(result['votes'])} square(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
