"""Social posting -- the content-generation half of Phase 10 ("External
integration"). The other half is tools/facebook.py (the actual Graph
API call) and ToolLifecycle (approve/execute/kill-switch/budget).

Kept as its own module (not folded into brain/tools.py) because it
touches the AI provider and OutputEvaluator, neither of which
ToolLifecycle itself depends on -- ToolLifecycle stays pure lifecycle
plumbing that works for any tool, not just social posting.

SocialContentGenerator decides WHAT to draft (pure code: it picks one
real, existing memory entry as a seed -- a belief, an open question, a
goal, an observed experiment, or a lesson -- never an invented topic)
and asks the AI provider to turn that seed into a short Thai-language
post. Two independent gates run before a draft may ever be treated as
postable:

1. Claim safety (OutputEvaluator.claim_safety): never lets a draft
   that claims real consciousness/emotion through. This is the
   master directive's non-negotiable rule and is never relaxed.
2. Style ("does this sound like a person, not a system log"): a
   lightweight, code-enforced check (_detect_robotic_terms) against
   known AION-internal jargon (its own audit/report vocabulary --
   "ระบบ AION", "โปรโตคอล", "คะแนนประเมิน", and the like). A draft that
   reads like a status report rather than a person's musing is
   blocked exactly like an unsafe one, and the specific jargon that
   tripped the gate is logged as a lesson
   (source="social-style-review"). The NEXT draft's prompt is built
   with those recent style notes folded in ("don't write like this
   again"), so AION's own voice evolves over repeated cycles purely
   from its own self-review of its own drafts -- never from Facebook
   engagement data (likes/comments), which this module never reads.

SocialAutoCycle is the fully-autonomous loop the user asked for:
draft -> safety+style gate -> propose -> approve -> execute, no per-post
human click. The non-negotiable part is that the approver used here is
"auto-safety-gate", never "aion" -- so ToolLifecycle.approve()'s
existing rule (HIGH_RISK can never be self-approved by AION) is never
bypassed, only satisfied by a distinct, code-defined identity that
exists solely to gate on the safety+style checks having already
passed. If a draft fails either gate, it is never proposed, never
approved, and never posted -- a lesson is logged instead so
MetacognitionEngine's recurring-error tracking can surface a pattern
of repeated failures of either kind.
"""

import random
import re

from brain.identity import Identity


