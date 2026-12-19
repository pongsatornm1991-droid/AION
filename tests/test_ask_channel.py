import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from brain import ask_channel
from brain.ask_channel import QUESTION_MAX, Ask, context, decrypt, encrypt, ensure_keys, parse_title
from brain.dashboard import collect, render
from brain.memory import MemoryEngine


class Scripted:
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def generate(self, prompt):
        self.prompts.append(prompt)
        out = self.answers.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


class Evaluator:
    def __init__(self, score=5):
        self.score = score

    def evaluate(self, text):
        return {"scores": {"claim_safety": self.score}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)


class CryptoTests(Base):
    def test_round_trip_and_the_private_key_stays_in_the_memory_root(self):
        pem = ensure_keys(self.tmp)
        self.assertIn("BEGIN PUBLIC KEY", pem)
        self.assertTrue((Path(self.tmp) / ".ask" / "private.pem").exists())
        self.assertEqual("ทำไมถึงเลือกเรื่องนี้ ✓", decrypt(self.tmp, encrypt(pem, "ทำไมถึงเลือกเรื่องนี้ ✓")))

    def test_keys_are_created_once_and_reused(self):
        first = ensure_keys(self.tmp)
        self.assertEqual(first, ensure_keys(self.tmp))

    def test_the_envelope_does_not_contain_the_question(self):
        envelope = encrypt(ensure_keys(self.tmp), "secret question text")
        self.assertNotIn("secret", envelope)
        self.assertNotIn("question", envelope)

    def test_garbage_tampered_and_foreign_envelopes_are_refused_without_detail(self):
        pem = ensure_keys(self.tmp)
        other = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other, True)
        for bad in ("", "not base64!!", "e30=", encrypt(ensure_keys(other), "x"), encrypt(pem, "x")[:-6] + "AAAAAA"):
            with self.assertRaises(ValueError) as ctx:
                decrypt(self.tmp, bad)
            self.assertNotIn("private", str(ctx.exception).lower())

    def test_only_the_exact_ask_title_is_accepted(self):
        self.assertEqual("3fa9c2d1b07e", parse_title("ask 3fa9c2d1b07e"))
        for bad in ("ask", "ask 123", "ask 3fa9c2d1b07e extra", "approve pr 3", "ASKX 3fa9c2d1", "ask ../../etc", None):
            self.assertIsNone(parse_title(bad), bad)


class AnswerTests(Base):
    def ask(self, provider, score=5):
        return Ask(self.memory, provider, evaluator=Evaluator(score))

    def test_an_answer_is_stored_privately_and_exported_for_the_dashboard(self):
        out = self.ask(Scripted("ข้อมูลที่เก็บไว้: ไม่มี ความเห็น: ยังไม่แน่ใจ ไม่รู้: เรื่องนี้")).answer("aaaa1111", "นิมิตไม่แน่ใจเรื่องอะไร")
        self.assertEqual("answered", out["stage"])
        ask = self.ask(None)
        ask.export(self.tmp)
        data = json.loads((Path(self.tmp) / "private_views" / "answers.json").read_text(encoding="utf-8"))
        self.assertEqual(["aaaa1111"], [a["id"] for a in data["answers"]])
        self.assertEqual("นิมิตไม่แน่ใจเรื่องอะไร", data["answers"][0]["question"])

    def test_the_prompt_contains_memory_and_the_honesty_rules_and_the_question(self):
        provider = Scripted("ตอบ")
        self.ask(provider).answer("bbbb2222", "คำถามทดสอบ")
        prompt = provider.prompts[0]
        for needle in ("ข้อมูลที่เก็บไว้", "ความเห็นของนิมิต", "ไม่รู้", "ห้ามอ้างว่ามีความรู้สึก", "ห้ามให้คำแนะนำการลงทุน", "คำถามทดสอบ"):
            self.assertIn(needle, prompt)

    def test_the_same_question_id_is_not_answered_twice(self):
        self.ask(Scripted("ตอบ")).answer("cccc3333", "q")
        self.assertEqual("already-answered", self.ask(Scripted()).answer("cccc3333", "q")["stage"])
        self.assertEqual(1, len(Ask(self.memory, None).records()))

    def test_claim_safety_failure_is_stored_without_the_text(self):
        out = self.ask(Scripted("ฉันรู้สึกเจ็บปวดจริง ๆ"), score=2).answer("dddd4444", "q")
        self.assertEqual("safety-gate", out["stage"])
        self.assertEqual("", Ask(self.memory, None).records()[0]["answer"])

    def test_model_failure_empty_and_too_long_questions_are_handled(self):
        self.assertEqual("draft-failed", self.ask(Scripted(RuntimeError("boom"))).answer("eeee5555", "q")["stage"])
        self.assertEqual("empty", self.ask(Scripted()).answer("ffff6666", "   ")["stage"])
        self.assertEqual("too-long", self.ask(Scripted()).answer("abab7777", "ก" * (QUESTION_MAX + 50))["stage"])

    def test_context_never_contains_secrets_files_or_keys(self):
        ensure_keys(self.tmp)
        text = context(self.memory)
        self.assertNotIn("PRIVATE KEY", text)
        self.assertNotIn(".ask", text)


class WorkflowAndPageTests(Base):
    def page(self, pem=""):
        return render(collect(self.memory, repo="pongsatornm1991-droid/AION", clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))

    def test_the_page_embeds_the_public_key_only_and_the_ask_form(self):
        pem = ensure_keys(self.tmp)
        page = self.page()
        self.assertIn("ถามนิมิต", page)
        self.assertIn('id="asksend"', page)
        self.assertIn("BEGIN PUBLIC KEY", page.replace("\\n", "\n"))
        self.assertNotIn("PRIVATE KEY", page)

    def test_the_page_script_encrypts_before_posting_and_posts_only_the_ciphertext(self):
        from brain.graph_view import ASK_JS
        self.assertIn("RSA-OAEP", ASK_JS)
        self.assertIn("AES-GCM", ASK_JS)
        self.assertIn("title:'ask '+id,body:env", ASK_JS)
        self.assertNotIn("body:q", ASK_JS)
        self.assertNotIn("eval(", ASK_JS)

    def test_the_ask_workflow_is_owner_only_uses_env_not_interpolation_and_comments_no_content(self):
        text = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "nimit-ask.yml").read_text(encoding="utf-8")
        self.assertIn("github.event.issue.user.login == github.repository_owner", text)
        self.assertIn("TITLE: ${{ github.event.issue.title }}", text)
        self.assertIn("BODY: ${{ github.event.issue.body }}", text)
        run_lines = [l for l in text.splitlines() if "${{" in l and "github.event.issue" in l and "env" not in l and ":" in l and not l.strip().startswith(("TITLE", "BODY", "ISSUE", "if"))]
        self.assertEqual([], run_lines)
        self.assertNotIn("answer", text.split("--comment")[1].split("\n")[0].lower().replace("คำตอบอยู่", ""))

    def test_the_approvals_workflow_skips_ask_issues(self):
        text = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "nimit-approvals.yml").read_text(encoding="utf-8")
        self.assertIn("!startsWith(github.event.issue.title, 'ask ')", text)

    def test_the_ask_module_is_protected_from_nimits_own_code_lane(self):
        from brain.code_proposals import path_allowed
        self.assertFalse(path_allowed("brain/ask_channel.py", "."))


if __name__ == "__main__":
    unittest.main()
