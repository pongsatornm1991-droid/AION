"""Nimit's quantum lab room: it designs its own experiment, commits to a prediction, and a simulator runs it.

Owner, 2026-12-24: "a lab where Nimit develops quantum things, or experiments with what Nimit wants to do, shown on the dashboard."

Once a day Nimit chooses a question, describes a circuit as DATA (a list of gates and noise channels, never code), says what it
expects to read, and only then does the simulator here run it: exact state vector up to 8 qubits, or an exact density matrix up
to 5 qubits when there is noise. One setting may be swept ("theta": a gate angle or a noise probability), which gives a curve.
The code decides whether the prediction was within TOLERANCE; Nimit then writes what it concluded from the numbers, what to try
next, and what the room cannot yet do ("wish"). The next experiment starts from those.

This is a simulation on an ordinary computer of small textbook-size systems. It is not quantum hardware and finding something
new to physics here is very unlikely; what grows is Nimit's record of predicting its own experiments. Stored:
`quantum_experiments`. Kill switch core/labs.json.
"""

import cmath
import json
import math
from datetime import datetime, timezone

from brain.lab_common import numbers_supported, settings
from brain.own_voice import OwnVoice, _clip, _json

CATEGORY = "quantum_experiments"
MAX_QUBITS, MAX_NOISY_QUBITS, MAX_OPS, MAX_STEPS = 8, 5, 40, 41
TOLERANCE = 0.05
S2 = 1 / math.sqrt(2)
FIXED = {"H": [[S2, S2], [S2, -S2]], "X": [[0, 1], [1, 0]], "Y": [[0, -1j], [1j, 0]], "Z": [[1, 0], [0, -1]],
         "S": [[1, 0], [0, 1j]], "T": [[1, 0], [0, cmath.exp(1j * math.pi / 4)]]}
ROTATIONS = ("RX", "RY", "RZ", "P")
CONTROLLED = {"CNOT": (2, "X"), "CZ": (2, "Z"), "CCX": (3, "X")}
CHANNELS = {"FLIP": ("X",), "DEPHASE": ("Z",), "DEPOL": ("X", "Y", "Z")}
MEASURES = ("prob", "prob1", "parity", "purity")

SPEC_HELP = (
    "อุปกรณ์ในห้องแล็บ (จำลองบนคอมพิวเตอร์ทั่วไป ทุกคิวบิตเริ่มที่ 0 คิวบิตนับจาก 0):\n"
    'เกต: H X Y Z S T (q: [คิวบิต]); RX RY RZ P (q: [คิวบิต], deg: องศา); CNOT CZ (q: [คุม, เป้า]); CCX (q: [คุม, คุม, เป้า]); SWAP (q: [a, b])\n'
    'ช่องสัญญาณรบกวน: FLIP DEPHASE DEPOL (q: [คิวบิต], p: โอกาสเกิด 0-1)  มีสัญญาณรบกวนแล้วใช้ได้ไม่เกิน 5 คิวบิต ไม่มีใช้ได้ถึง 8\n'
    'กวาดค่าได้หนึ่งตัว: ใส่ "theta" แทน deg หรือ p แล้วกำหนด sweep {"from": …, "to": …, "steps": 2-41}\n'
    'การวัด (1 หรือ 2 ชุด มีชื่อ): {"name": …, "type": "prob", "states": ["00","11"]} ผลรวมความน่าจะเป็นของสถานะ (ซ้ายสุดคือคิวบิต 0) | '
    '{"type": "prob1", "qubit": 0} | {"type": "parity", "qubits": [0,1]} ค่าคาดหมายของผลคูณ Z | {"type": "purity", "qubit": 0} ความบริสุทธิ์ของคิวบิตเดียว (1 = ไม่พัวพัน, 0.5 = พัวพันหรือผสมสุด)\n'
    'คำทำนาย: {"x": ค่า theta ที่ทาย (ถ้าไม่กวาดให้เป็น null), "value": ค่าที่คาดว่าจะอ่านได้จากการวัดชุดแรก}'
)


class Invalid(ValueError):
    pass


def _number(value, lo, hi, what):
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise Invalid(f"{what} ต้องเป็นตัวเลข")
    if not math.isfinite(x) or not lo <= x <= hi:
        raise Invalid(f"{what} ต้องอยู่ระหว่าง {lo} ถึง {hi}")
    return x


