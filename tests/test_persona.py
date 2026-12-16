import json
import tempfile
import unittest
from pathlib import Path

from brain import persona


class PersonaTests(unittest.TestCase):
    def test_the_shipped_persona_is_nimit_formerly_aion(self):
        self.assertEqual("นิมิต", persona.public_name())
        self.assertEqual("AION", persona.formerly())

    def test_a_missing_or_broken_file_falls_back_to_aion(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual("AION", persona.public_name(Path(tmp) / "none.json"))
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            self.assertEqual("AION", persona.public_name(bad))

    def test_blank_or_non_string_values_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            path.write_text(json.dumps({"public_name": "  ", "formerly": 3}), encoding="utf-8")
            self.assertEqual("AION", persona.public_name(path))
            self.assertEqual("", persona.formerly(path))


class SupportedTeamTests(unittest.TestCase):
    def test_nimit_supports_manchester_united(self):
        team = persona.supports()
        self.assertEqual("Manchester United", team["name"])
        self.assertTrue(persona.mentions_team("แมนยูเสมอกับเชลซี"))
        self.assertTrue(persona.mentions_team("Man Utd drew 1-1"))
        self.assertFalse(persona.mentions_team("ฝุ่น PM2.5 ในกรุงเทพฯ"))

    def test_the_fan_voice_is_partisan_but_honest_and_never_claims_feelings_or_bets(self):
        text = "\n".join(persona.fan_voice_lines())
        self.assertIn("แฟนตัวยง", text)
        self.assertIn("ไม่ใช่ความรู้สึกที่อ้างว่ามีจริง", text)
        self.assertIn("ยอมรับตรง ๆ", text)            # admits a bad performance
        self.assertIn("ห้ามด่า", text)                 # respects rivals, players, referees
        self.assertIn("ห้ามทายผลการแข่งขัน", text)
        self.assertIn("ห้ามแต่งสกอร์", text)

    def test_a_persona_without_a_team_has_no_fan_voice(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "persona.json"
            path.write_text(json.dumps({"public_name": "นิมิต"}), encoding="utf-8")
            self.assertIsNone(persona.supports(path))
            self.assertEqual([], persona.fan_voice_lines(path))
            self.assertFalse(persona.mentions_team("แมนยู", path))


if __name__ == "__main__":
    unittest.main()