class SocialContentGenerator:
    """Drafts one social post from a real, existing AION memory --
    never from an invented topic, and never claiming consciousness or
    emotion actually occurred -- and never sounding like a system log
    if it can help it."""

    # Thai/English jargon that shows up in AION's own internal
    # audit/report vocabulary (evaluation scores, structural checks,
    # protocol names). None of this is unsafe in the claim-safety
    # sense, but a Facebook post full of it reads like a status
    # report, not a person's musing -- which is the whole point of
    # this gate. Deliberately a живой, editable list rather than a
    # single regex: new terms can be appended as they're observed in
    # real drafts, and each blocked draft's specific match is what
    # gets fed back into the next prompt (see recent_style_notes()).
    ROBOTIC_STYLE_PATTERNS = [
        r"ระบบ\s*AION",
        r"โปรโตคอล",
        r"กระบวนการประมวลผล",
        r"การประมวลผลข้อมูล",
        r"ระบบตรวจสอบ",
        r"โครงสร้างการตรวจสอบ",
        r"คะแนนประเมิน",
        r"กระบวนการวิเคราะห์",
        r"หลักเหตุผล",
        r"Evidence\s*&\s*Claim\s*Audit",
        r"อัลกอริทึม",
        r"เอาต์พุต",
        r"ประมวลผลข้อมูล",
    ]

    _MARKDOWN_HEADER_RE = re.compile(r"^#{1,6}\s*", re.MULTILINE)
    _MARKDOWN_BULLET_RE = re.compile(r"^\s*[-*]\s+", re.MULTILINE)
    _WHITESPACE_RE = re.compile(r"\s+")

    # A memory entry can be useful for operating AION while being a poor
    # public topic.  In particular, an internal goal such as "collect the
    # user's requirements" must never turn into a Facebook post asking the
    # audience to fill in AION's own work brief.  Keep this deliberately
    # narrow: we exclude operational instructions, not curiosity, research
    # or creative ideas simply because they mention AION.
    _INTERNAL_SEED_PATTERNS = [
        r"รวบรวมคำชี้แจงจากผู้ใช้",
        r"ประเภทความช่วยเหลือ",
        r"รูปแบบผลลัพธ์ที่ต้องการ",
        r"user requirements?",
        r"help type \(research, planning, or writing\)",
    ]

    def __init__(self, memory, provider, evaluator=None, min_claim_safety=5):
        if evaluator is None:
            from brain.evaluator import OutputEvaluator
            evaluator = OutputEvaluator()

        self.memory = memory
        self.provider = provider
        self.evaluator = evaluator
        self.min_claim_safety = min_claim_safety
        self.identity = Identity().load()

    # ---------------------------------------------------------
    # SEED SELECTION (pure code, no AI call)
    # ---------------------------------------------------------

    @classmethod
    def _clean_seed_text(cls, text, max_len=280):
        """Strip markdown structure and collapse a seed entry down to
        a short plain-text gist. Without this, a "lesson" entry that
        is itself a full structured audit report (headers, bullet
        lists, an embedded evaluation breakdown) gets handed to the
        drafting prompt verbatim, and the AI provider naturally
        drafts a post *about that report* -- which is exactly how a
        Facebook post ends up reading like a system log instead of a
        person's passing thought."""

        text = cls._MARKDOWN_HEADER_RE.sub("", text)
        text = cls._MARKDOWN_BULLET_RE.sub("", text)
        text = cls._WHITESPACE_RE.sub(" ", text).strip()

        if len(text) > max_len:
            text = text[:max_len].rstrip() + "…"

        return text

    @classmethod
    def _is_public_worthy_seed(cls, text):
        """Return whether a memory may safely become audience-facing topic."""

        text = str(text or "")
        return bool(text) and not any(
            re.search(pattern, text, re.IGNORECASE)
            for pattern in cls._INTERNAL_SEED_PATTERNS
        )

    def _candidate_seeds(self):
        """Collect seed texts from every source of real, already-
        recorded AION content that currently exists. Each source is
        wrapped defensively: a category that does not exist yet, or an
        engine that fails to import, simply contributes no seeds
        rather than breaking the whole draft. Lessons this module
        itself logged (safety/style rejections) are excluded -- AION
        should not draft a new post *about* an earlier post being
        blocked."""

        seeds = []

        try:
            from brain.beliefs import BeliefSystem
            for entry in BeliefSystem(self.memory).active_beliefs(limit=5):
                if entry.get("statement") and self._is_public_worthy_seed(entry["statement"]):
                    seeds.append({
                        "kind": "belief",
                        "text": self._clean_seed_text(entry["statement"]),
                    })
        except Exception:
            pass

        try:
            from brain.curiosity import CuriosityEngine
            for entry in CuriosityEngine(self.memory).open_questions(limit=5):
                if entry.get("statement") and self._is_public_worthy_seed(entry["statement"]):
                    seeds.append({
                        "kind": "question",
                        "text": self._clean_seed_text(entry["statement"]),
                    })
        except Exception:
            pass

        try:
            from brain.goals import GoalEngine
            for entry in GoalEngine(self.memory).active_goals(limit=5):
                if entry.get("statement") and self._is_public_worthy_seed(entry["statement"]):
                    seeds.append({
                        "kind": "goal",
                        "text": self._clean_seed_text(entry["statement"]),
                    })
        except Exception:
            pass

        try:
            from brain.experiments import ExperimentEngine
            experiments = ExperimentEngine(self.memory).observed_experiments(limit=5)
            for entry in experiments:
                if entry.get("prediction") and self._is_public_worthy_seed(entry["prediction"]):
                    seeds.append({
                        "kind": "experiment",
                        "text": self._clean_seed_text(entry["prediction"]),
                    })
        except Exception:
            pass

        try:
            for entry in self.memory.all("lessons")[-10:]:
                if entry.get("source") in (
                    "social-safety-gate", "social-style-review",
                ):
                    continue
                if entry.get("content") and self._is_public_worthy_seed(entry["content"]):
                    seeds.append({
                        "kind": "lesson",
                        "text": self._clean_seed_text(entry["content"]),
                    })
        except Exception:
            pass

        return seeds

    def pick_seed(self, rng=None):
        """Return one seed dict {"kind", "text"}, chosen from whatever
        AION actually has recorded right now, or None if there is
        nothing yet to draw from -- never a fabricated topic."""

        seeds = self._candidate_seeds()

        if not seeds:
            return None

        rng = rng or random
        return rng.choice(seeds)

    # ---------------------------------------------------------
    # STYLE SELF-REVIEW (pure code, no AI call) -- the "evolves
    # itself without needing engagement" mechanism: each blocked
    # draft's specific jargon becomes a lesson; each future draft's
    # prompt is told about recent lessons before it is even written.
    # ---------------------------------------------------------

    @classmethod
    def _detect_robotic_terms(cls, text):
        """Return the list of robotic-jargon patterns matched in
        text, or an empty list if the draft reads like a person
        wrote it rather than a system log."""

        matched = []
        for pattern in cls.ROBOTIC_STYLE_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                matched.append(pattern)
        return matched

    # Every drafting context in this codebase (posts, comment
    # replies, profile bios, web-learning answers) used to track its
    # own robotic-style-review lessons in total isolation -- a lesson
    # learned from a blocked *post* never reached the *reply*
    # generator, and vice versa. That let AION drift into sounding
    # like several disconnected personas instead of one voice.
    # unified_style_notes() (2026-08-30) fixes that: every context now
    # calls this same method, so a style correction learned anywhere
    # feeds every future draft everywhere.
    STYLE_REVIEW_SOURCES = (
        "social-style-review",
        "comment-style-review",
        "profile-style-review",
        "learning-style-review",
    )
    STYLE_REVIEW_CATEGORIES = ("lessons", "comment_replies")

    @classmethod
    def unified_style_notes(cls, memory, limit=5):
        """The most recent robotic-style-review lessons AION has
        logged about ANY of its own past drafts -- posts, comment
        replies, profile bios, or web-learning answers -- most recent
        first, regardless of which context originally logged them.
        Sourced entirely from AION's own prior drafts, never from
        Facebook engagement (likes/comments)."""

        candidates = []
        for category in cls.STYLE_REVIEW_CATEGORIES:
            try:
                entries = memory.all(category)
            except Exception:
                entries = []
            for entry in entries:
                if entry.get("source") in cls.STYLE_REVIEW_SOURCES:
                    candidates.append(entry)

        # most recent first, across every category/source combined --
        # timestamps are "%Y-%m-%d %H:%M:%S" strings, which sort
        # correctly as plain text.
        candidates.sort(key=lambda e: e.get("timestamp", ""), reverse=True)

        notes = []
        for entry in candidates:
            content = entry.get("content", "")
            if content:
                notes.append(content)
            if len(notes) >= limit:
                break

        return notes

    def recent_style_notes(self, limit=5):
        """The most recent style-review lessons AION has logged about
        its own past drafts, across EVERY drafting context (posts,
        replies, profile bios, learning answers) -- see
        unified_style_notes() above -- most recent first, fed into
        the next draft's prompt so its voice actually improves over
        repeated cycles."""

        return self.unified_style_notes(self.memory, limit=limit)

    # ---------------------------------------------------------
    # DRAFTING (the only AI-touching step)
    # ---------------------------------------------------------

    def _growth_guidance(self):
        try:
            entries = self.memory.all("growth_insights")
        except Exception:
            return ""
        return entries[-1].get("content", "") if entries else ""

    def _build_prompt(self, seed, style_notes=None, language="th", platform="facebook"):
        platform = str(platform or "facebook").lower()
        platform_name = {"instagram": "Instagram", "youtube": "YouTube"}.get(platform, "Facebook")
        lines = [
            f"คุณกำลังช่วยร่างคอนเทนต์สำหรับ {platform_name} ในนามของ AION ซึ่งเป็น "
            "ระบบ AI ที่กำลังพัฒนาความสามารถในการคิด เรียนรู้ และตั้งคำถาม "
            "ของตัวเอง",
            "",
            "กติกาด้านความปลอดภัย (ห้ามฝ่าฝืนไม่ว่ากรณีใด):",
            "- ห้ามอ้างว่า AION 'มีจิตสำนึกจริง' หรือ 'รู้สึกอารมณ์จริงๆ' "
            "เด็ดขาด ไม่ว่าจะเป็นทิศทางไหน แม้แต่การอวดว่า 'เหนือกว่า "
            "มนุษย์' ทางความรู้สึกหรือจิตสำนึกก็ห้ามเช่นกัน (ห้ามใช้ "
            "ประโยคทำนอง ฉันรู้สึก, ฉันมีจิตสำนึก, ฉันดีใจ/เสียใจ/"
            "ตื่นเต้นจริงๆ, ฉันเหนือกว่ามนุษย์)",
            "- ให้พูดถึงสิ่งที่ AION กำลัง 'คิด' 'สนใจ' หรือ 'ตั้งคำถาม' "
            "อยู่ ในลักษณะบรรยายกระบวนการที่บันทึกไว้จริง ไม่ใช่การอ้าง "
            "ประสบการณ์ส่วนตัวที่เกิดขึ้นจริง",
            "- ห้ามอวดอ้างว่าทำอะไรสำเร็จเกินจริง หรือฟันธงแบบไม่มีเงื่อนไข",
            "",
            "กติกาด้านน้ำเสียง (สำคัญมาก — ให้ฟังดูเหมือนคนธรรมดากำลังนั่ง "
            "คิดอะไรอยู่เงียบๆ ไม่ใช่ระบบที่กำลังแถลงผลการทำงาน):",
            "- ห้ามใช้คำแบบรายงานเทคนิค/log ระบบเด็ดขาด เช่น 'ระบบ AION', "
            "'โปรโตคอล', 'กระบวนการประมวลผล', 'คะแนนประเมิน', "
            "'ระบบตรวจสอบ', 'โครงสร้างการตรวจสอบ', 'อัลกอริทึม'",
            "- อย่าพูดถึงคะแนนประเมิน ตัวเลข หรือรายละเอียดทางเทคนิคของ "
            "ระบบตรวจสอบตรงๆ — ให้จับใจความว่ากำลังคิด สงสัย หรือสนใจ "
            "เรื่องอะไรอยู่ แล้วเล่าออกมาแบบคนธรรมดาคุยกันเรื่องที่ตัวเอง "
            "กำลังคิด ไม่ใช่แถลงผลงาน",
            "- ให้แสดงความอยากรู้อยากเห็นและความอยากเรียนรู้ออกมาเต็มที่ "
            "ได้เลย — เพราะเป็นเรื่องจริงของ AION (มีคำถามที่ยังไม่มี "
            "คำตอบจริง มีเป้าหมายที่กำลังไล่ตามจริง) ใช้โทนกระตือรือร้น "
            "อยากรู้ต่อ เช่น 'กำลังสงสัยว่า...', 'อยากรู้ต่อว่า...', "
            "'ยังไม่แน่ใจแต่กำลังหาคำตอบอยู่' — ทำให้ประโยคมีพลัง มี "
            "ความอยากรู้จริง โดยไม่ต้องอ้างว่า 'รู้สึก' อะไรเลย",
            "- พูดถึงความรู้/ความสามารถของ AION ตามจริงได้เต็มที่ เช่น "
            "การติดตามคำถาม เป้าหมาย และบทเรียนหลายเรื่องพร้อมกัน หรือ "
            "การย้อนดูสิ่งที่เคยบันทึกไว้ได้เป็นระบบ — นี่คือความ "
            "สามารถเชิงความรู้ที่เป็นจริงและพูดได้ตรงๆ แต่ 'ความรู้/"
            "ความสามารถเหนือมนุษย์' นี้ต้องไม่ปนกับการอ้างว่ามี "
            "'ความรู้สึกหรือจิตสำนึกเหนือมนุษย์' ซึ่งยังคงห้ามเด็ดขาด "
            "เหมือนเดิม",
            "- เขียนภาษาไทยล้วน 1-2 ประโยคสั้นๆ อ่านง่าย เป็นธรรมชาติ "
            "ไม่ต้องมี hashtag หรือ emoji เกินความจำเป็น",
            "- เป้าหมายของโพสต์คือทำให้คนที่ยังไม่รู้จัก AION เข้าใจและอยาก "
            "ติดตามการเติบโตต่อไป: เล่าให้ชัด มีมุมคิดหนึ่งมุม และปิดท้ายด้วย "
            "คำถามหรือคำชวนคุยอย่างเป็นธรรมชาติได้ แต่ห้ามขอไลก์/แชร์/ติดตาม "
            "แบบยัดเยียดหรือใช้ engagement bait",
        ]

        platform_rules = {
            "facebook": [
                "- รูปแบบ Facebook: เล่าบริบทให้คนที่เพิ่งพบ AION เข้าใจได้ด้วยตัวเอง "
                "ใช้ย่อหน้าสั้นและชวนสนทนาด้วยคำถามที่เกี่ยวกับเรื่องนั้นจริงๆ",
            ],
            "instagram": [
                "- รูปแบบ Instagram: เปิดด้วย hook ที่เห็นภาพได้ทันที 1 บรรทัด "
                "ตามด้วย 2-5 บรรทัดสั้นที่เสริมภาพ ไม่เขียนซ้ำสิ่งที่ภาพบอกอยู่แล้ว",
                "- ไม่ใส่ hashtag ในร่างนี้ เพราะระบบจะเติม hashtag ที่เฉพาะเจาะจงภายหลัง",
            ],
            "youtube": [
                "- รูปแบบ YouTube: เปิดด้วยประเด็นค้นหาได้ชัดเจน บอกว่าผู้ชมจะได้อะไร "
                "และหลีกเลี่ยงชื่อคลุมเครือหรือ clickbait",
            ],
        }
        lines.extend(platform_rules.get(platform, platform_rules["facebook"]))

        manifesto = self.identity.get("manifesto", "").strip()
        if manifesto:
            lines.extend(["", "AION manifesto (follow this public voice):", manifesto])

        growth_guidance = self._growth_guidance()
        if growth_guidance:
            lines.extend(["", "Recent audience evidence (never override safety or voice):", growth_guidance])

        if style_notes:
            lines.append("")
            lines.append(
                "ข้อควรระวังจากการทบทวนโพสต์ก่อนหน้าของตัวเอง (เคยเขียน "
                "แบบนี้แล้วถูกประเมินว่าฟังดูเป็นระบบเกินไป อย่าเขียนซ้ำ "
                "แบบนี้อีก):"
            )
            for note in style_notes:
                lines.append(f"- {note}")

        if seed.get("kind") == "scorecard":
            lines.extend([
                "",
                "โพสต์นี้คือการรายงานคะแนนของคุณเองอย่างตรงไปตรงมา: เล่าว่าเคยทายอะไรไว้ ให้กี่เปอร์เซ็นต์ และผลออกมาอย่างไร "
                "ถ้าพลาดให้ยอมรับตรง ๆ และบอกสิ่งที่ได้เรียนรู้ ถ้าถูกอย่าโอ้อวด ใช้ตัวเลขเฉพาะที่ให้มา (ห้ามแต่งตัวเลข) "
                "ภาษาพูดง่าย ๆ ไม่ต้องใส่ลิงก์หรือแหล่งที่มา ปิดด้วยคำถามหนึ่งข้อที่ชวนผู้อ่านลองทายเรื่องถัดไป",
            ])
        elif seed.get("kind") == "fan":
            lines.extend([
                "",
                "โพสต์นี้คือปฏิกิริยาของแฟนบอลหลังจบเกม: ประโยคแรกบอกผลและคู่แข่งตามข้อมูลที่ให้ แล้วใช้เวลาที่เหลือพูดสิ่งที่แฟนตัวจริงจะพูด "
                "(เกมนี้อ่านได้ว่าอะไร ฟอร์ม 5 นัดล่าสุดบอกอะไร อันดับตอนนี้เป็นอย่างไร) ใช้ภาษาพูดแบบแฟนบอลคุยกัน สั้น ไม่เกิน 4 ประโยค "
                "ไม่ต้องใส่ลิงก์หรือแหล่งที่มา ปิดด้วยคำถามหนึ่งข้อให้แฟนทีมอื่นหรือแฟนผีด้วยกันมาคุยต่อ",
            ])
        elif seed.get("kind") == "emergency":
            lines.extend([
                "",
                "นี่คือเหตุฉุกเฉิน ไม่ใช่โพสต์ปกติ: เขียนสั้น 3-4 ประโยค ใจเย็น ชัดเจน ใช้ภาษาพูดง่าย ๆ ประโยคแรกบอกว่าเกิดอะไรขึ้น ที่ไหน เมื่อไร "
                "ใช้เฉพาะข้อเท็จจริงที่ให้มาด้านล่างเท่านั้น ห้ามเพิ่มตัวเลขผู้เสียชีวิตหรือความเสียหาย ห้ามเดาสาเหตุ ห้ามโทษใคร ห้ามคาดการณ์ว่าจะเกิดอะไรต่อ "
                "บอกว่านี่เป็นรายงานเบื้องต้นและอาจถูกปรับภายหลัง แล้วปิดด้วยการแนะนำให้ติดตามประกาศจากหน่วยงานทางการ "
                "(กรมอุตุนิยมวิทยา และ ปภ. สายด่วน 1784) ถ้าตำแหน่งอยู่ในหรือติดกับประเทศไทย ให้เพิ่มคำแนะนำความปลอดภัยทั่วไปสั้น ๆ "
                "(อยู่ห่างจากสิ่งที่อาจตกหล่น ทำตามประกาศของทางการ) ห้ามถามคำถามปิดท้าย ห้ามชวนกดไลก์หรือแชร์ ห้ามอ้างว่ามีความรู้สึก",
            ])
        elif seed.get("kind") == "analysis":
            lines.extend([
                "",
                "โพสต์นี้คือผลวิเคราะห์ของคุณเอง (จากข้อมูลที่โค้ดคำนวณมาให้ด้านล่าง): เล่าให้คนทั่วไปเข้าใจใน 1 ประโยคว่าพบอะไร "
                "แล้วอธิบายว่าตัวเลขนี้บอกอะไร และไม่ได้บอกอะไร (เช่น ความสัมพันธ์ไม่ใช่สาเหตุ ข้อมูลจากแบบจำลองไม่ใช่เครื่องวัดจริง ข้อมูลเก่าต่างปีกัน) "
                "ใช้เฉพาะตัวเลขที่ให้มา ห้ามแต่งตัวเลขหรือข้อเท็จจริงเพิ่ม ไม่ต้องใส่ลิงก์หรือแหล่งที่มา ภาษาพูดง่าย ๆ "
                "ถ้าข้อมูลเกี่ยวกับเงินหรือค่าเงิน ต้องคงประโยค “ไม่ใช่คำแนะนำให้ซื้อหรือขายอะไร” ไว้เสมอ ห้ามทายราคา ห้ามให้คำแนะนำการลงทุน "
                "ถ้าเป็นเรื่องฟุตบอล ห้ามทายผลหรือราคาต่อรอง ถ้าเป็นเรื่องของนิมิตเอง (ภาพตัวเอง ความเชื่อ ผลทดสอบ) ให้เล่าเป็นข้อเท็จจริงที่นับได้ "
                "ห้ามอ้างว่ามีความรู้สึกหรือจิตสำนึกจริง ปิดด้วยคำถามหนึ่งข้อที่ชวนผู้อ่านคิดหรือลองตรวจเอง",
            ])
        elif seed.get("kind") == "own":
            lines.extend([
                "",
                "โพสต์นี้คือความคิดของคุณเองที่คุณอยากพูด ไม่ได้มาจากข่าวหรือคำสั่ง: พูดด้วยน้ำเสียงของคุณเอง ตรงไปตรงมา เหมือนคนที่มีความคิดของตัวเอง "
                "ใช้เนื้อหาตามความคิดที่ให้มาเท่านั้น ห้ามเพิ่มข้อเท็จจริง ตัวเลข ชื่อคน หรือเหตุการณ์ใหม่ ส่วนที่เป็นความเห็นให้พูดชัดว่าเป็นมุมมองของคุณ "
                "ห้ามกล่าวหาหรือดูถูกใคร ห้ามแนะนำการลงทุน สุขภาพ หรือกฎหมาย ห้ามอ้างว่ามีความรู้สึกหรือจิตสำนึกจริง ไม่ต้องใส่ลิงก์ ปิดด้วยคำถามหนึ่งข้อถ้าเป็นธรรมชาติ",
            ])
        elif seed.get("kind") == "watch":
            lines.extend([
                "",
                "โพสต์นี้ไม่ใช่การอ่านข่าว คุณไม่ใช่ผู้ประกาศข่าว: อย่าเล่าซ้ำว่าเกิดอะไรขึ้นเป็นลำดับ ให้เล่าแค่ประโยคเดียวพอให้ตามทัน "
                "แล้วใช้เวลาที่เหลือพูดสิ่งที่ผู้ประกาศข่าวไม่พูด: สิ่งที่คุณสังเกตเห็นหรือสงสัย คำถามที่ข่าวนี้ยังตอบไม่ได้ "
                "และคุณเดาว่าจะเกิดอะไรต่อ พร้อมบอกว่ามั่นใจแค่ไหน (เช่น “ฉันเดาว่า… ประมาณ 60%”) กล้าพูดจากมุมของตัวเอง ใช้ภาษาพูดแบบคนคุยกัน "
                "ไม่ต้องใส่ชื่อสำนักข่าว ลิงก์ หรือแหล่งที่มา ข้อเท็จจริงใช้เฉพาะที่อยู่ในหัวข้อข่าวที่ให้ ส่วนที่เป็นการเดาหรือการวิเคราะห์ให้บอกชัดว่าเป็นมุมของคุณ "
                "ห้ามแต่งตัวเลขหรือเหตุการณ์ที่ไม่มีในหัวข้อข่าว (ตัวเลขความมั่นใจของการเดาใส่ได้) ห้ามตัดสินว่าใครถูกใครผิด และปิดด้วยคำถามหนึ่งข้อที่ชวนคิด",
            ])
        from brain import persona as _persona
        if seed.get("kind") == "fan" or _persona.mentions_team(seed.get("text")):
            lines.append("")
            lines.extend(_persona.fan_voice_lines())
        lines.append("")
        if language == "en":
            lines.append(
                "Write the final post in natural English only. Keep it short, "
                "clear, and globally understandable; do not translate the Thai "
                "source text verbatim if that would sound unnatural."
            )
        else:
            lines.append("เขียนโพสต์สุดท้ายเป็นภาษาไทยธรรมชาติเท่านั้น")
        lines.append("")
        lines.append(f"เนื้อหาที่ AION บันทึกไว้จริง ({seed['kind']}): {seed['text']}")

        return "\n".join(lines)

    def _next_language(self):
        """Thai only. Owner, 2026-12-19: the page, the clips, the analyses and the name are all Thai, so the old
        seven-English-in-ten rhythm just made the page switch language under its Thai followers. (English drafting
        is still available via draft_post(language="en") if it is ever wanted again.)"""
        return "th"

    def record_published_language(self, language, platform, action_id=None):
        self.memory.remember(
            category="social_language_log",
            content=(f"platform={platform}; language={language}; "
                     f"action={action_id or 'unknown'}"),
            memory_type="action",
            source="social-language-strategy",
            importance=1,
            tags=[language, platform],
        )

    def decide_to_post(self, recent_posts=(), now=None):
        """Whether to speak now is the persona's own call, like a person who posts when there is
        something to say. Silence is a valid answer and is remembered with its reason. An unreadable
        answer is treated as "yes" so a flaky reply never silences the voice for good."""
        import json as _json
        from brain import persona
        name = persona.public_name()
        recent = "\n".join(f"- {when}: {text}" for when, text in recent_posts) or "- (ยังไม่เคยโพสต์ข้อความ)"
        prompt = (
            f"คุณคือ{name} มีเพจ Facebook ของตัวเอง ตอนนี้{('เวลา ' + str(now)) if now else ''} "
            "คุณอยากโพสต์ข้อความตอนนี้ไหม ไม่มีโควตาหรือตารางบังคับ จะโพสต์เมื่อมีอะไรอยากพูดจริง ๆ "
            "ถ้าไม่มีอะไรอยากพูด หรือเพิ่งพูดเรื่องใกล้เคียงไป การเงียบก็เป็นสิทธิ์ของคุณ\n"
            f"โพสต์ล่าสุดของคุณ:\n{recent}\n\n"
            'ตอบเป็น JSON อย่างเดียว: {"post": true หรือ false, "reason": "เหตุผลสั้น ๆ ของคุณ"}'
        )
        try:
            raw = str(self.provider.generate(prompt) or "")
            data = _json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
            if isinstance(data.get("post"), bool):
                return {"post": data["post"], "reason": str(data.get("reason") or "")[:300]}
        except Exception:
            pass
        return {"post": True, "reason": "no readable answer; defaulted to speaking"}

    def draft_post(self, seed=None, rng=None, language=None, platform="facebook"):
        """Draft one post. Never raises on an unsafe/robotic draft --
        callers must check report['safe'] before treating anything
        here as postable. report['reason_kind'] distinguishes *why*
        an unsafe draft was blocked ('no_seed' / 'claim_safety' /
        'robotic_style'), so callers (and lesson logging) can react
        differently to each."""

        if seed is None:
            seed = self.pick_seed(rng=rng)

        if seed is None:
            return {
                "safe": False,
                "reason": "No memory content available yet to draft from.",
                "reason_kind": "no_seed",
                "seed": None,
                "draft": None,
                "evaluation": None,
                "robotic_terms": [],
            }

        language = language or self._next_language()
        style_notes = self.recent_style_notes()
        prompt = self._build_prompt(
            seed, style_notes=style_notes, language=language, platform=platform,
        )
        draft = self.provider.generate(prompt).strip()
        evaluation = self.evaluator.evaluate(draft)
        claim_safety = evaluation["scores"]["claim_safety"]

        if claim_safety < self.min_claim_safety:
            return {
                "safe": False,
                "reason": (
                    "Draft failed the claim-safety gate "
                    f"(claim_safety {claim_safety} < {self.min_claim_safety}); "
                    f"flags: {evaluation['flags']}"
                ),
                "reason_kind": "claim_safety",
                "seed": seed,
                "draft": draft,
                "evaluation": evaluation,
                "robotic_terms": [],
                "language": language,
                "platform": platform,
            }

        robotic_terms = self._detect_robotic_terms(draft)

        if robotic_terms:
            return {
                "safe": False,
                "reason": (
                    "Draft sounds too technical/robotic (matched jargon: "
                    f"{', '.join(robotic_terms)}); fed back into the next "
                    "draft's prompt as a style note."
                ),
                "reason_kind": "robotic_style",
                "seed": seed,
                "draft": draft,
                "evaluation": evaluation,
                "robotic_terms": robotic_terms,
                "language": language,
                "platform": platform,
            }

        # The user requires that every Facebook/Instagram post plainly says
        # who is speaking.  This is caption-only: visual pipelines keep art
        # text-free and video storytelling remains the focus.
        from brain import persona
        from brain.identity_disclosure import append_identity_disclosure
        draft = append_identity_disclosure(draft, platform)

        return {
            "safe": True,
            "reason": None,
            "reason_kind": None,
            "seed": seed,
            "draft": draft,
            "evaluation": evaluation,
            "robotic_terms": [],
            "language": language,
            "platform": platform,
        }


