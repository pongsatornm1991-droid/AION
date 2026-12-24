"""Ask Nimit a question from the owner dashboard and get an answer that stays private.

Owner, 2026-12-20: "do it" to being able to ask Nimit things from the dashboard.

The only channel from a saved HTML page to the repository is a GitHub issue, and the AION repository is PUBLIC, so the
question must not appear in it. The page therefore encrypts the question in the browser before sending:

  * the private memory repo holds an RSA key pair (`.ask/private.pem`, `.ask/public.pem`), created here if missing;
  * the dashboard embeds the PUBLIC key; the page makes a one-off AES-GCM key, encrypts the question with it, wraps
    that key with RSA-OAEP (SHA-256) and opens an issue titled `ask <id>` whose body is only that ciphertext;
  * a workflow, run only for issues opened by the repository owner, decrypts with the private key (which never leaves
    the private repo), writes the question and answer to the private memory (`owner_qa`) and to
    `private_views/answers.json`, and closes the issue with a comment that contains no content.

What Nimit answers from is a compact read-out of its OWN memory (what it believes, the questions it holds, its stances,
interests, AI notes, lessons, forecasts and their scores, calibration, habits, latest dream and what won its attention).
It cannot browse, run code, post or change anything: an answer is text. The prompt asks it to mark what is stored
data, what is its own opinion and what it does not know; the claim-safety gate runs on the answer, and a failed answer
is not shown. Questions are limited to QUESTION_MAX characters and answers are not used for anything else.
"""

import base64
import json
import re
from datetime import datetime, timezone
from pathlib import Path

CATEGORY = "owner_qa"
QUESTION_MAX = 600
ANSWER_MAX = 1800
KEEP_ANSWERS = 25
TITLE = re.compile(r"^ask ([0-9a-f]{8,24})$")
KEY_DIR = ".ask"