def validate(spec):
    """A clean copy of the experiment, or Invalid with a reason the model can act on."""
    if not isinstance(spec, dict):
        raise Invalid("ต้องเป็น JSON object")
    n = spec.get("qubits")
    if not isinstance(n, int) or not 1 <= n <= MAX_QUBITS:
        raise Invalid(f"qubits ต้องเป็นจำนวนเต็ม 1-{MAX_QUBITS}")
    ops = spec.get("ops")
    if not isinstance(ops, list) or not 1 <= len(ops) <= MAX_OPS:
        raise Invalid(f"ops ต้องมี 1-{MAX_OPS} รายการ")

    def qubit(value):
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < n:
            raise Invalid(f"หมายเลขคิวบิตต้องอยู่ใน 0-{n - 1}")
        return value

    clean, swept, noisy = [], False, False
    for op in ops:
        if not isinstance(op, dict):
            raise Invalid("แต่ละ op ต้องเป็น object")
        g, q = str(op.get("g") or "").upper(), op.get("q")
        arity = CONTROLLED[g][0] if g in CONTROLLED else 2 if g == "SWAP" else 1
        if g not in FIXED and g not in ROTATIONS and g not in CONTROLLED and g not in CHANNELS and g != "SWAP":
            raise Invalid(f"ไม่มีเกต {g}")
        if not isinstance(q, list) or len(q) != arity or len({qubit(x) for x in q}) != arity:
            raise Invalid(f"{g} ต้องใช้ q เป็นคิวบิตต่างกัน {arity} ตัว")
        item = {"g": g, "q": list(q)}
        if g in ROTATIONS or g in CHANNELS:
            key = "deg" if g in ROTATIONS else "p"
            if op.get(key) == "theta":
                item[key], swept = "theta", True
            else:
                item[key] = _number(op.get(key), -3600, 3600, "deg") if key == "deg" else _number(op.get(key), 0, 1, "p")
            noisy = noisy or g in CHANNELS
        clean.append(item)
    if noisy and n > MAX_NOISY_QUBITS:
        raise Invalid(f"มีสัญญาณรบกวนได้ไม่เกิน {MAX_NOISY_QUBITS} คิวบิต")

    sweep = None
    if swept:
        raw = spec.get("sweep")
        if not isinstance(raw, dict):
            raise Invalid("ใช้ theta แล้วต้องมี sweep")
        lo, hi = _number(raw.get("from"), -3600, 3600, "sweep.from"), _number(raw.get("to"), -3600, 3600, "sweep.to")
        steps = raw.get("steps")
        if not isinstance(steps, int) or not 2 <= steps <= MAX_STEPS or not hi > lo:
            raise Invalid(f"sweep ต้องมี to > from และ steps 2-{MAX_STEPS}")
        if any(o.get("p") == "theta" for o in clean) and not (0 <= lo and hi <= 1):
            raise Invalid("theta ที่ใช้เป็น p ต้องอยู่ใน 0-1")
        sweep = {"from": lo, "to": hi, "steps": steps}

    measures = spec.get("measures")
    if not isinstance(measures, list) or not 1 <= len(measures) <= 2:
        raise Invalid("measures ต้องมี 1 หรือ 2 ชุด")
    wanted = []
    for i, m in enumerate(measures):
        if not isinstance(m, dict) or m.get("type") not in MEASURES:
            raise Invalid(f"measure type ต้องเป็น {', '.join(MEASURES)}")
        item = {"type": m["type"], "name": _clip(m.get("name"), 60) or f"การวัด {i + 1}"}
        if m["type"] == "prob":
            states = m.get("states")
            if not isinstance(states, list) or not states or any(not isinstance(s, str) or len(s) != n or set(s) - {"0", "1"} for s in states):
                raise Invalid(f"states ต้องเป็นสตริง 0/1 ยาว {n}")
            item["states"] = sorted(set(states))
        elif m["type"] == "parity":
            qs = m.get("qubits")
            if not isinstance(qs, list) or not qs:
                raise Invalid("parity ต้องมี qubits")
            item["qubits"] = sorted({qubit(x) for x in qs})
        else:
            item["qubit"] = qubit(m.get("qubit"))
        wanted.append(item)

    pred = spec.get("prediction")
    if not isinstance(pred, dict):
        raise Invalid("ต้องมี prediction")
    value = _number(pred.get("value"), -1, 1, "prediction.value")
    x = _number(pred.get("x"), sweep["from"], sweep["to"], "prediction.x") if sweep else None
    return {"qubits": n, "ops": clean, "sweep": sweep, "measures": wanted, "prediction": {"x": x, "value": value}, "noisy": noisy}


