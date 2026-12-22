import json
import math
import random
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from brain import quantum_lab as q
from brain.code_proposals import path_allowed
from brain.memory import MemoryEngine
from brain.quantum_lab import LEVELS, PROBLEMS, QuantumLab, correct, problems

T0 = datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc)


class Fixed:
    """A random source that always returns the chosen values, so a generator can be checked against textbook numbers."""

    def __init__(self, *choices, ints=()):
        self.choices, self.ints = list(choices), list(ints)

    def choice(self, seq):
        return self.choices.pop(0) if self.choices else seq[0]

    def randint(self, a, b):
        return self.ints.pop(0) if self.ints else a


class TextbookTests(unittest.TestCase):
    """The grader must be right: each formula is compared with a value known independently."""

    def test_particle_in_a_box_ground_state_of_1_nm_is_0_376_eV(self):
        self.assertAlmostEqual(0.376, q.p_box(Fixed(1.0, ints=[1]))[1], places=3)

    def test_de_broglie_wavelength_of_a_150_eV_electron_is_about_0_1_nm(self):
        self.assertAlmostEqual(0.1001, q.p_debroglie(Fixed(150))[1], places=4)

    def test_balmer_alpha_is_656_nm(self):
        self.assertAlmostEqual(656.11, q.p_hydrogen(Fixed(ints=[2, 1]))[1], places=1)

    def test_hbar_over_2m_dx_for_1_angstrom(self):
        self.assertAlmostEqual(578.8, q.p_uncertainty(Fixed(0.1))[1], delta=0.5)

    def test_tunnelling_exact_formula_and_the_thick_barrier_shortcut_really_differs(self):
        t = q.p_tunnel(Fixed(5.0, 0.2, 0.3))[1]                      # E = 1.5 eV, V0 = 5 eV, L = 0.2 nm (the case it got wrong)
        self.assertAlmostEqual(0.0706, t, places=4)
        kappa = math.sqrt(2 * q.ME * 3.5 * q.QE) / q.HBAR
        self.assertGreater(abs(math.exp(-2 * kappa * 0.2e-9) - t), 0.04)

    def test_maximal_chsh_violation_at_the_standard_angles(self):
        e = lambda a, b: -math.cos(math.radians(a - b))
        self.assertAlmostEqual(2 * math.sqrt(2), abs(e(0, 45) - e(0, 135) + e(90, 45) + e(90, 135)), places=6)
        self.assertAlmostEqual(q.p_chsh(Fixed(90, 45, 135))[1], e(0, 45) - e(0, 135) + e(90, 45) + e(90, 135), places=9)

    def test_bell_state_concurrence_is_one_and_product_state_zero(self):
        bell, product = Fixed(), Fixed()
        bell.randint = mock.Mock(side_effect=[3, 0, 0, 3])       # a zero is replaced by 1 by the generator
        product.randint = mock.Mock(side_effect=[1, 1, 1, 1])
        self.assertAlmostEqual(2 * abs(3 * 3 - 1) / (9 + 1 + 1 + 9), q.p_concurrence(bell)[1])
        self.assertAlmostEqual(0.0, q.p_concurrence(product)[1])

    def test_a_hadamard_gives_one_half_and_two_give_zero(self):
        state = q._apply([1, 0], q.GATES["H"], 0, 1)
        self.assertAlmostEqual(0.5, abs(state[1]) ** 2)
        self.assertAlmostEqual(0.0, abs(q._apply(state, q.GATES["H"], 0, 1)[1]) ** 2)

    def test_mach_zehnder_of_two_hadamard_like_rotations_and_a_phase(self):
        state = q._apply(q._apply(q._apply([1, 0], q.GATES["H"], 0, 1), q.phase(60), 0, 1), q.GATES["H"], 0, 1)
        self.assertAlmostEqual(math.cos(math.radians(30)) ** 2, abs(state[0]) ** 2)

    def test_cnot_makes_a_bell_state(self):
        st = q._cnot(q._apply([1, 0, 0, 0], q.GATES["H"], 0, 2), 0, 1, 2)
        self.assertEqual([0.5, 0.0, 0.0, 0.5], [round(abs(x) ** 2, 9) for x in st])

    def test_bec_critical_temperature_and_healing_length_orders_of_magnitude(self):
        tc = q.p_tc(Fixed(1))[1]                      # 1e19 m^-3 of Rb-87
        self.assertTrue(80 < tc < 90, tc)             # about 86 nK
        self.assertAlmostEqual(0.274, q.p_healing(Fixed(1, 100))[1], places=2)

    def test_bogoliubov_energy_is_above_the_free_particle_energy(self):
        answer = q.p_bogoliubov(Fixed(1, 100, 1))[1]
        free = (q.HBAR * 1e6) ** 2 / (2 * q.M_RB) / q.KB * 1e9
        self.assertGreater(answer, free)

    def test_purity_is_between_one_half_and_one_and_dephasing_tends_to_one_half(self):
        for p in (0.2, 0.6, 0.9):
            self.assertTrue(0.5 <= q.p_purity(Fixed(p))[1] <= 1.0)
        self.assertAlmostEqual(0.5, q.p_dephase(Fixed(1000, 4))[1], places=6)


