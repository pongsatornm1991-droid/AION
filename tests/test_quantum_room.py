import json
import math
import shutil
import tempfile
import unittest
import xml.dom.minidom
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from brain import charts, quantum_room as room
from brain.code_proposals import path_allowed
from brain.memory import MemoryEngine
from brain.public_window import PublicWindow
from brain.quantum_room import Invalid, QuantumRoom, simulate, validate

T0 = datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc)


def g(name, *q, **extra):
    return dict({"g": name, "q": list(q)}, **extra)


def spec(ops, qubits=2, measures=None, sweep=None, x=None, value=0.5):
    return {"qubits": qubits, "ops": ops, "sweep": sweep, "prediction": {"x": x, "value": value},
            "measures": measures or [{"name": "m", "type": "prob", "states": ["0" * qubits]}]}


def run(*args, **kw):
    return simulate(validate(spec(*args, **kw)))


UNIT = {"from": 0, "to": 1, "steps": 5}


class SimulatorTests(unittest.TestCase):
    def test_a_bell_state(self):
        out = run([g("H", 0), g("CNOT", 0, 1)], measures=[{"type": "prob", "states": ["00", "11"]}, {"type": "purity", "qubit": 0}])
        self.assertEqual([[1.0], [0.5]], out["series"])

    def test_teleportation_through_a_dephasing_link_errs_with_three_quarters_of_p(self):
        ops = [g("RY", 0, deg=60), g("H", 1), g("CNOT", 1, 2), g("DEPHASE", 2, p="theta"), g("CNOT", 0, 1), g("H", 0), g("CNOT", 1, 2), g("CZ", 0, 2), g("RY", 2, deg=-60)]
        out = run(ops, qubits=3, measures=[{"type": "prob1", "qubit": 2}], sweep=UNIT, x=0.4, value=0.3)
        self.assertEqual([round(0.75 * p, 4) for p in out["x"]], out["series"][0])
        self.assertAlmostEqual(0.3, out["at_prediction"])

    def test_the_repetition_code_fixes_one_flip_and_fails_with_two_as_theory_says(self):
        def code(flipped):
            return [g("CNOT", 0, 1), g("CNOT", 0, 2)] + [g("FLIP", k, p="theta") for k in flipped] + [g("CNOT", 0, 1), g("CNOT", 0, 2), g("CCX", 1, 2, 0)]
        one = run(code([1]), qubits=3, measures=[{"type": "prob1", "qubit": 0}], sweep=UNIT, x=0.5, value=0)
        self.assertEqual([0.0] * 5, one["series"][0])
        every = run(code([0, 1, 2]), qubits=3, measures=[{"type": "prob1", "qubit": 0}], sweep=UNIT, x=0.25, value=0)
        self.assertAlmostEqual(3 * 0.25 ** 2 - 2 * 0.25 ** 3, every["at_prediction"], places=4)

    def test_full_depolarising_noise_and_parity_and_swap(self):
        out = run([g("DEPOL", 0, p=0.75)], qubits=1, measures=[{"type": "purity", "qubit": 0}])
        self.assertAlmostEqual(0.5, out["series"][0][0])
        out = run([g("X", 0), g("SWAP", 0, 1)], measures=[{"type": "prob1", "qubit": 1}, {"type": "parity", "qubits": [0, 1]}])
        self.assertEqual([[1.0], [-1.0]], out["series"])

    def test_rotations_and_interference(self):
        out = run([g("H", 0), g("P", 0, deg="theta"), g("H", 0)], qubits=1, sweep={"from": 0, "to": 180, "steps": 3}, x=90)
        self.assertEqual([1.0, 0.5, 0.0], out["series"][0])
        out = run([g("RX", 0, deg=180)], qubits=1, measures=[{"type": "prob1", "qubit": 0}])
        self.assertEqual([1.0], out["series"][0])

    def test_noise_free_and_density_matrix_paths_agree(self):
        ops = [g("H", 0), g("T", 0), g("RY", 1, deg=73), g("CNOT", 0, 1), g("S", 1), g("RZ", 0, deg=40), g("Y", 1), g("CCX", 0, 1, 2), g("H", 2)]
        measures = [{"type": "prob", "states": ["000", "101"]}, {"type": "purity", "qubit": 1}]
        clean = run(ops, qubits=3, measures=measures)
        noisy = run(ops + [g("FLIP", 0, p=0)], qubits=3, measures=measures)
        self.assertEqual(clean["series"], noisy["series"])

    def test_bad_experiments_are_refused_with_a_reason(self):
        bad = [spec([g("H", 5)]), spec([g("MEASURE", 0)]), spec([g("CNOT", 0, 0)]), spec([g("H", 0)], qubits=9), spec([g("FLIP", 0, p=2)]),
               spec([g("FLIP", 0, p=0.1)], qubits=6), spec([g("RY", 0, deg="theta")]), spec([g("FLIP", 0, p="theta")], sweep={"from": 0, "to": 90, "steps": 5}, x=1),
               spec([g("H", 0)] * 41), spec([g("H", 0)], value=3), spec([g("H", 0)], measures=[{"type": "prob", "states": ["0"]}]),
               spec([g("RY", 0, deg="theta")], sweep={"from": 0, "to": 90, "steps": 500}, x=1), spec([{"g": "H", "q": "0"}]), "nonsense"]
        for case in bad:
            with self.assertRaises(Invalid, msg=str(case)[:100]):
                validate(case)


