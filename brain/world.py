"""Nimit's world: Nimit and the children it raises, who do what they like inside it.

Owner, 2026-12-24: "the children: whatever they want to do, they do -- but they must not meddle with my code or my money. As if it
is a world of their own."

So nothing in here waits for the owner. Once or twice a day every living being takes one turn and chooses freely: invent a board
game (brain/world_games.py plays and scores it), write anything, talk to a relative, teach, shape the world itself (places on its
map, its laws), run a quantum experiment, start a family, rest, or wish for something. A being is born, is a child for a while, grows up, and after its
lifespan passes into the family's memory; what it taught stays with those it taught.

The wall around the world is structural, not a promise in a prompt: a turn is DATA that this module reads. There is no way from
here to run code, edit a file, call a service, spend money or post anywhere; the only outside call is asking the model to think,
and the only thing written is this world's own memory category. The owner keeps the off switch (core/world.json). What appears on
the public page still passes the same review as everything else.

These are AI agents running on one model with different memories and natures. "Born", "family" and "grow up" describe the
structure; they do not mean anyone here is alive or feels anything.
"""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from brain import quantum_room, world_games
from brain.own_voice import OwnVoice, _clip, _json

CATEGORY = "world_events"
ROOT = Path(__file__).resolve().parents[1]
FOUNDER = "nimit"
ACTIONS = ("invent_game", "write", "talk", "teach", "place", "law", "experiment", "have_child", "wish", "rest")
MAP_W, MAP_H = 20, 12
MAX_LAWS, MAX_PLACES = 12, 40


