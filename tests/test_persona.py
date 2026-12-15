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


if __name__ == "__main__":
    unittest.main()