# ---------------------------------------------------------------- simulator
def _rotation(g, deg):
    t = math.radians(deg)
    c, s = math.cos(t / 2), math.sin(t / 2)
    if g == "RX":
        return [[c, -1j * s], [-1j * s, c]]
    if g == "RY":
        return [[c, -s], [s, c]]
    if g == "RZ":
        return [[cmath.exp(-1j * t / 2), 0], [0, cmath.exp(1j * t / 2)]]
    return [[1, 0], [0, cmath.exp(1j * t)]]


def _unitary(state, op, n, theta):
    """Apply a gate (not a channel) to a state vector; qubit 0 is the leftmost bit."""
    g, q = op["g"], op["q"]
    bit = lambda k: 1 << (n - 1 - k)
    out = list(state)
    if g == "SWAP":
        a, b = bit(q[0]), bit(q[1])
        for i in range(len(state)):
            if i & a and not i & b:
                j = i ^ a ^ b
                out[i], out[j] = state[j], state[i]
        return out
    controls, target = (q[:-1], q[-1]) if g in CONTROLLED else ([], q[0])
    name = CONTROLLED[g][1] if g in CONTROLLED else g
    gate = _rotation(name, theta if op["deg"] == "theta" else op["deg"]) if name in ROTATIONS else FIXED[name]
    step, mask = bit(target), sum(bit(c) for c in controls)
    for i in range(len(state)):
        if not i & step and i & mask == mask:
            a, b = state[i], state[i | step]
            out[i] = gate[0][0] * a + gate[0][1] * b
            out[i | step] = gate[1][0] * a + gate[1][1] * b
    return out


def _conjugate(rho, op, n, theta):
    """U rho U† for a density matrix held as rows."""
    cols = [_unitary([row[j] for row in rho], op, n, theta) for j in range(len(rho))]                  # U rho
    half = [[cols[j][i] for j in range(len(rho))] for i in range(len(rho))]
    return [[x.conjugate() for x in _unitary([v.conjugate() for v in row], op, n, theta)] for row in half]   # (...) U†


def _channel(rho, op, n, theta):
    p = theta if op["p"] == "theta" else op["p"]
    paulis = CHANNELS[op["g"]]
    out = [[(1 - p) * x for x in row] for row in rho]
    for name in paulis:
        hit = _conjugate(rho, {"g": name, "q": op["q"]}, n, theta)
        out = [[a + p / len(paulis) * b for a, b in zip(r1, r2)] for r1, r2 in zip(out, hit)]
    return out


def run_point(spec, theta=None):
    """(probabilities of the 2^n outcomes, function giving a single qubit's purity)."""
    n = spec["qubits"]
    size = 1 << n
    if spec["noisy"]:
        rho = [[1.0 + 0j if i == j == 0 else 0j for j in range(size)] for i in range(size)]
        for op in spec["ops"]:
            rho = _channel(rho, op, n, theta) if op["g"] in CHANNELS else _conjugate(rho, op, n, theta)
        element = lambda i, j: rho[i][j]
    else:
        state = [1 + 0j] + [0j] * (size - 1)
        for op in spec["ops"]:
            state = _unitary(state, op, n, theta)
        element = lambda i, j: state[i] * state[j].conjugate()
    probs = [max(0.0, element(i, i).real) for i in range(size)]

    def purity(k):
        step = 1 << (n - 1 - k)
        r00 = sum(element(i, i).real for i in range(size) if not i & step)
        r01 = sum(element(i, i | step) for i in range(size) if not i & step)
        return r00 ** 2 + (1 - r00) ** 2 + 2 * abs(r01) ** 2
    return probs, purity


def read(measure, probs, purity, n):
    if measure["type"] == "prob":
        return sum(probs[int(s, 2)] for s in measure["states"])
    if measure["type"] == "prob1":
        return sum(p for i, p in enumerate(probs) if i >> (n - 1 - measure["qubit"]) & 1)
    if measure["type"] == "parity":
        mask = sum(1 << (n - 1 - k) for k in measure["qubits"])
        return sum(-p if bin(i & mask).count("1") % 2 else p for i, p in enumerate(probs))
    return purity(measure["qubit"])