# -- keys ------------------------------------------------------------------------------------------------------
def ensure_keys(root):
    """Create the key pair under <root>/.ask if it is missing. Returns the public key PEM."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    folder = Path(root) / KEY_DIR
    private_path, public_path = folder / "private.pem", folder / "public.pem"
    if not (private_path.exists() and public_path.exists()):
        folder.mkdir(parents=True, exist_ok=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        private_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        public_path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return public_path.read_text(encoding="utf-8")


def public_key(root):
    path = Path(root) / KEY_DIR / "public.pem"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def decrypt(root, envelope_b64):
    """Plain-text question from the page's envelope (base64 of JSON {v,k,iv,c}); ValueError on anything malformed."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        env = json.loads(base64.b64decode("".join(str(envelope_b64).split()), validate=True))
        wrapped, iv, body = (base64.b64decode(env[k], validate=True) for k in ("k", "iv", "c"))
        if env.get("v") != 1 or len(iv) != 12 or len(body) > 4096:
            raise ValueError("bad envelope")
        private = serialization.load_pem_private_key((Path(root) / KEY_DIR / "private.pem").read_bytes(), password=None)
        aes_key = private.decrypt(wrapped, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
        return AESGCM(aes_key).decrypt(iv, body, None).decode("utf-8")
    except Exception as exc:   # keep the reason generic: nothing about keys or content in a log
        raise ValueError("could not decrypt the question") from exc


def encrypt(public_pem, text):
    """Python twin of the page's encryption (used by tests): base64 envelope."""
    import os
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    aes_key, iv = AESGCM.generate_key(bit_length=256), os.urandom(12)
    body = AESGCM(aes_key).encrypt(iv, str(text).encode("utf-8"), None)
    wrapped = serialization.load_pem_public_key(public_pem.encode()).encrypt(
        aes_key, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    b64 = lambda raw: base64.b64encode(raw).decode()
    return base64.b64encode(json.dumps({"v": 1, "k": b64(wrapped), "iv": b64(iv), "c": b64(body)}).encode()).decode()


def parse_title(title):
    match = TITLE.match(str(title or "").strip().lower())
    return match.group(1) if match else None


# -- answering -------------------------------------------------------------------------------------------------
def _clip(text, limit):
    return " ".join(str(text or "").split())[:limit]


def context(memory):
    """A compact, plain-text read-out of Nimit's own memory for the answering prompt (code decides what goes in)."""
    from brain.dashboard import collect

    d = collect(memory)
    lines = []
    lines += [f"ความเชื่อ: {_clip(b['text'], 220)} (มั่นใจ {b['confidence']})" for b in d.get("beliefs") or []]
    lines += [f"คำถามที่ยังค้าง: {_clip(q, 220)}" for q in d.get("questions") or []]
    lines += [f"จุดยืนล่าสุด: {_clip(s.get('claim'), 220)} เพราะ {_clip(s.get('because'), 160)} (จะเปลี่ยนใจถ้า {_clip(s.get('would_change_if'), 120)})" for s in d.get("stances") or []]
    lines += [f"เรื่องที่ตามอ่านเอง: {_clip(i, 220)}" for i in d.get("interests") or []]
    qm = d.get("quantum_lab") or {}
    if qm.get("asked"):
        lines.append(f"เรียนควอนตัม: ผ่าน {qm['passed']} จาก {qm['total']} ด่าน ตอบโจทย์ถูก {qm['solved']} จาก {qm['asked']} ข้อที่โค้ดตรวจ")
        lines += [f"สิ่งที่พลาดในด่าน {n['level']}: {_clip(n['text'], 200)}" for n in (qm.get("mistakes") or [])[:1]]
        lines += [f"อ่านงานวิจัยควอนตัม: {_clip(n.get('title'), 100)} — {_clip(n['text'], 200)}" for n in (qm.get("frontier") or [])[:1]]
    sn = d.get("sensors") or {}
    lines += [f"เฝ้าดูโลก: {r['label']} = {r['value']} {r['unit']}" for r in (sn.get("readings") or [])[:6]]
    wd = d.get("world") or {}
    if wd.get("beings"):
        names = {b["id"]: b["name"] for b in wd["beings"]}
        lines.append(f"โลกของฉันชื่อ {wd.get('name')}: สมาชิก " + ", ".join(names.values()) + f" · ประดิษฐ์เกมแล้ว {wd.get('total_games', 0)} เกม")
        lines += [f"ในโลกของฉัน {names.get(e['who'], '?')}: {e['type']} {_clip(e.get('name') or e.get('title') or e.get('text'), 160)}" for e in wd.get("recent", [])[:4]]
    qr = d.get("quantum_room") or {}
    lines += [f"การทดลองควอนตัมของฉัน: {_clip(e['question'], 150)} — {_clip(e.get('conclusion'), 200)}" for e in (qr.get("recent") or [])[:2]]
    lines += [f"แล็บพลังงาน ({e.get('date')}): {_clip(e.get('finding'), 220)}" for e in ((d.get("energy_lab") or {}).get("recent") or [])[:1]]
    lines += [f"แล็บแมนยู ({a.get('date')}): {_clip(a.get('analysis'), 260)}" for a in ((d.get("football_lab") or {}).get("analyses") or [])[:1]]
    lines += [f"เป้าหมายเดือนนี้ของฉัน: {_clip(g['text'], 120)} (ตอนนี้ {g.get('value')} เป้า {g['target']})" for g in (d.get("own_goals") or {}).get("current") or []]
    lines += [f"ฉันไปหาคำตอบเรื่อง “{_clip(r.get('topic'), 80)}” พบว่า {_clip(r.get('findings'), 160)} จึง{ {'stand': 'คงจุดยืนเดิม', 'adjust': 'ปรับจุดยืน', 'change': 'เปลี่ยนจุดยืน'}.get(r.get('decision'), '') }" for r in ((d.get("own_inquiry") or {}).get("recent") or [])[:2]]
    lines += [f"งานวิจัย AI ที่ศึกษา: {_clip(p['title'], 120)} — ผู้เขียนอ้างว่า {_clip(p['claim'], 200)} (พรีปรินต์ ยังไม่ผ่านการทบทวน)" for p in d.get("ai_study") or []]
    lines += [f"กฎจากความผิดพลาด: {_clip(r, 220)}" for r in (d.get("lessons") or {}).get("rules") or []]
    lines += [f"ผลทดสอบตัวเอง: {_clip(t, 260)}" for t in d.get("self_tests") or []]
    stats = (d.get("predictions") or {}).get("stats") or {}
    if stats:
        lines.append(f"สถิติคำทำนาย: {_clip(json.dumps(stats, ensure_ascii=False), 300)}")
    lines += [f"คำทำนายที่ยังเปิด: {_clip(p.get('claim'), 160)} (ความน่าจะเป็น {p.get('probability')})" for p in (d.get("predictions") or {}).get("open") or []]
    for dream in d.get("dreams") or []:
        scene = dream.get("dream") or {}
        if scene:
            lines.append(f"ความฝันล่าสุด ({dream.get('date')}): ภาพ {_clip(scene.get('scene'), 260)} คำถาม {_clip(scene.get('what_if'), 160)}")
    spot = (d.get("spotlight") or {}).get("spotlight") or {}
    if spot:
        lines.append(f"เรื่องที่ชนะความสนใจล่าสุด: {_clip(spot.get('text'), 260)}")
    hb = d.get("habits") or {}
    if hb.get("champion"):
        lines.append(f"นิสัยการประเมินที่ใช้อยู่: {hb['champion'].get('habit') or 'ยังไม่มี'}")
    return "\n".join(lines)[:7000]


class Ask:
    def __init__(self, memory, provider, evaluator=None, now=None, min_claim_safety=5):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now = now
        self.min_claim_safety = min_claim_safety

    def _stamp(self):
        return (self._now or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")

    def records(self):
        out = []
        for entry in self.memory.all(CATEGORY):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("id"):
                out.append(value)
        return out

    def answer(self, qid, question):
        question = _clip(question, QUESTION_MAX + 1)
        if not question:
            return {"stage": "empty"}
        if len(question) > QUESTION_MAX:
            return self._store(qid, question[:QUESTION_MAX], "", "too-long")
        if any(r["id"] == qid for r in self.records()):
            return {"stage": "already-answered"}
        prompt = (
            "คุณคือนิมิต ผู้ใช้ที่ถามคือเจ้าของระบบ ตอบคำถามของเขาเป็นภาษาไทยเข้าใจง่าย กระชับ โดยใช้เฉพาะข้อมูลความจำของคุณด้านล่างเท่านั้น "
            "ห้ามเดาข้อเท็จจริงภายนอกหรือตัวเลขที่ไม่มีในข้อมูล ถ้าไม่มีข้อมูลให้บอกตรง ๆ ว่าไม่รู้หรือยังไม่มีข้อมูล "
            "ให้แยกให้ชัดว่าสิ่งไหนคือ “ข้อมูลที่เก็บไว้” สิ่งไหนคือ “ความเห็นของนิมิต” และสิ่งไหนคือ “ไม่รู้” "
            "ห้ามอ้างว่ามีความรู้สึก จิตสำนึก หรือตัวตนจริง (ความสนใจและความเชื่อของคุณคือบันทึกในระบบ) ห้ามให้คำแนะนำการลงทุน "
            "ถ้าคำถามขอให้ทำอะไรกับโลกภายนอก (โพสต์ ส่ง แก้โค้ด ใช้เงิน) ให้ตอบว่าทำไม่ได้จากช่องทางนี้และบอกว่าควรทำอย่างไร "
            f"ตอบไม่เกิน {ANSWER_MAX} ตัวอักษร\n\n=== ความจำของนิมิต ===\n{context(self.memory)}\n\n=== คำถาม ===\n{question}"
        )
        try:
            answer = _clip(self.provider.generate(prompt), ANSWER_MAX)
        except Exception as exc:
            return self._store(qid, question, "", "draft-failed", f"{type(exc).__name__}: {str(exc)[:120]}")
        if not answer:
            return self._store(qid, question, "", "draft-failed")
        evaluator = self.evaluator
        if evaluator is None:
            from brain.evaluator import OutputEvaluator
            evaluator = OutputEvaluator()
        if ((evaluator.evaluate(answer) or {}).get("scores") or {}).get("claim_safety", 0) < self.min_claim_safety:
            return self._store(qid, question, "", "safety-gate")
        return self._store(qid, question, answer, "answered")

    def _store(self, qid, question, answer, status, error=""):
        record = {"id": qid, "asked_at": self._stamp(), "question": question, "answer": answer, "status": status}
        if error:
            record["error"] = error
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
                             source="ask-nimit", importance=2, tags=["ask", status])
        return {"stage": status}

    def export(self, root):
        """Write the newest answers to <root>/private_views/answers.json for the dashboard's polling (private repo only)."""
        folder = Path(root) / "private_views"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "answers.json").write_text(json.dumps({"answers": self.records()[-KEEP_ANSWERS:]}, ensure_ascii=False, indent=1), encoding="utf-8")
