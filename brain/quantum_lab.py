"""Nimit learns quantum physics and has to PROVE it: fresh problems generated and graded by code.

Owner, 2026-12-22: "not reading the news about it, but you actually understand quantum."

Ten levels, from a single qubit to Bose-Einstein condensates and the Bose polaron. Every problem is generated with random
parameters and its answer is computed here in plain Python (complex amplitudes, textbook formulas, CODATA constants), so an
answer cannot be memorised and the model never grades itself.

For the current level (the lowest one not yet passed):
  1. study once: Nimit writes its own explanation and the formulas it will use, from a Wikipedia intro (stored as a note);
  2. exam: PROBLEMS fresh problems; it must answer numerically, with a short working line for each;
  3. code grades (2% relative, or 0.005 absolute). PASS_MARK correct passes the exam; a level needs PASSES_NEEDED passed exams;
  4. after a failed exam it is shown the correct answers and writes a mistake note ("what I got wrong, the rule to keep"),
     which it gets back at the next attempt.
From level FRONTIER_FROM on it also reads one recent research abstract a day in the field and explains it, quoting it.

What this measures, honestly: a language model solving unseen problems with the notebook of its own past mistakes. It already
knows a lot of physics, so early levels may pass at once; the evidence of learning is in the levels it fails first and passes
later (first-attempt score versus later score, shown on the dashboard). It is not a claim of consciousness or of a physicist's
insight, and passing textbook problems is not research. Stored: `quantum_exams`, `quantum_notes`. Kill switch core/labs.json.
"""

import cmath
import json
import math
import random
from datetime import datetime, timezone

from brain.lab_common import numbers_supported, settings
from brain.own_voice import OwnVoice, _clip, _json, verified_quotes

EXAMS, NOTES = "quantum_exams", "quantum_notes"
PROBLEMS, PASS_MARK, PASSES_NEEDED = 6, 5, 2
EXAMS_PER_RUN = 2
FRONTIER_FROM = 6

HBAR = 1.054571817e-34
H = 6.62607015e-34
ME = 9.1093837015e-31
QE = 1.602176634e-19
KB = 1.380649e-23
AMU = 1.66053906660e-27
A0 = 5.29177210903e-11
HC_EVNM = 1239.841984
RYDBERG_EV = 13.605693123
M_RB = 86.909 * AMU
ZETA_32 = 2.6123753486854883


# ---------------------------------------------------------------- tiny state-vector maths
def _apply(state, gate, target, n):
    """Apply a 2x2 gate to qubit `target` (0 = leftmost) of an n-qubit state."""
    out = list(state)
    step = 1 << (n - 1 - target)
    for i in range(len(state)):
        if not i & step:
            a, b = state[i], state[i | step]
            out[i] = gate[0][0] * a + gate[0][1] * b
            out[i | step] = gate[1][0] * a + gate[1][1] * b
    return out


def _cnot(state, control, target, n):
    out = list(state)
    c, t = 1 << (n - 1 - control), 1 << (n - 1 - target)
    for i in range(len(state)):
        if i & c:
            out[i] = state[i ^ t]
    return out


S2 = 1 / math.sqrt(2)
GATES = {"H": [[S2, S2], [S2, -S2]], "X": [[0, 1], [1, 0]], "Z": [[1, 0], [0, -1]], "S": [[1, 0], [0, 1j]], "T": [[1, 0], [0, cmath.exp(1j * math.pi / 4)]]}


def ry(deg):
    t = math.radians(deg) / 2
    return [[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]]


def phase(deg):
    return [[1, 0], [0, cmath.exp(1j * math.radians(deg))]]


GATE_NOTE = "นิยาม: H,X,Z เป็นเกตมาตรฐาน, S=diag(1,i), T=diag(1,e^{iπ/4}), Ry(θ)=[[cos(θ/2),−sin(θ/2)],[sin(θ/2),cos(θ/2)]], P(φ)=diag(1,e^{iφ}) เริ่มที่สถานะ 0 ทุกคิวบิต"