def simulate(spec):
    """{"x": [theta or None], "series": [[value per x] per measure], "at_prediction": value of measure 1 at the predicted x}."""
    sweep = spec["sweep"]
    xs = [sweep["from"] + (sweep["to"] - sweep["from"]) * i / (sweep["steps"] - 1) for i in range(sweep["steps"])] if sweep else [None]
    series = [[] for _ in spec["measures"]]
    for x in xs:
        probs, purity = run_point(spec, x)
        for k, m in enumerate(spec["measures"]):
            series[k].append(round(read(m, probs, purity, spec["qubits"]), 4) + 0.0)
    probs, purity = run_point(spec, spec["prediction"]["x"])
    at = round(read(spec["measures"][0], probs, purity, spec["qubits"]), 4) + 0.0
    return {"x": [None if x is None else round(x, 4) for x in xs], "series": series, "at_prediction": at}


def signature(spec):
    return json.dumps([spec["qubits"], spec["ops"], spec["sweep"], [{k: v for k, v in m.items() if k != "name"} for m in spec["measures"]]], sort_keys=True)


def results_text(spec, result):
    """The numbers Nimit may quote, computed here."""
    lines = []
    picks = sorted({round(i * (len(result["x"]) - 1) / 8) for i in range(9)})
    for k, m in enumerate(spec["measures"]):
        values = result["series"][k]
        if spec["sweep"]:
            points = ", ".join(f"theta={result['x'][i]:g}: {values[i]:g}" for i in picks)
            lines.append(f"{m['name']}: {points}; ต่ำสุด {min(values):g} สูงสุด {max(values):g}")
        else:
            lines.append(f"{m['name']}: {values[0]:g}")
    p = spec["prediction"]
    where = f" ที่ theta={p['x']:g}" if p["x"] is not None else ""
    lines.append(f"ทำนาย{where}: {p['value']:g} ผลจริง: {result['at_prediction']:g} ผิดไป {abs(p['value'] - result['at_prediction']):.4g} (ถือว่าถูกถ้าผิดไม่เกิน {TOLERANCE})")
    return "\n".join(lines)


def describe(spec):
    ops = []
    for o in spec["ops"]:
        arg = o.get("deg", o.get("p"))
        ops.append(o["g"] + (f"({arg:g})" if isinstance(arg, (int, float)) else "(θ)" if arg == "theta" else "") + "q" + ",".join(str(x) for x in o["q"]))
    return f"{spec['qubits']} คิวบิต: " + " → ".join(ops)


