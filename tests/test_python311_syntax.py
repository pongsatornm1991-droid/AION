"""GitHub Actions runs Python 3.11; newer local Pythons accept f-strings that 3.11 rejects (this broke CI on 2026-12-22)."""

import pathlib
import sys
import tokenize
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FOLDERS = ("brain", "tools", "tests")


def fstring_problems(readline):
    """(line, why) for what only Python 3.12+ allows inside an f-string: a reused quote, a backslash or a comment in a {} field."""
    out, stack = [], []          # one [quote, brace depth] per open f-string
    for tok in tokenize.generate_tokens(readline):
        name = tokenize.tok_name[tok.type]
        if name in ("STRING", "FSTRING_START", "FSTRING_MIDDLE") and any(depth > 0 for _, depth in stack):
            enclosing = stack[:-1] if name == "FSTRING_MIDDLE" else stack
            if any(quote in tok.string for quote, depth in enclosing if depth > 0) or (name != "FSTRING_MIDDLE" and "\\" in tok.string):
                out.append((tok.start[0], "quote or backslash reused inside an f-string"))
        if name == "COMMENT" and stack and stack[-1][1] > 0:
            out.append((tok.start[0], "comment inside an f-string field"))
        if name == "FSTRING_START":
            stack.append([tok.string.lstrip("rRbBfF"), 0])
        elif name == "FSTRING_END":
            stack.pop()
        elif stack and name == "OP" and tok.string in "{}":
            stack[-1][1] += 1 if tok.string == "{" else -1
    return out


class Python311Tests(unittest.TestCase):
    def test_no_source_needs_a_newer_python_than_ci(self):
        found = []
        for path in [ROOT / "main.py"] + [p for folder in FOLDERS for p in (ROOT / folder).rglob("*.py")]:
            if sys.version_info < (3, 12):
                compile(path.read_bytes(), str(path), "exec")
                continue
            with tokenize.open(path) as handle:
                found += [f"{path.relative_to(ROOT)}:{line}: {why}" for line, why in fstring_problems(handle.readline)]
        self.assertEqual([], found)

    @unittest.skipIf(sys.version_info < (3, 12), "3.11 has no f-string tokens; compile() covers it")
    def test_the_check_catches_the_two_mistakes_that_broke_ci(self):
        import io
        for bad in ('x = f\'{a if b else f"{r[\'k\']}"}\'\n', 'x = f"{a or f"b {c}"}"\n'):
            self.assertTrue(fstring_problems(io.StringIO(bad).readline), bad)
        self.assertEqual([], fstring_problems(io.StringIO('x = f"{r[\'k\']} {f\'{y}\'}"\n').readline))


if __name__ == "__main__":
    unittest.main()