class Model:
    def __init__(self, designs=None, conclusion="ผลตรงกับที่คิด ค่าที่อ่านได้คือ 1 จากสถานะพัวพัน แสดงว่าสองคิวบิตสัมพันธ์กันเต็มที่"):
        self.designs, self.conclusion, self.prompts = list(designs or [bell()]), conclusion, []

    def generate(self, prompt):
        self.prompts.append(prompt)
        if "รันเสร็จแล้ว" in prompt:
            return json.dumps({"conclusion": self.conclusion, "next_question": "ถ้ามีสัญญาณรบกวนจะเป็นอย่างไร", "wish": ""}, ensure_ascii=False)
        if "หน้าเว็บสาธารณะ" in prompt:
            return json.dumps({"verdicts": [{"n": i + 1, "ok": True} for i in range(20)]})
        return json.dumps(self.designs.pop(0) if len(self.designs) > 1 else self.designs[0], ensure_ascii=False)


def bell(value=1.0, ops=None):
    return dict(spec(ops or [g("H", 0), g("CNOT", 0, 1)], measures=[{"name": "ตรงกัน", "type": "prob", "states": ["00", "11"]}], value=value),
                title="สถานะพัวพัน", question="สองคิวบิตจะให้ผลตรงกันบ่อยแค่ไหน", why="อยากเห็นความพัวพัน")


class Evaluator:
    def evaluate(self, text):
        return {"scores": {"claim_safety": 5}}


class RoomTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=str(Path(self.tmp) / "memory"))

    def room(self, model=None, days=0):
        return QuantumRoom(self.memory, model or Model(), evaluator=Evaluator(), now=T0 + timedelta(days=days))

    def test_one_experiment_a_day_scored_by_code(self):
        self.assertTrue(self.room().run_once()["hit"])
        self.assertEqual("already-today", self.room().run_once()["stage"])
        wrong = self.room(Model([bell(0.2, [g("H", 0), g("CNOT", 0, 1), g("X", 1)])]), days=1).run_once()
        self.assertFalse(wrong["hit"])                                           # predicted 0.2, the simulator read 0
        self.assertEqual({"total": 2, "hits": 1}, {k: self.room().view()[k] for k in ("total", "hits")})

    def test_the_design_is_asked_for_before_any_result_exists(self):
        model = Model()
        self.room(model).run_once()
        self.assertNotIn("ผลที่โค้ดคำนวณ", model.prompts[0])
        self.assertIn("ผลที่โค้ดคำนวณ", model.prompts[1])

    def test_an_invalid_or_repeated_design_is_retried_with_the_reason(self):
        model = Model([dict(bell(), qubits=20), bell()])
        self.assertEqual("experiment", self.room(model).run_once()["stage"])
        self.assertIn("qubits", model.prompts[1])
        again = Model([bell(), bell(0.0, [g("H", 0)])])
        self.assertEqual("experiment", self.room(again, days=1).run_once()["stage"])
        self.assertIn("ทำไปแล้ว", again.prompts[1])
        self.assertEqual("design-rejected", self.room(Model([{"qubits": 0}]), days=2).run_once()["stage"])

    def test_a_conclusion_with_invented_numbers_is_withheld_but_the_result_is_kept(self):
        self.room(Model(conclusion="ผลคือ 87.5 เปอร์เซ็นต์ ซึ่งฉันคิดว่าเป็นการค้นพบที่น่าสนใจมากสำหรับระบบนี้")).run_once()
        e = self.room().experiments()[0]
        self.assertEqual("", e["conclusion"])
        self.assertIn("87.5", e["held"])
        self.assertEqual(1.0, e["result"]["at_prediction"])

    def test_the_next_experiment_is_told_about_the_last(self):
        self.room().run_once()
        model = Model([bell(0.5, [g("H", 0)])])
        self.room(model, days=1).run_once()
        self.assertIn("ถ้ามีสัญญาณรบกวนจะเป็นอย่างไร", model.prompts[0])

    def test_the_kill_switch_and_a_failing_model(self):
        class Down:
            def generate(self, prompt):
                raise RuntimeError("down")
        self.assertEqual("experiment-failed", self.room(Down()).run_once()["stage"])
        with mock.patch("brain.quantum_room.settings", return_value={"enabled": False}):
            self.assertEqual({"stage": "disabled"}, self.room().run_once())

    def test_the_circuit_drawing_is_well_formed_for_every_gate(self):
        ops = [g("H", 0), g("CNOT", 0, 1), g("CZ", 1, 2), g("CCX", 0, 1, 2), g("SWAP", 0, 2), g("RY", 1, deg="theta"), g("DEPHASE", 2, p=0.1), g("FLIP", 0, p=0.2), g("DEPOL", 1, p=0.3)]
        clean = validate(spec(ops, qubits=3, sweep={"from": 0, "to": 90, "steps": 3}, x=45))
        xml.dom.minidom.parseString(charts.circuit_diagram(clean).encode("utf-8"))

    def test_it_appears_on_the_dashboard_and_in_the_readme(self):
        design = bell(ops=[g("H", 0), g("CNOT", 0, 1), g("RY", 1, deg="theta")])
        design.update(sweep={"from": 0, "to": 180, "steps": 5}, prediction={"x": 0, "value": 1})
        self.room(Model([design])).run_once()
        PublicWindow(self.memory, Model(), evaluator=Evaluator(), now=T0, fetch_text=lambda u: "", fetch_csv=lambda s: "", root=self.tmp).build()
        folder = Path(self.tmp) / "public" / "nimit"
        page = (folder / "index.html").read_text(encoding="utf-8")
        for expected in ("สถานะพัวพัน", "วงจรควอนตัม", "ที่ทายไว้", "ทายถูก"):
            self.assertIn(expected, page)
        self.assertIn("ห้องทดลองควอนตัมของนิมิต", (folder / "README.md").read_text(encoding="utf-8"))

    def test_protected(self):
        self.assertFalse(path_allowed("brain/quantum_room.py", "."))


if __name__ == "__main__":
    unittest.main()