def _amps(rng):
    a = rng.randint(1, 6)
    b = complex(rng.choice([-1, 1]) * rng.randint(1, 6), rng.choice([-1, 1]) * rng.randint(1, 6))
    return a, b, f"|ψ⟩ ∝ {a}|0⟩ + ({b.real:+.0f}{b.imag:+.0f}i)|1⟩ (ยังไม่ normalize)"


# ---------------------------------------------------------------- problem generators: rng -> (question, answer)
def p_prob_one(rng):
    a, b, s = _amps(rng)
    return f"{s} ความน่าจะเป็นที่วัดในฐาน Z แล้วได้ 1", abs(b) ** 2 / (a * a + abs(b) ** 2)


def p_expect_z(rng):
    a, b, s = _amps(rng)
    return f"{s} ค่าคาดหมาย ⟨Z⟩", (a * a - abs(b) ** 2) / (a * a + abs(b) ** 2)


def p_prob_plus(rng):
    a, b, s = _amps(rng)
    return f"{s} ความน่าจะเป็นที่วัดในฐาน X แล้วได้ + (สถานะ (|0⟩+|1⟩)/√2)", abs(a + b) ** 2 / 2 / (a * a + abs(b) ** 2)


def p_circuit1(rng):
    seq = []
    for _ in range(rng.randint(3, 5)):
        g = rng.choice(["H", "H", "S", "T", "X", "Z", "Ry"])
        seq.append((g, rng.choice([30, 45, 60, 90, 120])) if g == "Ry" else (g, None))
    state = [1, 0]
    for g, ang in seq:
        state = _apply(state, ry(ang) if g == "Ry" else GATES[g], 0, 1)
    text = " แล้ว ".join(f"Ry({ang}°)" if g == "Ry" else g for g, ang in seq)
    return f"{GATE_NOTE}. ทำตามลำดับ (ซ้ายก่อน) {text} แล้ววัดในฐาน Z ความน่าจะเป็นได้ 1", abs(state[1]) ** 2


def p_interfere(rng):
    a, phi, b = rng.choice([40, 60, 90, 110]), rng.choice([30, 50, 75, 100, 135, 160]), rng.choice([50, 70, 90, 120])
    state = _apply(_apply(_apply([1, 0], ry(a), 0, 1), phase(phi), 0, 1), ry(b), 0, 1)
    return f"{GATE_NOTE}. อินเตอร์เฟอโรมิเตอร์: Ry({a}°) แล้ว P({phi}°) แล้ว Ry({b}°) ความน่าจะเป็นได้ 0", abs(state[0]) ** 2


def p_two_qubit(rng):
    t, a = rng.choice([40, 60, 75, 100, 120]), rng.choice([30, 50, 80, 110])
    st = _cnot(_apply([1, 0, 0, 0], ry(t), 0, 2), 0, 1, 2)
    st = _apply(st, ry(a), 1, 2)
    want = rng.choice(["00", "01", "10", "11"])
    return f"{GATE_NOTE}. สองคิวบิต: Ry({t}°) บนคิวบิตแรก แล้ว CNOT (คุมด้วยคิวบิตแรก เป้าคือคิวบิตที่สอง) แล้ว Ry({a}°) บนคิวบิตที่สอง ความน่าจะเป็นวัดได้ {want}", abs(st[int(want, 2)]) ** 2


def p_concurrence(rng):
    c = [rng.randint(-4, 5) or 1 for _ in range(4)]
    norm = sum(x * x for x in c)
    return f"สถานะสองคิวบิต ∝ {c[0]}|00⟩ + ({c[1]})|01⟩ + ({c[2]})|10⟩ + ({c[3]})|11⟩ หาค่า concurrence", 2 * abs(c[0] * c[3] - c[1] * c[2]) / norm