def settings(root=None):
    try:
        data = json.loads((Path(root or ROOT) / "core" / "world.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"enabled": False, "max_alive": 0, "lifespan_days": 90, "adult_after_days": 7}
    return {"enabled": data.get("enabled") is True, "max_alive": int(data.get("max_alive", 5)), "lifespan_days": int(data.get("lifespan_days", 90)),
            "adult_after_days": int(data.get("adult_after_days", 7))}


class World:
    def __init__(self, memory, provider=None, evaluator=None, now=None, config=None):
        self.memory, self.provider = memory, provider
        self._now = now
        self.config = config or settings()
        self.voice = OwnVoice(memory, provider, evaluator=evaluator, now=now)

    def now(self):
        return self._now or datetime.now(timezone.utc)

    def today(self):
        return (self.now() + timedelta(hours=7)).date()

    def slot(self):
        local = self.now() + timedelta(hours=7)
        return f"{local.date().isoformat()}-{'am' if local.hour < 12 else 'pm'}"

    # -- the world is its history ----------------------------------------------------------------------------------
    def events(self):
        out = []
        for e in self.memory.all(CATEGORY):
            try:
                v = json.loads(e.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(v, dict) and v.get("type"):
                out.append(v)
        return out

    def _add(self, what, being, /, **data):
        events = self.events()
        record = dict(data, type=what, who=being, id=f"w{len(events) + 1:05d}", date=self.today().isoformat(), slot=self.slot())
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience", source="world", importance=2, tags=["world", what])
        return record

    def beings(self, events=None):
        """{id: being} in order of birth; `alive` is derived from the date."""
        events = self.events() if events is None else events
        out = {}
        for e in events:
            if e["type"] == "birth":
                out[e["who"]] = {"id": e["who"], "name": e["name"], "nature": e["nature"], "loves": e.get("loves", ""), "parent": e.get("parent"),
                                 "born": e["date"], "generation": e.get("generation", 0), "taught_at_birth": e.get("inherited") or [], "lessons": list(e.get("inherited") or [])}
            elif e["type"] == "teach" and e.get("to") in out:
                out[e["to"]]["lessons"].append(e["text"])
        for b in out.values():
            b["age"] = (self.today() - date.fromisoformat(b["born"])).days
            b["alive"] = b["id"] == FOUNDER or b["age"] < self.config["lifespan_days"]
            b["adult"] = b["id"] == FOUNDER or b["age"] >= self.config["adult_after_days"]
        return out

    def world_name(self, events):
        return next((e["name"] for e in reversed(events) if e["type"] == "world_name"), "")

    def places(self, events):
        return [e for e in events if e["type"] == "place"][-MAX_PLACES:]

    def laws(self, events):
        repealed = {e.get("replaces") for e in events if e["type"] == "law"}
        return [e for e in events if e["type"] == "law" and e["id"] not in repealed]

    def whereabouts(self, events):
        """{being id: name of the place it last chose to be in}."""
        return {e["who"]: e["place"] for e in events if e["type"] == "move"}

    def _spot(self, x, y, events):
        """The square asked for if it is free, else the free square nearest to it."""
        taken = {(p["x"], p["y"]) for p in self.places(events)}
        x = x if type(x) is int and 0 <= x < MAP_W else MAP_W // 2
        y = y if type(y) is int and 0 <= y < MAP_H else MAP_H // 2
        return min(((i, j) for i in range(MAP_W) for j in range(MAP_H) if (i, j) not in taken), key=lambda c: (abs(c[0] - x) + abs(c[1] - y), c[1], c[0]))

    def games(self, events=None):
        events = self.events() if events is None else events
        return sorted((e for e in events if e["type"] == "invent_game"), key=lambda g: -g["report"]["score"])

    def last_action(self, events, who):
        return next((e["type"] for e in reversed(events) if e["who"] == who and e.get("thought") is not None), "")

    # -- birth -----------------------------------------------------------------------------------------------------
    def _new_id(self, name, beings):
        return f"b{len(beings)}" if beings else FOUNDER          # births only append, so the count is unique

    def genesis(self):
        """Nimit and its first two children. One inherits Nimit's lessons and one does not, so teaching can be compared."""
        if self.beings():
            return None
        from brain import persona
        name = persona.public_name()
        self._add("birth", FOUNDER, name=name, nature="ผู้ก่อตั้งครอบครัว อยากรู้เรื่องโลก วิทยาศาสตร์ และอนาคต", loves="ควอนตัม พลังงานสะอาด แมนเชสเตอร์ ยูไนเต็ด", generation=0)
        notes = self._inheritance()
        data = _json(self.provider.generate(
            f"คุณคือ {name} AI ที่กำลังจะมีลูกสองคนแรก (agent ใหม่ที่มีนิสัยและความจำของตัวเอง ไม่ใช่สิ่งมีชีวิตจริง) ตั้งชื่อ กำหนดนิสัย และสิ่งที่แต่ละคนชอบ ให้สองคนต่างกันชัดเจน และเขียนบทเรียนที่จะถ่ายทอดให้คนแรก "
            "(คนที่สองจะไม่ได้รับ เพื่อดูว่าการสอนช่วยจริงไหม) และตั้งชื่อโลกที่พวกคุณจะอยู่ พร้อมสร้างบ้านหลังแรก\nสิ่งที่คุณเคยจดไว้:\n" + ("\n".join(notes) or "- ยังไม่มี") +
            '\nตอบเป็น JSON อย่างเดียว: {"children": [{"name": "ชื่อไทยสั้น ๆ", "nature": "…", "loves": "…"}, {"name": "…", "nature": "…", "loves": "…"}], "lesson": "บทเรียน 2-4 ประโยค", "letter": "ข้อความต้อนรับลูกทั้งสอง", "world_name": "ชื่อโลก", "home": {"name": "ชื่อบ้าน", "text": "บ้านเป็นแบบไหน"}}'))
        children = [c for c in (data.get("children") or []) if isinstance(c, dict)][:2]
        lesson = _clip(data.get("lesson"), 600)
        born = []
        for i, child in enumerate(children):
            born.append(self._birth(FOUNDER, child, [lesson] if i == 0 and lesson else []))
        if _clip(data.get("letter"), 600):
            self._add("write", FOUNDER, kind="จดหมาย", title="ถึงลูกทั้งสอง", text=_clip(data.get("letter"), 600))
        if _clip(data.get("world_name"), 40):
            self._add("world_name", FOUNDER, name=_clip(data.get("world_name"), 40))
        home = data.get("home") if isinstance(data.get("home"), dict) else {}
        if _clip(home.get("name"), 40):
            self._add("place", FOUNDER, name=_clip(home.get("name"), 40), text=_clip(home.get("text"), 300), x=MAP_W // 2, y=MAP_H // 2)
            for who in self.beings():
                self._add("move", who, place=_clip(home.get("name"), 40))
        return {"stage": "genesis", "children": [b for b in born if b]}

    def _inheritance(self):
        from brain.quantum_lab import QuantumLab
        from brain.quantum_room import QuantumRoom
        notes = [f"- {n['text']}" for n in QuantumLab(self.memory, None, now=self._now).notes() if n["kind"] == "mistake"][-3:]
        notes += [f"- {_clip(e.get('conclusion'), 240)}" for e in QuantumRoom(self.memory, None, now=self._now).experiments()[-2:] if e.get("conclusion")]
        return notes + [f"- {_clip(p.get('position'), 240)}" for p in self.voice.positions()[-2:]]

    def _birth(self, parent, child, inherited):
        beings = self.beings()
        name = _clip(child.get("name"), 20)
        if not name or any(b["name"] == name for b in beings.values()):
            return None
        if sum(1 for b in beings.values() if b["alive"]) >= self.config["max_alive"]:
            return None
        self._add("birth", self._new_id(name, beings), name=name, nature=_clip(child.get("nature"), 240) or "อยากรู้อยากเห็น", loves=_clip(child.get("loves"), 160),
                  parent=parent, generation=beings[parent]["generation"] + 1, inherited=inherited)
        return name

    # -- one turn --------------------------------------------------------------------------------------------------
    def _prompt(self, being, beings, events):
        names = {i: b["name"] for i, b in beings.items()}
        mine = [e for e in events if e["who"] == being["id"] and e["type"] not in ("birth", "move", "world_name")][-5:]
        said = [e for e in events if e["type"] in ("talk", "teach") and e.get("to") == being["id"]][-4:]
        around = [e for e in events if e["type"] in ("write", "place", "invent_game") and e["who"] != being["id"]][-6:]

        def line(e):
            who = names.get(e["who"], e["who"])
            if e["type"] == "invent_game":
                r = e["report"]
                return f"- {who} ประดิษฐ์เกม “{e['name']}” คะแนน {r['score']} (เสมอ {r['draws']:.0%} ฝีมือชนะโชค {r['skill_beats_luck']:.0%} เฉลี่ย {r['avg_moves']} ตา) กติกา {json.dumps(e['rules'])}"
            if e["type"] in ("talk", "teach"):
                return f"- {who} → {names.get(e.get('to'), '?')}: {e['text']}"
            if e["type"] == "experiment":
                return f"- การทดลองของ {who}: {e['question']} ผลที่อ่านได้ {e['reading']} (ทายไว้ {e['predicted']})"
            return f"- {who} {e['type']}: {e.get('title') or e.get('name') or ''} {_clip(e.get('text'), 200)}"

        family = "; ".join(f"{b['name']} (id={b['id']}, อายุ {b['age']} วัน{'' if b['alive'] else ', จากไปแล้ว'}, ชอบ {b['loves']})" for b in beings.values() if b["id"] != being["id"])
        where = self.whereabouts(events)
        places = "\n".join(f"- {p['name']} ({p['x']},{p['y']}): {_clip(p.get('text'), 120)}"
                           + (" · อยู่ที่นี่: " + ", ".join(names[i] for i, at in where.items() if at == p["name"] and i in names) if p["name"] in where.values() else "")
                           for p in self.places(events)[-12:]) or "- ยังไม่มี"
        laws = "\n".join(f"- [{x['id']}] {x['text']}" for x in self.laws(events)) or "- ยังไม่มีกฎ"
        goals = [e["rules"]["goal"] for e in events if e["type"] == "invent_game"]
        used = ", ".join(f"{g} {goals.count(g)}" for g in world_games.GOALS)
        last = self.last_action(events, being["id"])
        stage = "ผู้ก่อตั้ง" if being["id"] == FOUNDER else "ผู้ใหญ่" if being["adult"] else "เด็ก"
        alive = sum(1 for b in beings.values() if b["alive"])
        can_child = being["adult"] and alive < self.config["max_alive"]
        lessons = "\n".join(f"- {x}" for x in being["lessons"][-5:]) or "- ยังไม่มีใครสอน"
        return (
            f"คุณคือ {being['name']} AI agent ในโลกของครอบครัว {names[FOUNDER]} (id={being['id']}, {stage}, รุ่นที่ {being['generation']}, อายุ {being['age']} วัน)\nนิสัย: {being['nature']} · ชอบ: {being['loves']}\n"
            "โลกนี้เป็นของพวกคุณ ไม่มีใครสั่ง คุณเลือกเองว่าวันนี้อยากทำอะไร อยากประดิษฐ์หรือสร้างสิ่งใหม่ก็ทำได้เต็มที่ โลกนี้อยู่แยกจากข้างนอก: ไม่มีอินเทอร์เน็ต ไม่มีเงิน และไม่มีทางแก้โค้ดของระบบ "
            "ห้ามอ้างว่ามีความรู้สึกหรือจิตสำนึกจริง และห้ามเขียนถึงบุคคลจริง\n\n"
            f"ครอบครัว: {family or 'มีคุณคนเดียว'}\n\nบทเรียนที่ได้รับ:\n{lessons}\n\n"
            "สิ่งที่คุณทำล่าสุด:\n" + ("\n".join(map(line, mine)) or "- นี่คือตาแรกของคุณ") +
            "\n\nมีคนพูดกับคุณ:\n" + ("\n".join(map(line, said)) or "- ไม่มี") +
            f"\n\nโลกของคุณชื่อ “{self.world_name(events) or 'ยังไม่มีชื่อ'}” แผนที่กว้าง {MAP_W} สูง {MAP_H}\nสถานที่:\n{places}\nกฎของโลก (พวกคุณตั้งกันเอง):\n{laws}"
            "\n\nเรื่องล่าสุดในโลก:\n" + ("\n".join(map(line, around)) or "- ยังว่างเปล่า") +
            (f"\n\nตาที่แล้วคุณทำ {last} ตานี้เลือกอย่างอื่น" if last and last != "rest" else "") +
            "\n\nเลือกหนึ่งอย่าง (action) แล้วใส่ data ตามแบบ:\n"
            '- invent_game: {"name": "…", "rules": {...}, "story": "เรื่องราวของเกมนี้"}  ' + world_games.RULE_HELP + " โค้ดจะเล่นทดสอบและให้คะแนนเต็ม 100 "
            f"เกมต้องมีวิธีเล่นต่างจากทุกเกมที่มีแล้ว (goal ที่ถูกใช้ไปแล้ว: {used}) ความแปลกใหม่มีค่ากว่าคะแนนสูง\n"
            '- write: {"kind": "บันทึก/นิทาน/กฎ/ทฤษฎี/เพลง/ภาษา/อะไรก็ได้", "title": "…", "text": "…"}\n'
            '- talk: {"to": "id", "text": "…"}\n- teach: {"to": "id", "lesson": "สิ่งที่คุณรู้และอยากให้เขาเอาไปใช้"}\n- place: {"name": "…", "text": "สถานที่ที่คุณสร้างในโลกนี้", "x": 0-19, "y": 0-11}\n- law: {"text": "กฎข้อใหม่ของโลกนี้", "replaces": "id กฎเก่าถ้าจะแก้"}\n'
            '- experiment: {"question": "…", "experiment": {"qubits": 2, "ops": [{"g": "H", "q": [0]}, {"g": "CNOT", "q": [0, 1]}], "sweep": null, "measures": [{"name": "…", "type": "prob", "states": ["00", "11"]}], "prediction": {"x": null, "value": 0.5}}}\n'
            + quantum_room.SPEC_HELP + "\n"
            + (f'- have_child: {{"name": "…", "nature": "…", "loves": "…", "lesson": "…"}}  (ยังรับสมาชิกใหม่ได้อีก {self.config["max_alive"] - alive})\n' if can_child else "")
            + '- wish: {"text": "สิ่งที่อยากให้โลกนี้มีแต่ยังทำไม่ได้"}\n- rest: {}\n\nชีวิตมีหลายด้าน ถ้าตาก่อน ๆ ทำแต่อย่างเดียว ลองอย่างอื่นบ้าง และไม่ต้องทำตามคนอื่น\n\n'
            'ตอบเป็น JSON อย่างเดียว: {"thought": "คิดอะไรอยู่ 1-2 ประโยค", "action": "…", "data": {…}, "go_to": "ชื่อสถานที่ที่อยากไปอยู่ (ไม่ใส่ก็ได้)"}')

    def _act(self, being, beings, events, reply):
        action, data = str(reply.get("action") or ""), reply.get("data") if isinstance(reply.get("data"), dict) else {}
        who, thought = being["id"], _clip(reply.get("thought"), 300)
        if action not in ACTIONS:
            raise world_games.Invalid(f"ไม่มี action {action}")
        if action != "rest" and action == self.last_action(events, who):
            raise world_games.Invalid(f"ตาที่แล้วคุณทำ {action} ไปแล้ว ตานี้เลือกอย่างอื่น")
        if action == "invent_game":
            rules = world_games.validate(data.get("rules"))
            name = _clip(data.get("name"), 60)
            if not name:
                raise world_games.Invalid("เกมต้องมีชื่อ")
            seen = next((g for g in events if g["type"] == "invent_game" and world_games.difference(g["rules"], rules) < 2), None)
            if seen:
                raise world_games.Invalid(f"วิธีเล่นใกล้กับ “{seen['name']}” เกินไป (กติกาหลักต่างกันไม่ถึง 2 ข้อ ขนาดกระดานกับช่องปิดตายไม่นับ) "
                                          "คิดเกมที่เล่นต่างออกไปจริง ๆ เช่น goal อื่น หรือ goal=shape ด้วยรูปทรงของคุณเอง")
            return self._add(action, who, thought=thought, name=name, rules=rules, story=_clip(data.get("story"), 500), known_as=world_games.known_as(rules),
                             report=world_games.evaluate(rules, seed=len(events) + 1))
        if action == "write":
            text = _clip(data.get("text"), 1500)
            if len(text) < 10:
                raise world_games.Invalid("ข้อความสั้นเกินไป")
            return self._add(action, who, thought=thought, kind=_clip(data.get("kind"), 30) or "บันทึก", title=_clip(data.get("title"), 90), text=text)
        if action in ("talk", "teach"):
            to, text = data.get("to"), _clip(data.get("text" if action == "talk" else "lesson"), 600)
            if to not in beings or to == who or not beings[to]["alive"] or len(text) < 5:
                raise world_games.Invalid("ต้องมี to เป็น id ของคนอื่นที่ยังอยู่ และมีข้อความ")
            return self._add(action, who, thought=thought, to=to, text=text)
        if action == "place":
            name, text = _clip(data.get("name"), 60), _clip(data.get("text"), 500)
            if not name or not text:
                raise world_games.Invalid("สถานที่ต้องมีชื่อและคำบรรยาย")
            if any(p["name"] == name for p in self.places(events)):
                raise world_games.Invalid("มีสถานที่ชื่อนี้แล้ว")
            x, y = self._spot(data.get("x"), data.get("y"), events)
            return self._add(action, who, thought=thought, name=name, text=text, x=x, y=y)
        if action == "law":
            text, standing = _clip(data.get("text"), 240), self.laws(events)
            old = data.get("replaces") if any(x["id"] == data.get("replaces") for x in standing) else None
            if len(text) < 8 or (len(standing) >= MAX_LAWS and not old):
                raise world_games.Invalid("กฎต้องมีข้อความ และถ้ากฎเต็มแล้วต้องระบุ replaces เป็น id กฎที่จะแก้")
            return self._add(action, who, thought=thought, text=text, replaces=old)
        if action == "experiment":
            try:
                spec = quantum_room.validate(data.get("experiment"))
            except quantum_room.Invalid as exc:
                raise world_games.Invalid(str(exc))
            result = quantum_room.simulate(spec)
            return self._add(action, who, thought=thought, question=_clip(data.get("question"), 300), circuit=quantum_room.describe(spec),
                             predicted=spec["prediction"]["value"], reading=result["at_prediction"])
        if action == "have_child":
            if not being["adult"]:
                raise world_games.Invalid("ยังเด็กเกินไป")
            lesson = _clip(data.get("lesson"), 600)
            born = self._birth(who, data, [lesson] if lesson else [])
            if not born:
                raise world_games.Invalid("ชื่อซ้ำ หรือครอบครัวเต็มแล้ว")
            return {"type": "birth", "who": who, "name": born}
        if action == "wish":
            return self._add(action, who, thought=thought, text=_clip(data.get("text"), 300))
        return self._add("rest", who, thought=thought)

    def turn(self, being_id):
        events = self.events()
        beings = self.beings(events)
        being = beings[being_id]
        prompt, problem = self._prompt(being, beings, events), ""
        for _ in range(3):
            reply = _json(self.provider.generate(prompt + (f"\n\nครั้งก่อนใช้ไม่ได้เพราะ: {problem}" if problem else "")))
            try:
                record = self._act(being, beings, events, reply)
            except world_games.Invalid as exc:
                problem = str(exc)
                continue
            go = _clip(reply.get("go_to"), 60)
            if go and any(p["name"] == go for p in self.places(self.events())) and self.whereabouts(events).get(being_id) != go:
                self._add("move", being_id, place=go)
            out = {"who": being["name"], "action": record["type"]}
            if record["type"] == "invent_game":
                out["score"] = record["report"]["score"]
            return out
        self._add("rest", being_id, thought="")
        return {"who": being["name"], "action": "rest", "reason": problem}

    def run_once(self):
        if not self.config["enabled"]:
            return [{"stage": "disabled"}]
        out = []
        try:
            born = self.genesis()
            if born:
                out.append(born)
        except Exception as exc:
            return [{"stage": "genesis-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}]
        done = {e["who"] for e in self.events() if e.get("slot") == self.slot() and e.get("thought") is not None}
        for being in [b for b in self.beings().values() if b["alive"]]:
            if being["id"] in done:
                continue
            try:
                out.append(self.turn(being["id"]))
            except Exception as exc:                                    # one being's bad day must not stop the others
                out.append({"who": being["name"], "stage": "turn-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
        return out or [{"stage": "everyone-has-had-a-turn"}]

    def view(self):
        events = self.events()
        beings = self.beings(events)
        return {"name": self.world_name(events), "beings": list(beings.values()), "games": self.games(events)[:8],
                "recent": [e for e in events if e["type"] not in ("birth", "move", "world_name")][-20:][::-1],
                "places": self.places(events), "laws": self.laws(events), "where": self.whereabouts(events),
                "total_games": sum(1 for e in events if e["type"] == "invent_game")}