class GeneratorTests(unittest.TestCase):
    def test_every_level_gives_six_finite_problems_that_change_with_the_seed(self):
        for i, (key, title, wiki, makers) in enumerate(LEVELS):
            ps = problems(i, "seed-a")
            self.assertEqual(PROBLEMS, len(ps), key)
            self.assertTrue(all(math.isfinite(p["a"]) and p["q"] for p in ps), key)
            self.assertEqual([p["q"] for p in ps], [p["q"] for p in problems(i, "seed-a")])
            self.assertNotEqual([p["q"] for p in ps], [p["q"] for p in problems(i, "seed-b")], key)

    def test_the_grader_tolerance(self):
        self.assertTrue(correct(0.501, 0.5) and correct("656.1", 656.11) and correct("1,234.5", 1234.0))
        self.assertFalse(correct(0.53, 0.5) or correct("abc", 1) or correct(None, 1) or correct(float("nan"), 1) or correct(float("inf"), 1))
        self.assertTrue(correct(0.0205, 0.0207))
        self.assertFalse(correct(0.0051, 0.0001))


class Scripted:
    def __init__(self, solve=True, wrong=0):
        self.solve, self.wrong, self.prompts, self.truth = solve, wrong, [], []

    def generate(self, prompt):
        self.prompts.append(prompt)
        if "สอบด่าน" in prompt and "ครั้งที่" in prompt:
            answers = [p["a"] for p in self.truth]
            for i in range(self.wrong):
                answers[i] = answers[i] + 100
            return json.dumps({"work": ["w"] * len(answers), "answers": answers})
        if "พลาดข้อเหล่านี้" in prompt:
            return json.dumps({"note": "ต้องใช้สูตรเต็มของการลอดอุโมงค์ ไม่ใช้สูตรประมาณกำแพงหนาเมื่อ κL ไม่มาก"}, ensure_ascii=False)
        if "บทคัดย่อ" in prompt and "พรีปรินต์" in prompt:
            return json.dumps({"explain": "งานนี้ศึกษาโพลารอนโบสแบบผลักกันในสองและสามมิติด้วยวิธีสนามเฉลี่ย ฉันเข้าใจจากด่านคอนเดนเซตว่าพลังงานของสิ่งเจือปนเปลี่ยนตามความหนาแน่นของแก๊สรอบข้าง",
                               "not_understood": "รายละเอียดของการประมาณ", "quotes": ["We study repulsive Bose polarons"]}, ensure_ascii=False)
        return json.dumps({"plain": "คิวบิตเป็นระบบสองสถานะที่อยู่ในสถานะผสมได้ และการวัดให้ผลเป็นความน่าจะเป็นตามกำลังสองของแอมพลิจูด", "formulas": "P = |c|^2", "wonder": "การวัดคืออะไร"}, ensure_ascii=False)


class Evaluator:
    def evaluate(self, text):
        return {"scores": {"claim_safety": 5}}


class LabBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)
        real = q.problems
        self.provider = Scripted()

        def spy(index, seed):
            self.provider.truth = real(index, seed)
            return self.provider.truth
        patcher = mock.patch.object(q, "problems", side_effect=spy)
        patcher.start()
        self.addCleanup(patcher.stop)

    def lab(self, days=0, provider=None, search=None):
        return QuantumLab(self.memory, provider or self.provider, evaluator=Evaluator(), now=T0 + timedelta(days=days), wiki=lambda title: "A qubit is a two-state system.",
                          search=search or (lambda queries: []))


class LearningTests(LabBase):
    def test_it_studies_once_then_passes_a_level_after_two_passed_exams(self):
        out = self.lab().run_once()
        self.assertEqual(["studied", "exam", "exam"], [o["stage"] for o in out])
        self.assertEqual(["qubit"], self.lab().passed_levels())
        self.assertEqual("gates", LEVELS[self.lab().current_level()][0])
        self.assertEqual(1, sum(1 for n in self.lab().notes() if n["kind"] == "study"))

    def test_a_failed_exam_writes_a_mistake_note_which_is_given_back_next_time(self):
        self.provider.wrong = 3
        out = self.lab().run_once()
        self.assertEqual("3/6", out[1]["score"])
        self.assertEqual([], self.lab().passed_levels())
        notes = [n for n in self.lab().notes() if n["kind"] == "mistake"]
        self.assertTrue(notes)
        exam_prompts = [p for p in self.provider.prompts if "ครั้งที่" in p]
        self.assertIn("บันทึกความผิดพลาด", exam_prompts[-1])
        self.assertEqual(3, len(self.lab().exams()[0]["wrong"]))

    def test_passing_needs_five_of_six(self):
        self.provider.wrong = 1
        self.assertTrue(self.lab().run_once()[1]["passed"])
        self.setUp()
        self.provider.wrong = 2
        self.assertFalse(self.lab().run_once()[1]["passed"])

    def test_the_exam_prompt_never_contains_the_answers(self):
        self.lab().run_once()
        for prompt in (p for p in self.provider.prompts if "ครั้งที่" in p):
            self.assertNotIn('"truth"', prompt)

    def test_an_incomplete_answer_list_is_not_graded(self):
        class Short(Scripted):
            def generate(self, prompt):
                if "ครั้งที่" in prompt:
                    return json.dumps({"answers": [1, 2]})
                return super().generate(prompt)
        out = self.lab(provider=Short()).run_once()
        self.assertIn("exam-incomplete", [o["stage"] for o in out])
        self.assertEqual([], self.lab().exams())

    def test_a_model_failure_is_reported_and_the_kill_switch_works(self):
        class Down:
            def generate(self, prompt):
                raise RuntimeError("down")
        self.assertEqual("quantum-failed", self.lab(provider=Down()).run_once()[-1]["stage"])
        with mock.patch("brain.quantum_lab.settings", return_value={"enabled": False}):
            self.assertEqual([{"stage": "disabled"}], self.lab().run_once())

    def test_frontier_reading_starts_after_six_levels_quotes_the_abstract_and_happens_once_a_day(self):
        paper = [{"source": "arXiv", "title": "Mean-field study of repulsive Bose polarons", "text": "We study repulsive Bose polarons in two and three dimensions.", "url": "u"}]
        for d in range(6):
            self.lab(days=d, search=lambda x: paper).run_once()
        frontier = [n for n in self.lab().notes() if n["kind"] == "frontier"]
        self.assertEqual(1, len(frontier))
        self.assertEqual(["We study repulsive Bose polarons"], frontier[0]["quotes"])
        self.assertIsNone(self.lab(days=5, search=lambda x: paper)._frontier())          # once a day
        self.assertEqual({"stage": "frontier-none"}, self.lab(days=6, search=lambda x: paper)._frontier())   # never the same paper twice

    def test_progress_counts_first_and_latest_scores(self):
        self.provider.wrong = 6
        self.lab().run_once()
        self.provider.wrong = 0
        self.lab(days=1).run_once()
        row = self.lab().progress()["levels"][0]
        self.assertEqual(("0/6", "6/6", True), (row["first"], row["last"], row["done"]))

    def test_the_module_is_protected(self):
        self.assertFalse(path_allowed("brain/quantum_lab.py", "."))


if __name__ == "__main__":
    unittest.main()