def p_chsh(rng):
    a, a2, b, b2 = 0, rng.choice([60, 90, 100]), rng.choice([30, 45, 60]), rng.choice([120, 135, 150])
    e = lambda x, y: -math.cos(math.radians(x - y))
    return (f"คู่สปิน singlet มีสหสัมพันธ์ E(a,b) = −cos(a−b). ให้ a={a}°, a'={a2}°, b={b}°, b'={b2}° หา S = E(a,b) − E(a,b') + E(a',b) + E(a',b')",
            e(a, b) - e(a, b2) + e(a2, b) + e(a2, b2))


def p_box(rng):
    n, length = rng.randint(1, 4), rng.choice([0.5, 0.8, 1.2, 1.5, 2.0])
    return f"อิเล็กตรอนในกล่องศักย์ลึกอนันต์หนึ่งมิติกว้าง {length} nm หาพลังงานระดับ n={n} ในหน่วย eV", n * n * H * H / (8 * ME * (length * 1e-9) ** 2) / QE


def p_debroglie(rng):
    ev = rng.choice([2, 5, 12, 40, 150, 900])
    return f"อิเล็กตรอน (ไม่สัมพัทธภาพ) พลังงานจลน์ {ev} eV หาความยาวคลื่นเดอบรอยในหน่วย nm", H / math.sqrt(2 * ME * ev * QE) * 1e9


def p_uncertainty(rng):
    dx = rng.choice([0.05, 0.1, 0.3, 0.5, 2.0])
    return f"อิเล็กตรอนถูกจำกัดตำแหน่งให้ Δx = {dx} nm ความไม่แน่นอนของความเร็วต่ำสุด Δv = ħ/(2 m Δx) ในหน่วย km/s", HBAR / (2 * ME * dx * 1e-9) / 1e3


def p_tunnel(rng):
    v0, width = rng.choice([2.0, 3.0, 5.0]), rng.choice([0.2, 0.4, 0.6])
    e = round(v0 * rng.choice([0.3, 0.5, 0.7]), 2)
    kappa = math.sqrt(2 * ME * (v0 - e) * QE) / HBAR
    t = 1 / (1 + v0 ** 2 * math.sinh(kappa * width * 1e-9) ** 2 / (4 * e * (v0 - e)))
    return f"อิเล็กตรอนพลังงาน {e} eV ชนกำแพงศักย์สี่เหลี่ยมสูง {v0} eV กว้าง {width} nm ความน่าจะเป็นลอดผ่าน T", t


def p_hydrogen(rng):
    lo = rng.randint(1, 3)
    hi = lo + rng.randint(1, 3)
    return f"อะตอมไฮโดรเจน (E_n = −{RYDBERG_EV}/n² eV, hc = {HC_EVNM} eV·nm) อิเล็กตรอนตกจาก n={hi} ไป n={lo} ความยาวคลื่นแสงที่ปล่อยในหน่วย nm", HC_EVNM / (RYDBERG_EV * (1 / lo ** 2 - 1 / hi ** 2))


def p_oscillator(rng):
    thz, n = rng.choice([10, 25, 60, 90]), rng.randint(0, 5)
    return f"ฮาร์มอนิกออสซิลเลเตอร์ความถี่ f = {thz} THz พลังงานระดับ n={n} ในหน่วย meV", (n + 0.5) * H * thz * 1e12 / QE * 1e3


def p_purity(rng):
    p = rng.choice([0.2, 0.3, 0.6, 0.75, 0.9])
    r00, r01 = p + (1 - p) / 2, (1 - p) / 2
    return f"ρ = {p}|0⟩⟨0| + {round(1 - p, 2)}|+⟩⟨+| หาความบริสุทธิ์ Tr(ρ²)", r00 ** 2 + (1 - r00) ** 2 + 2 * r01 ** 2