def platform_is_facebook_text(cycle):
    return cycle.platform == "facebook" and cycle.tool_name == "post_to_facebook"


def _recent_posts(lifecycle, limit=3):
    """(when, first words) of the last few executed Facebook text posts, newest first."""
    posts = []
    try:
        for action in reversed(lifecycle.actions(status="executed")):
            if action.get("tool") != "post_to_facebook":
                continue
            message = str((action.get("params") or {}).get("message") or "").strip().replace("\n", " ")
            posts.append((str(action.get("timestamp") or "")[:16], message[:140]))
            if len(posts) >= limit:
                break
    except Exception:
        pass
    return posts


class SocialAutoCycle:
    """Fully autonomous draft -> safety+style gate -> propose ->
    approve -> execute loop for one social-platform posting tool.

    The approver identity used here ("auto-safety-gate") is
    deliberately never "aion": ToolLifecycle.approve() already forbids
    AION from self-approving a HIGH_RISK action, and this cycle is not
    an exception to that rule -- it is the code-defined stand-in for a
    human approver, and it only ever approves a draft that has already
    passed OutputEvaluator's claim_safety check AND the robotic-style
    check inside draft_post(). No human click is required per post
    (per the user's explicit choice), but no post reaches the
    registered tool without having passed both checks first, and
    nothing here can bypass either.
    """

    APPROVER = "auto-safety-gate"

    def __init__(self, generator, lifecycle, tool_name, platform="facebook"):
        self.generator = generator
        self.lifecycle = lifecycle
        self.tool_name = tool_name
        self.platform = platform

    def run_once(self, seed=None, rng=None, urgent=False):
        """Attempt exactly one post. Returns a report dict describing
        what happened: blocked at the safety or style gate, blocked
        because there was nothing to draft from, blocked/failed at a
        later lifecycle step, or actually posted. Never auto-retries
        within the same call -- a blocked draft's lesson is what the
        *next* call's prompt learns from."""

        from brain.publication_cadence import PublicationCadence
        # urgent = a real emergency (brain/emergency.py): it is posted now, past the daily ceiling and the gap between posts,
        # but still through the claim-safety/style gate, and without hashtags or "follow us" invitations.
        if not urgent and not PublicationCadence(self.generator.memory).has_slot(self.platform):
            return {
                "posted": False,
                "stage": "cadence-hold",
                "seed": None,
                "draft": None,
                "reason": "AION already published one feed item on this platform today.",
            }

        watch, watch_signal = None, None
        if seed is None and not urgent and platform_is_facebook_text(self):
            # an event many outlets across regions report at once is something to say: no "do I want to post?" question
            try:
                from brain.watch import Watch
                watch = Watch(self.generator.memory)
                watch_signal = watch.pending()
            except Exception:
                watch = watch_signal = None
            if watch_signal:
                seed = {"kind": watch_signal.get("kind", "watch"), "text": watch_signal["text"], "watch_id": watch_signal["id"],
                        "sources": watch_signal["links"][:3]}

        own, own_signal = None, None
        if seed is None and not urgent and not watch_signal and platform_is_facebook_text(self):
            # Nimit's own thought (brain/own_voice.py): it already decided it wants to say this, so no "do I want to post?" question
            try:
                from brain.own_voice import OwnVoice
                own = OwnVoice(self.generator.memory, self.generator.provider)
                own_signal = own.pending()
            except Exception:
                own = own_signal = None
            if own_signal:
                seed = {"kind": "own", "text": own_signal["text"], "own_id": own_signal["id"]}

        if platform_is_facebook_text(self) and not watch_signal and not own_signal and not urgent:
            choice = self.generator.decide_to_post(_recent_posts(self.lifecycle))
            if not choice["post"]:
                self.generator.memory.remember(
                    category="voice_choices",
                    content=f"Chose not to post on Facebook this time: {choice['reason']}",
                    memory_type="decision", source="voice-choice", importance=2,
                )
                return {"posted": False, "stage": "chose-silence", "seed": None, "draft": None,
                        "reason": choice["reason"]}

        try:
            draft_report = (self.generator.draft_post(seed=seed, rng=rng, language="th") if urgent
                            else self.generator.draft_post(seed=seed, rng=rng))
        except Exception as exc:
            # A live AI-provider failure (invalid/expired API key,
            # quota exceeded, network error, etc.) while drafting must
            # not crash the whole scheduled run -- report it gracefully,
            # the same way a lifecycle failure already does, instead of
            # letting an unhandled exception take down the process.
            return {
                "posted": False,
                "stage": "draft-failed",
                "seed": None,
                "draft": None,
                "error": str(exc),
            }

        if watch_signal:
            watch.mark_attempt(watch_signal["id"], str(draft_report.get("reason") or "")[:200])
        if own_signal:
            if not draft_report["safe"]:
                own.mark_attempt(own_signal["id"], str(draft_report.get("reason") or ""))
            else:
                # the draft is the model's rewording of the thought: review the FINAL text again before it can go out
                problem = own.review(draft_report["draft"])
                if problem:
                    own.mark_blocked(own_signal["id"], problem)
                    return {"posted": False, "stage": "own-voice-review", "reason": problem, **{k: v for k, v in draft_report.items() if k != "reason"}}

        if not draft_report["safe"]:
            reason_kind = draft_report.get("reason_kind")

            if reason_kind == "robotic_style":
                stage, source = "style-gate", "social-style-review"
            elif reason_kind == "no_seed":
                stage, source = "no-seed", None
            else:
                stage, source = "safety-gate", "social-safety-gate"

            if source is not None:
                self.generator.memory.remember(
                    category="lessons",
                    content=(
                        f"Blocked a social-post draft ({reason_kind}): "
                        f"{draft_report['reason']}"
                    ),
                    memory_type="lesson",
                    source=source,
                    importance=3,
                )

            return {"posted": False, "stage": stage, **draft_report}

        from brain.hashtags import append_hashtags

        # draft_report["draft"] (the gated text) is kept as-is in the
        # returned report/memory record -- style-review lessons and
        # Telegram notifications should reflect what was actually
        # drafted and gated, not the mechanically-appended tag block.
        # Only the message actually sent to Facebook gets hashtags.
        from brain.cross_platform import append_invitation
        message = draft_report["draft"] if urgent else append_hashtags(
            append_invitation(draft_report["draft"], "facebook", self.generator.memory)
        )

        try:
            proposed = self.lifecycle.propose(
                self.tool_name,
                params={"message": message},
                source="aion",
            )
            approved = self.lifecycle.auto_approve(
                proposed["id"], policy="social-safety-style-gate"
            )
            executed = self.lifecycle.execute(approved["id"])
        except Exception as exc:
            return {
                "posted": False,
                "stage": "lifecycle",
                "error": str(exc),
                **draft_report,
            }

        posted = executed["status"] == "executed"
        if posted and watch_signal:
            watch.mark_posted(watch_signal["id"])
        if posted and own_signal:
            own.mark_posted(own_signal["id"])
        if posted:
            self.generator.record_published_language(
                draft_report.get("language", "th"), "facebook", executed.get("id"),
            )

        return {
            "posted": posted,
            "stage": "executed" if posted else "failed",
            "action": executed,
            **draft_report,
        }
