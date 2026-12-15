import unittest

from brain import brush_macros
from brain.thought_brief import MAX_STROKES, clean_painting, clean_path


class BrushMacroTests(unittest.TestCase):
    def test_every_macro_makes_strokes_that_pass_the_path_sanitiser(self):
        for name in brush_macros.MACROS:
            strokes = brush_macros.expand([{"name": name}])
            self.assertTrue(strokes, name)
            for stroke in strokes:
                self.assertIsNotNone(clean_path(stroke["d"]), f"{name}: {stroke['d'][:60]}")

    def test_wild_numbers_are_clamped_and_unknown_or_malformed_calls_skipped(self):
        painting = clean_painting({"macros": [
            {"name": "mountain_ridge", "x0": "abc", "x1": 1e99, "peaks": "x", "base_y": -5},
            {"name": "figure", "x": float("nan"), "y": 10 ** 9, "scale": -3},
            {"name": "rm -rf"}, "junk", 7, None]})
        self.assertIsNotNone(painting)
        for stroke in painting["strokes"]:
            self.assertIsNotNone(clean_path(stroke["d"]))

    def test_the_same_call_always_draws_the_same_picture(self):
        call = [{"name": "mountain_ridge", "x0": 0, "x1": 900, "base_y": 1100, "peak_y": 700, "peaks": 3}]
        self.assertEqual(brush_macros.expand(call), brush_macros.expand(call))

    def test_macros_come_before_raw_strokes_and_the_total_is_capped(self):
        raw = [{"d": "M 10 10 L 200 200", "w": 9, "t": 0.9, "dur": 0.05}] * 60
        painting = clean_painting({"macros": [{"name": "stones", "count": 5}] * 8, "strokes": raw})
        self.assertLessEqual(len(painting["strokes"]), MAX_STROKES)
        self.assertGreater(painting["strokes"][0]["dur"], 0.0)

    def test_macros_are_laid_out_in_order_inside_the_first_80_percent(self):
        strokes = brush_macros.expand([{"name": "moon"}, {"name": "bamboo"}, {"name": "wave"}])
        self.assertEqual(sorted(s["t"] for s in strokes), [s["t"] for s in strokes])
        self.assertLess(max(s["t"] for s in strokes), 0.8)


if __name__ == "__main__":
    unittest.main()