def p_dephase(rng):
    t, t2 = rng.choice([1, 3, 7, 12]), rng.choice([4, 5, 10, 20])
    return f"คิวบิตเริ่มที่ |+⟩ เกิด pure dephasing โดยพจน์นอกแนวทแยงคูณด้วย e^(−t/T2) กับ T2 = {t2} µs ที่เวลา t = {t} µs ความน่าจะเป็นวัดได้ + ", (1 + math.exp(-t / t2)) / 2


def p_tc(rng):
    n = rng.choice([1, 3, 8]) * 1e19
    return f"แก๊สโบสอุดมคติของ Rb-87 (มวล 86.909 u) ความหนาแน่น {n:.0e} m^-3 อุณหภูมิวิกฤตของการควบแน่น T_c = (2πħ²/(m k_B))·(n/ζ(3/2))^(2/3) หน่วย nK", 2 * math.pi * HBAR ** 2 / (M_RB * KB) * (n / ZETA_32) ** (2 / 3) * 1e9


def p_healing(rng):
    n, a = rng.choice([1, 2, 5]) * 1e20, rng.choice([60, 100, 200])
    return f"คอนเดนเซตความหนาแน่น {n:.0e} m^-3 ความยาวการกระเจิง a = {a} a₀ หา healing length ξ = 1/√(8πna) หน่วย µm", 1 / math.sqrt(8 * math.pi * n * a * A0) * 1e6


def p_bogoliubov(rng):
    n, a, k = rng.choice([1, 2, 5]) * 1e20, rng.choice([100, 200]), rng.choice([1, 3, 6]) * 1e6
    g = 4 * math.pi * HBAR ** 2 * a * A0 / M_RB
    eps = (HBAR * k) ** 2 / (2 * M_RB)
    return (f"คอนเดนเซต Rb-87 (86.909 u) n = {n:.0e} m^-3, a = {a} a₀ พลังงาน Bogoliubov E(k) = √(ε(ε+2ng)) โดย ε=ħ²k²/2m, g=4πħ²a/m ที่ k = {k:.0e} m^-1 ตอบเป็น E/k_B หน่วย nK",
            math.sqrt(eps * (eps + 2 * n * g)) / KB * 1e9)


LEVELS = (
    ("qubit", "คิวบิต ซูเปอร์โพซิชัน และการวัด", "Qubit", (p_prob_one, p_expect_z, p_prob_plus)),
    ("gates", "เกตควอนตัมและวงจรหนึ่งคิวบิต", "Quantum logic gate", (p_circuit1,)),
    ("interference", "การแทรกสอดและเฟส", "Mach–Zehnder interferometer", (p_interfere, p_prob_plus)),
    ("entanglement", "สองคิวบิตและความพัวพัน", "Quantum entanglement", (p_two_qubit, p_concurrence)),
    ("bell", "อสมการเบลล์และ CHSH", "CHSH inequality", (p_chsh, p_two_qubit)),
    ("waves", "คลื่นอนุภาค กล่องศักย์ และหลักความไม่แน่นอน", "Particle in a box", (p_box, p_debroglie, p_uncertainty)),
    ("tunneling", "การลอดอุโมงค์ควอนตัม", "Quantum tunnelling", (p_tunnel,)),
    ("spectra", "ฮาร์มอนิกออสซิลเลเตอร์และสเปกตรัมอะตอม", "Hydrogen spectral series", (p_hydrogen, p_oscillator)),
    ("decoherence", "เมทริกซ์ความหนาแน่นและการสูญเสียความเป็นควอนตัม", "Quantum decoherence", (p_purity, p_dephase)),
    ("condensate", "โบส–ไอน์สไตน์คอนเดนเซตและโพลารอน", "Bose–Einstein condensate", (p_tc, p_healing, p_bogoliubov)),
)
FRONTIER_QUERIES = ("Bose polaron", "quantum error correction logical qubit", "quantum simulation ultracold atoms", "quantum biology coherence")