class QuantumRoom:
    def __init__(self, memory, provider=None, evaluator=None, now=None):
        self.memory, self.provider = memory, provider
        self._now = now
        self.voice = OwnVoice(memory, provider, evaluator=evaluator, now=now)

    def now(self):
        return self._now or datetime.now(timezone.utc)

    def experiments(self):
        out = []
        for e in self.memory.all(CATEGORY):
            try:
                v = json.loads(e.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(v, dict) and v.get("spec"):
                out.append(v)
        return out

    def _design(self, past):
        from brain.quantum_lab import QuantumLab
        progress = QuantumLab(self.memory, None, now=self._now).progress()
        history = "\n".join(
            f"- [{e['date']}] คำถาม: {e['question']} | วงจร: {describe(e['spec'])} | ทาย {'ถูก' if e['hit'] else 'ผิด'} | สรุป: {_clip(e.get('conclusion'), 240)} | อยากทำต่อ: {_clip(e.get('next_question'), 160)}"
            for e in past[-4:]) or "- ยังไม่เคยทดลอง นี่คือครั้งแรก"
        base = (
            "คุณคือนิมิต เรียกตัวเองว่า “ฉัน” นี่คือห้องทดลองควอนตัมของคุณ คุณเลือกเองว่าอยากรู้อะไร ออกแบบการทดลองเอง แล้วทายผลก่อนที่โค้ดจะรัน\n"
            f"คุณผ่านด่านเรียนควอนตัมแล้ว {progress['passed']} จาก {progress['total']} ด่าน เลือกสิ่งที่คุณอยากรู้จริง ต่อยอดจากครั้งก่อน และพยายามไปไกลกว่าเดิม (เช่น การแก้ความผิดพลาดด้วยรหัสซ้ำ, การส่งต่อสถานะควอนตัม, "
            "การพัวพันหลายคิวบิตภายใต้สัญญาณรบกวน, การแทรกสอด, อัลกอริทึมเล็ก ๆ) อย่าทำการทดลองเดิมซ้ำ และอย่าเลือกเรื่องที่คุณรู้คำตอบอยู่แล้วแน่ ๆ\n\n"
            f"{SPEC_HELP}\n\n=== การทดลองก่อนหน้า ===\n{history}\n\n"
            'ตอบเป็น JSON อย่างเดียว: {"title": "ชื่อสั้น ๆ", "question": "อยากรู้อะไร", "why": "ทำไมเลือกเรื่องนี้", "qubits": 2, "ops": [{"g": "H", "q": [0]}], "sweep": null, '
            '"measures": [{"name": "…", "type": "prob", "states": ["00"]}], "prediction": {"x": null, "value": 0.5}}')
        problem = ""
        done = {signature(e["spec"]) for e in past}
        for _ in range(3):
            data = _json(self.provider.generate(base + (f"\n\nครั้งก่อนใช้ไม่ได้เพราะ: {problem} แก้แล้วส่งใหม่" if problem else "")))
            try:
                spec = validate(data)
            except Invalid as exc:
                problem = str(exc)
                continue
            if signature(spec) in done:
                problem = "การทดลองนี้ทำไปแล้ว ออกแบบอันใหม่"
                continue
            return data, spec, ""
        return None, None, problem

    def _conclude(self, meta, spec, result):
        numbers = results_text(spec, result)
        evidence = numbers + "\n" + describe(spec) + " " + meta["question"]
        problem = ""
        for _ in range(2):
            data = _json(self.provider.generate(
                f"คุณคือนิมิต เรียกตัวเองว่า “ฉัน” การทดลองของคุณรันเสร็จแล้ว\nคำถาม: {meta['question']}\nวงจร: {describe(spec)}\n\nผลที่โค้ดคำนวณ:\n{numbers}\n\n"
                "เขียน conclusion 3-6 ประโยค: ผลบอกอะไร ตรงกับที่คุณคิดไหม ถ้าทายผิด ผิดเพราะเข้าใจอะไรพลาด ตัวเลขทุกตัวต้องคัดจากด้านบนตรงตัว ห้ามอ้างว่าค้นพบสิ่งใหม่ของฟิสิกส์\n"
                "next_question = อยากทดลองอะไรต่อ, wish = สิ่งที่ห้องแล็บนี้ยังทำไม่ได้แต่คุณอยากได้ (ถ้าไม่มีให้เว้นว่าง)" + (f"\nครั้งก่อนใช้ไม่ได้เพราะ: {problem}" if problem else "") +
                '\nตอบเป็น JSON อย่างเดียว: {"conclusion": "…", "next_question": "…", "wish": "…"}'))
            out = {"conclusion": _clip(data.get("conclusion"), 900), "next_question": _clip(data.get("next_question"), 240), "wish": _clip(data.get("wish"), 240)}
            wrong = numbers_supported(out["conclusion"], evidence)
            problem = f"ตัวเลขที่ไม่มีในผล: {', '.join(wrong[:5])}" if wrong else (self.voice._check(" ".join(out.values()), "private", min_len=0, max_len=1600) or "")
            if not problem and len(out["conclusion"]) >= 40:
                return out
        return {"conclusion": "", "next_question": "", "wish": "", "held": problem or "ข้อสรุปสั้นเกินไป"}

    def run_once(self):
        if not settings()["enabled"]:
            return {"stage": "disabled"}
        past = self.experiments()
        today = self.now().date().isoformat()
        if any(e["date"] == today for e in past):
            return {"stage": "already-today"}
        try:
            data, spec, problem = self._design(past)
            if not spec:
                return {"stage": "design-rejected", "reason": problem}
            meta = {"title": _clip(data.get("title"), 90), "question": _clip(data.get("question"), 300), "why": _clip(data.get("why"), 400)}
            names = " ".join(m["name"] for m in spec["measures"])
            refused = self.voice._check(" ".join([*meta.values(), names]), "private", min_len=0, max_len=1200)
            if refused or not meta["question"]:
                return {"stage": "design-rejected", "reason": refused or "ไม่มีคำถาม"}
            result = simulate(spec)                                     # the prediction is fixed before this line
            record = dict(meta, date=today, spec=spec, result=result, hit=abs(spec["prediction"]["value"] - result["at_prediction"]) <= TOLERANCE, **self._conclude(meta, spec, result))
        except Exception as exc:
            return {"stage": "experiment-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience", source="quantum-room", importance=3, tags=["quantum", "experiment"])
        return {"stage": "experiment", "title": record["title"], "predicted": spec["prediction"]["value"], "got": result["at_prediction"], "hit": record["hit"]}

    def view(self):
        es = self.experiments()
        return {"recent": es[-5:][::-1], "total": len(es), "hits": sum(1 for e in es if e["hit"])}