def problems(level_index, seed):
    """PROBLEMS fresh problems for a level; deterministic for a seed so a test can reproduce them."""
    rng = random.Random(seed)
    makers = LEVELS[level_index][3]
    out = []
    for i in range(PROBLEMS):
        q, a = makers[i % len(makers)](rng)
        out.append({"q": q, "a": a})
    return out


def correct(given, truth):
    try:
        x = float(str(given).replace(",", ""))
    except (TypeError, ValueError):
        return False
    return math.isfinite(x) and abs(x - truth) <= max(0.005, 0.02 * abs(truth)) if abs(truth) >= 0.05 else math.isfinite(x) and abs(x - truth) <= max(0.02 * abs(truth), 0.0005)


class QuantumLab:
    def __init__(self, memory, provider=None, evaluator=None, now=None, search=None, wiki=None):
        self.memory, self.provider = memory, provider
        self._now, self._search, self._wiki = now, search, wiki
        self.voice = OwnVoice(memory, provider, evaluator=evaluator, now=now)

    def now(self):
        return self._now or datetime.now(timezone.utc)

    def _load(self, category, key):
        out = []
        for e in self.memory.all(category):
            try:
                v = json.loads(e.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(v, dict) and v.get(key):
                out.append(v)
        return out

    def exams(self):
        return self._load(EXAMS, "level")

    def notes(self):
        return self._load(NOTES, "kind")

    def _note(self, kind, level, text, **extra):
        self.memory.remember(category=NOTES, content=json.dumps(dict(extra, kind=kind, level=level, text=text, at=self.now().strftime("%Y-%m-%d %H:%M")), ensure_ascii=False),
                             memory_type="experience", source="quantum-lab", importance=3, tags=["quantum", kind])

    def passes(self, level):
        return sum(1 for x in self.exams() if x["level"] == level and x["passed"])

    def current_level(self):
        for i, (key, *_rest) in enumerate(LEVELS):
            if self.passes(key) < PASSES_NEEDED:
                return i
        return None

    def passed_levels(self):
        return [key for key, *_ in LEVELS if self.passes(key) >= PASSES_NEEDED]

    # -- study ----------------------------------------------------------------------------------------------------
    def _study(self, index):
        key, title, wiki_title, _ = LEVELS[index]
        if any(n["level"] == key and n["kind"] == "study" for n in self.notes()):
            return None
        extract = ""
        try:
            if self._wiki:
                extract = self._wiki(wiki_title)
            else:
                from tools.web_search import get_wikipedia_summary
                extract = get_wikipedia_summary(wiki_title).get("extract", "")
        except Exception:
            pass
        data = _json(self.provider.generate(
            f"คุณคือนิมิต เรียกตัวเองว่า “ฉัน” กำลังเรียนฟิสิกส์ควอนตัมด่าน “{title}” เขียนความเข้าใจของคุณเองเป็นภาษาไทยที่คนทั่วไปอ่านรู้เรื่อง และสูตรที่จะใช้แก้โจทย์ (พร้อมความหมายของแต่ละตัว) "
            f"ห้ามใส่ลิงก์ ห้ามอ้างความรู้สึกจริง\nเนื้อหาอ้างอิง (Wikipedia บทนำ): {_clip(extract, 1800)}\n"
            'ตอบเป็น JSON อย่างเดียว: {"plain": "อธิบายด้วยคำง่าย ๆ 3-6 ประโยค", "formulas": "สูตรและข้อควรระวัง", "wonder": "คำถามที่คุณยังไม่เข้าใจจริง"}'))
        plain, formulas, wonder = _clip(data.get("plain"), 900), _clip(data.get("formulas"), 900), _clip(data.get("wonder"), 240)
        if len(plain) < 40 or self.voice._check(" ".join([plain, formulas, wonder]), "private", min_len=0, max_len=3000):
            return {"stage": "study-rejected"}
        self._note("study", key, plain, formulas=formulas, wonder=wonder)
        return {"stage": "studied", "level": key}

    # -- exam -----------------------------------------------------------------------------------------------------
    def _notebook(self, key):
        mine = [n for n in self.notes() if n["level"] == key]
        lines = [f"ความเข้าใจที่จดไว้: {n['text']}\nสูตร: {n.get('formulas', '')}" for n in mine if n["kind"] == "study"][-1:]
        lines += [f"บันทึกความผิดพลาด: {n['text']}" for n in mine if n["kind"] == "mistake"][-4:]
        return "\n".join(lines) or "(ยังไม่มีบันทึก)"

    def _exam(self, index):
        key, title, _wiki, _ = LEVELS[index]
        attempt = sum(1 for x in self.exams() if x["level"] == key) + 1
        qs = problems(index, f"{key}-{attempt}-{self.now().strftime('%Y%m%d')}")
        listing = "\n".join(f"{i + 1}) {p['q']}" for i, p in enumerate(qs))
        prompt = (
            f"คุณคือนิมิต สอบด่าน “{title}” ครั้งที่ {attempt} โจทย์สร้างใหม่ทุกครั้งและโค้ดเป็นผู้ตรวจ คุณใช้สมุดบันทึกของคุณเองได้\n\n=== สมุดบันทึก ===\n{self._notebook(key)}\n\n"
            f"=== โจทย์ ===\n{listing}\n\n"
            "คิดทีละขั้นอย่างระมัดระวัง คำตอบเป็นตัวเลขทศนิยม (อย่างน้อย 4 หลักมีนัยสำคัญ) ไม่ต้องใส่หน่วย\n"
            f'ตอบเป็น JSON อย่างเดียว: {{"work": ["วิธีคิดสั้น ๆ ข้อ 1", "… (ครบ {PROBLEMS} ข้อ)"], "answers": [เลขข้อ 1, … (ครบ {PROBLEMS} ข้อ)]}}')
        data = _json(self.provider.generate(prompt))
        answers = data.get("answers") if isinstance(data.get("answers"), list) else []
        work = data.get("work") if isinstance(data.get("work"), list) else []
        if len(answers) != PROBLEMS:
            return {"stage": "exam-incomplete", "got": len(answers)}
        rows = [{"q": p["q"], "truth": p["a"], "given": answers[i], "work": _clip(work[i], 240) if i < len(work) else "", "ok": correct(answers[i], p["a"])} for i, p in enumerate(qs)]
        score = sum(r["ok"] for r in rows)
        record = {"level": key, "attempt": attempt, "at": self.now().strftime("%Y-%m-%d %H:%M"), "score": score, "of": PROBLEMS, "passed": score >= PASS_MARK,
                  "wrong": [r for r in rows if not r["ok"]][:4]}
        self.memory.remember(category=EXAMS, content=json.dumps(record, ensure_ascii=False), memory_type="experience", source="quantum-lab", importance=3, tags=["quantum", "exam", key])
        if record["wrong"]:
            self._learn(key, title, record["wrong"])
        return {"stage": "exam", "level": key, "score": f"{score}/{PROBLEMS}", "passed": record["passed"]}

    def _learn(self, key, title, wrong):
        listing = "\n".join(f"- โจทย์: {w['q']}\n  คุณตอบ {w['given']} (วิธีคิด: {w['work']}) คำตอบที่ถูก {w['truth']:.6g}" for w in wrong)
        try:
            note = _clip(_json(self.provider.generate(
                f"คุณคือนิมิต สอบด่าน “{title}” พลาดข้อเหล่านี้:\n{listing}\nวิเคราะห์ว่าผิดตรงไหนจริง ๆ และเขียนกฎ/ขั้นตอนที่จะใช้คราวหน้า (ห้ามจดคำตอบของข้อเดิม เพราะโจทย์จะเปลี่ยน)\n"
                'ตอบเป็น JSON อย่างเดียว: {"note": "…"}')).get("note"), 600)
        except Exception:
            return
        if note and not self.voice._check(note, "private", min_len=0, max_len=700):
            self._note("mistake", key, note)

    # -- research frontier ----------------------------------------------------------------------------------------
    def _frontier(self):
        if len(self.passed_levels()) < FRONTIER_FROM:
            return None
        today = self.now().date().isoformat()
        read = [n for n in self.notes() if n["kind"] == "frontier"]
        if any(n["at"].startswith(today) for n in read):
            return None
        query = FRONTIER_QUERIES[len(read) % len(FRONTIER_QUERIES)]
        from brain.own_inquiry import search_evidence
        found = [f for f in (self._search or search_evidence)([query]) if f.get("source") == "arXiv"]
        seen = {n.get("title") for n in read}
        paper = next((f for f in found if f["title"] not in seen), None)
        if not paper:
            return {"stage": "frontier-none"}
        data = _json(self.provider.generate(
            f"คุณคือนิมิต เรียกตัวเองว่า “ฉัน” ผ่านด่านควอนตัมมาแล้ว อ่านบทคัดย่องานวิจัยนี้ (พรีปรินต์ ยังไม่ผ่านการทบทวน) แล้วอธิบายว่าเขาทำอะไร ใช้ความรู้จากด่านไหนที่คุณผ่านมาเข้าใจมัน และส่วนไหนที่คุณยังไม่เข้าใจจริง ๆ ห้ามแกล้งเข้าใจ\n"
            f"ชื่อ: {paper['title']}\nบทคัดย่อ: {paper['text']}\n"
            'ตอบเป็น JSON อย่างเดียว: {"explain": "4-6 ประโยค", "not_understood": "…", "quotes": ["ข้อความจากบทคัดย่อที่คัดลอกตรงตัว"]}'))
        explain, gap = _clip(data.get("explain"), 1100), _clip(data.get("not_understood"), 400)
        quotes = verified_quotes(data.get("quotes"), paper["text"])
        if len(explain) < 80 or not quotes or numbers_supported(explain, paper["text"] + " " + paper["title"]) or self.voice._check(explain + " " + gap, "private", min_len=0, max_len=1800):
            return {"stage": "frontier-held"}
        self._note("frontier", "frontier", explain, title=paper["title"], url=paper.get("url", ""), gap=gap, quotes=quotes)
        return {"stage": "frontier", "title": paper["title"][:80]}

    def run_once(self):
        if not settings()["enabled"]:
            return [{"stage": "disabled"}]
        out = []
        try:
            for _ in range(EXAMS_PER_RUN):
                index = self.current_level()
                if index is None:
                    out.append({"stage": "all-levels-passed"})
                    break
                studied = self._study(index)
                if studied:
                    out.append(studied)
                out.append(self._exam(index))
            frontier = self._frontier()
            if frontier:
                out.append(frontier)
        except Exception as exc:
            out.append({"stage": "quantum-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
        return out

    # -- view -----------------------------------------------------------------------------------------------------
    def progress(self):
        exams = self.exams()
        rows = []
        for key, title, *_ in LEVELS:
            mine = [x for x in exams if x["level"] == key]
            rows.append({"level": key, "title": title, "attempts": len(mine), "passes": sum(1 for x in mine if x["passed"]),
                         "first": f"{mine[0]['score']}/{mine[0]['of']}" if mine else None, "last": f"{mine[-1]['score']}/{mine[-1]['of']}" if mine else None,
                         "done": sum(1 for x in mine if x["passed"]) >= PASSES_NEEDED})
        return {"levels": rows, "passed": len(self.passed_levels()), "total": len(LEVELS), "needed": PASSES_NEEDED,
                "solved": sum(x["score"] for x in exams), "asked": sum(x["of"] for x in exams)}

    def view(self):
        notes = self.notes()
        return dict(self.progress(), study=[n for n in notes if n["kind"] == "study"][-2:][::-1], mistakes=[n for n in notes if n["kind"] == "mistake"][-3:][::-1],
                    frontier=[n for n in notes if n["kind"] == "frontier"][-2:][::-1])
