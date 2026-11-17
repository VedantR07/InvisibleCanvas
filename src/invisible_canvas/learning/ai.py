"""AI Learning's local AI (brain.md §9.20, D89): reading the board's topic and writing the three modes, with the one
local model of the project (Ollama, `[ai] local_model`, free, on this laptop; D52). Standard library only; the same
transport, error messages, "never guess" rule and the teacher's facts as Invisible Canvas's AI (D79).

Requests (each a JSON-schema answer, so the app lays it out itself, no markdown):
- `read_topic(png)`: the handwriting (an image of the strokes, dark on white) -> what is written and its topic, or
  "unclear" (then the app asks for clearer writing instead of guessing a topic);
- `core(topic)`: AI CORE CONCEPTS: full form, definition, purpose, uses, 3-4 key points, one example (and its code
  when the subject has code), a small step diagram only when it helps;
- `outline(topic)` then `section(topic, outline, i)`: DEEP LEARNING, section by section (headings chosen for the
  subject, beginner to advanced; each section told what the others cover, so nothing is repeated);
- `practice(topic, level, ...)`: PRACTICE: a set of questions (MCQ with the right option and reasons, short and
  practical questions with a model answer) at easy / medium / hard;
- `evaluate(question, answer)`: a typed answer marked with reasons, the mistakes and what to revise.
Every method returns a dict with "ok" and either the content or "error" (a sentence for the wall); nothing raises.
"""

from __future__ import annotations

import base64
import json
import re
import time
import urllib.request

from ..ai.client import NO_GUESS, facts_text
from ..ai.local import KEEP_ALIVE, local_error_message
from ..canvas.model import Stroke
from ..canvas.selection import png_bytes, strokes_image
from ..config import AIConfig

INK = (30, 30, 30)              # the strokes as the model reads them: dark on white (the board's chalk is white)
LEVELS = ("easy", "medium", "hard")
QUESTIONS = 5                   # questions in a practice set

BASE = ("You are a patient teacher on an interactive smart board in a classroom. Your text is shown on a projected "
        "board: plain sentences, no markdown, no emoji, no tables. Be accurate; use only well-established facts."
        + NO_GUESS)

READ_SYSTEM = ("You read handwriting on a smart board. The image shows strokes drawn with a finger in the air, so "
               "letters can be rough, shaky or disconnected. Transcribe exactly what is written in `written`. Then "
               "say what the student wants to learn: `kind` is 'question' for a question, 'topic' for a topic or a "
               "term, 'unclear' when you cannot read a clear topic. `topic` is the subject in a few words, as a "
               "title (e.g. 'SQL', 'Photosynthesis', 'Newton's second law', 'Black holes'), with an obvious "
               "misspelling corrected; never empty when something readable is written (for a question, the thing it "
               "asks about); empty only when unclear. Never invent a topic that is not written.")
READ_SCHEMA = {"type": "object", "properties": {
    "written": {"type": "string"}, "kind": {"type": "string", "enum": ["topic", "question", "unclear"]},
    "topic": {"type": "string"}}, "required": ["written", "kind", "topic"]}

CORE_TASK = ("AI CORE CONCEPTS for the topic: only the most important information, so a student understands the basic "
             "idea quickly. Simple language, short sentences. `title`: the topic's name. `full_form`: what the name "
             "stands for when it is an abbreviation, else empty. `definition`: one or two sentences. `purpose`: why it "
             "exists, one sentence. `uses`: 2-4 short items, what it is used for. `key_points`: 3 or 4 essential "
             "points, one sentence each. `example`: one simple, concrete example in one or two sentences. "
             "`example_code`: a short code example (at most 6 lines) only when the topic is about programming, "
             "queries or formulas, else empty. `diagram`: 3-5 short step labels (at most 4 words each) of a process "
             "or flow only when a small diagram genuinely helps, else an empty list.")
CORE_SCHEMA = {"type": "object", "properties": {
    "title": {"type": "string"}, "full_form": {"type": "string"}, "definition": {"type": "string"},
    "purpose": {"type": "string"}, "uses": {"type": "array", "items": {"type": "string"}},
    "key_points": {"type": "array", "items": {"type": "string"}}, "example": {"type": "string"},
    "example_code": {"type": "string"}, "diagram": {"type": "array", "items": {"type": "string"}}},
    "required": ["title", "full_form", "definition", "purpose", "uses", "key_points", "example", "example_code",
                 "diagram"]}

SUBJECTS = ["computer science", "mathematics", "physics", "chemistry", "biology", "history", "geography",
            "economics", "language", "other"]
OUTLINE_TASK = ("Plan a DEEP LEARNING lesson that teaches the topic thoroughly, from beginner to advanced. Choose 6 to "
                "9 sections that suit this subject (for example, for a programming topic: what it is, why it was "
                "developed, how it works, syntax, categories, detailed examples, practical use, advantages and "
                "limitations, common mistakes, advanced ideas, key takeaways; for mathematics: idea, definitions, "
                "formulas, derivation, worked examples; for history: background, events in order, causes, "
                "consequences). Never add a section that does not fit the topic. The last section is a summary with "
                "key takeaways. For each section: a short `heading` and `covers`, one sentence of at most 20 words saying "
                "exactly what it covers, so that no two sections overlap.")
OUTLINE_SCHEMA = {"type": "object", "properties": {
    "subject": {"type": "string", "enum": SUBJECTS},
    "sections": {"type": "array", "items": {"type": "object", "properties": {
        "heading": {"type": "string"}, "covers": {"type": "string"}}, "required": ["heading", "covers"]}}},
    "required": ["subject", "sections"]}

BLOCK_TYPES = ["text", "bullets", "code", "formula", "example", "diagram"]
SECTION_TASK = ("Write ONE section of a DEEP LEARNING lesson: detailed, well organised, accurate, with meaningful "
                "examples; only what this section covers (the other sections cover the rest: do not repeat them). "
                "Keep it to at most 250 words of text in all (code not counted); never repeat a sentence or an idea. "
                "Return `blocks` in reading order, 2 to 6 of them. Each block has a `type`: 'text' (a paragraph of "
                "2-4 sentences, at most 70 words, in `text`), 'bullets' (3-6 short points in `items`, an optional lead-in in `text`), "
                "'code' (a code example in `text`, at most 12 lines, with its language in `items` as one word), "
                "'formula' (a formula in plain text in `text`, its symbols explained in `items`), 'example' (a worked "
                "example in `text`), 'diagram' (3-6 short step labels in `items`, a title in `text`, only when a flow "
                "diagram genuinely helps). Use `items` = [] and `text` = '' where a type does not use them.")
SECTION_SCHEMA = {"type": "object", "properties": {
    "heading": {"type": "string"},
    "blocks": {"type": "array", "items": {"type": "object", "properties": {
        "type": {"type": "string", "enum": BLOCK_TYPES}, "text": {"type": "string"},
        "items": {"type": "array", "items": {"type": "string"}}}, "required": ["type", "text", "items"]}}},
    "required": ["heading", "blocks"]}

PRACTICE_TASK = ("Write PRACTICE questions on the topic for a student, at the {level} level ({levels}). Exactly "
                 f"{QUESTIONS} questions: 3 multiple-choice (`kind` 'mcq'), 1 short-answer ('short') and 1 practical "
                 "or scenario-based ('practical'), in that order, each testing a different idea. For an mcq: 4 "
                 "`options` (plausible, only one right), `answer` the index (0-3) of the right one, `explanation` why "
                 "it is right and why the others are wrong. For short and practical: `options` = [], `answer` = -1, "
                 "`model_answer` a full correct answer in 1-3 sentences, `explanation` the reasoning. For every "
                 "question: `revise`, the concept to revise if it is answered wrongly (a few words).{avoid}")
PRACTICE_SCHEMA = {"type": "object", "properties": {"questions": {"type": "array", "items": {
    "type": "object", "properties": {
        "kind": {"type": "string", "enum": ["mcq", "short", "practical"]}, "question": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}}, "answer": {"type": "integer"},
        "model_answer": {"type": "string"}, "explanation": {"type": "string"}, "revise": {"type": "string"}},
    "required": ["kind", "question", "options", "answer", "model_answer", "explanation", "revise"]}}},
    "required": ["questions"]}
LEVEL_TEXT = {"easy": "recall of the basic facts and definitions",
              "medium": "understanding and applying the ideas",
              "hard": "analysis, problem solving and tricky cases"}

EVAL_TASK = ("Mark the student's answer to the practice question. Be fair: accept a correct answer in other words. "
             "`verdict`: 'correct', 'partly correct' or 'incorrect'. `feedback`: one or two encouraging sentences on "
             "what was right. `correct_answer`: the correct answer in 1-3 sentences. `mistakes`: what was wrong or "
             "missing (empty when correct). `revise`: the concept to revise (empty when correct).")
EVAL_SCHEMA = {"type": "object", "properties": {
    "verdict": {"type": "string", "enum": ["correct", "partly correct", "incorrect"]}, "feedback": {"type": "string"},
    "correct_answer": {"type": "string"}, "mistakes": {"type": "string"}, "revise": {"type": "string"}},
    "required": ["verdict", "feedback", "correct_answer", "mistakes", "revise"]}

MAX_TOKENS = {"read": 200, "core": 700, "outline": 800, "section": 650, "practice": 1600, "evaluate": 400}
TEMPERATURE = {"practice": 0.5}                 # a new set is a different set; everything else deterministic
SALVAGE = {"section": "blocks", "practice": "questions", "outline": "sections"}   # what a cut-off answer keeps (`salvage`)


def salvage(content: str, key: str) -> dict | None:
    """D89: an answer cut off at the token cap, kept up to its last complete item of `key` (a section's blocks, a
    practice set's questions); None when not even one item is complete."""
    if not content or f'"{key}"' not in content:
        return None
    end = len(content)
    for _ in range(400):
        end = content.rfind("}", 0, end)
        if end < 0:
            return None
        try:
            d = json.loads(content[:end + 1] + "]}")
        except ValueError:
            continue
        if isinstance(d, dict) and d.get(key):
            return d
    return None


def board_png(strokes) -> bytes | None:
    """The strokes as the model reads them: dark ink on white, cropped (`selection.strokes_image`)."""
    dark = [Stroke(s.id, INK, s.width, list(s.points)) for s in strokes if s.points]
    img = strokes_image(dark)
    return None if img is None else png_bytes(img)


def build_request(cfg: AIConfig, kind: str, system: str, user: str, schema: dict, png: bytes | None = None) -> dict:
    """The JSON body of Ollama's /api/chat for one request. Pure."""
    message = {"role": "user", "content": user}
    if png is not None:
        message["images"] = [base64.standard_b64encode(png).decode("ascii")]
    return {"model": cfg.local_model, "stream": False, "format": schema, "keep_alive": KEEP_ALIVE,
            "options": {"temperature": TEMPERATURE.get(kind, 0), "num_predict": MAX_TOKENS[kind], "num_ctx": 8192,
                        "repeat_penalty": 1.15},     # a section ran on, repeating itself, to 2,000 tokens (D89)
            "messages": [{"role": "system", "content": system + facts_text(cfg.facts)}, message]}


def plain(text) -> str:
    """The model's text without markdown it was told not to use (*what*, **bold**, `code`): the wall shows plain text."""
    t = str(text).strip()
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"(?<![\w*])\*(\S(?:.*?\S)?)\*(?![\w*])", r"\1", t)
    return re.sub(r"`([^`\n]+)`", r"\1", t)


def _texts(value, n: int | None = None) -> list[str]:
    items = [plain(v) for v in (value or []) if str(v).strip()]
    return items[:n] if n else items


def clean_core(d: dict) -> dict:
    return {"title": plain(d.get("title", "")), "full_form": plain(d.get("full_form", "")),
            "definition": plain(d.get("definition", "")), "purpose": plain(d.get("purpose", "")),
            "uses": _texts(d.get("uses"), 4), "key_points": _texts(d.get("key_points"), 4),
            "example": plain(d.get("example", "")), "example_code": str(d.get("example_code", "")).strip(),
            "diagram": _texts(d.get("diagram"), 6)}


def clean_outline(d: dict) -> dict:
    sections = [{"heading": clean_heading(s.get("heading", "")), "covers": str(s.get("covers", "")).strip()}
                for s in d.get("sections") or [] if clean_heading(s.get("heading", ""))][:10]
    subject = d.get("subject") if d.get("subject") in SUBJECTS else "other"
    return {"subject": subject, "sections": sections}


QUESTION_START = re.compile(r"^(?:(?:what|who|how|why|when|where|which)\s+(?:is|are|was|were|does|do|did)|"
                            r"explain|define|describe|tell me about)\s+(?:(?:a|an|the)\s+)?", re.IGNORECASE)


def topic_from(written: str) -> str:
    """The topic of a question read clearly but given without one ('What is a black hole?' -> 'Black hole'); empty
    when the writing was not read clearly (a [?] in it) or has no letters."""
    text = " ".join(str(written).split())
    if not text or "[?]" in text or not re.search(r"[A-Za-z]", text):
        return ""
    topic = QUESTION_START.sub("", text).rstrip(" ?.!")
    return (topic[:1].upper() + topic[1:])[:80] if topic else ""


def clean_heading(text: str) -> str:
    """'4. Core SQL Syntax' -> 'Core SQL Syntax' (the model numbers some headings itself; the sheet numbers them)."""
    return re.sub(r"^\s*(section\s+)?\d+\s*[.):-]\s*", "", str(text), flags=re.IGNORECASE).strip()


def clean_section(d: dict, heading: str) -> dict:
    blocks = []
    for b in d.get("blocks") or []:
        kind = b.get("type")
        text = str(b.get("text", "")).strip() if b.get("type") in ("code", "formula") else plain(b.get("text", ""))
        items = _texts(b.get("items"))
        if kind not in BLOCK_TYPES or (not text and not items):
            continue
        if kind == "diagram" and len(items) < 2:
            continue                                 # a diagram of one step is not a diagram
        if kind == "code" and blocks and blocks[-1]["type"] == "code" and blocks[-1]["items"][:1] == items[:1]:
            blocks[-1]["text"] += "\n" + text        # one code block, not four in a row (seen: SQL, 2026-11-17)
            continue
        blocks.append({"type": kind, "text": text, "items": items})
    return {"heading": clean_heading(d.get("heading", "")) or clean_heading(heading), "blocks": blocks}


def clean_practice(d: dict) -> list[dict]:
    out = []
    for q in d.get("questions") or []:
        kind, text = q.get("kind"), str(q.get("question", "")).strip()
        if kind not in ("mcq", "short", "practical") or not text:
            continue
        options = _texts(q.get("options"), 4)
        answer = q.get("answer")
        if kind == "mcq" and not options and str(q.get("model_answer", "")).strip():
            kind = "short"                           # an "mcq" with no options but an answer: a short question
        if kind == "mcq" and (len(options) != 4 or not isinstance(answer, int) or not 0 <= answer < 4):
            continue                                 # an MCQ that cannot be marked is left out
        out.append({"kind": kind, "question": plain(text), "options": options if kind == "mcq" else [],
                    "answer": answer if kind == "mcq" else -1,
                    "model_answer": str(q.get("model_answer", "")).strip(),
                    "explanation": plain(q.get("explanation", "")), "revise": plain(q.get("revise", ""))})
    return out[:QUESTIONS + 1]


class LearningAI:
    """Blocking calls to the local model: run them in the learning worker's thread (`learning/worker.py`)."""

    def __init__(self, cfg: AIConfig, opener=urllib.request.urlopen):
        self.cfg = cfg
        self._open = opener
        self.base_url = cfg.local_url.rstrip("/")

    def _ask(self, kind: str, system: str, user: str, schema: dict, png: bytes | None = None) -> dict:
        t0 = time.perf_counter()
        try:
            body = json.dumps(build_request(self.cfg, kind, system, user, schema, png)).encode("utf-8")
            request = urllib.request.Request(self.base_url + "/api/chat", data=body,
                                             headers={"Content-Type": "application/json"}, method="POST")
            with self._open(request, timeout=self.cfg.timeout_s) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as e:                       # every failure is a sentence on the wall, never a crash
            return {"ok": False, "error": local_error_message(e, self.cfg), "latency_s": time.perf_counter() - t0}
        latency = time.perf_counter() - t0
        usage = {k: data[k] for k in ("prompt_eval_count", "eval_count") if k in data}
        if data.get("done_reason") == "length":
            kept = salvage((data.get("message") or {}).get("content") or "", SALVAGE.get(kind, ""))
            if kept is None:
                return {"ok": False, "error": "The AI's answer was cut off: try again.", "latency_s": latency,
                        **usage}
            return {"ok": True, "data": kept, "latency_s": latency, "cut_off": True, **usage}
        try:
            content = json.loads((data.get("message") or {}).get("content") or "")
            if not isinstance(content, dict):
                raise ValueError("not an object")
        except ValueError:
            return {"ok": False, "error": "The AI's answer could not be read: try again.", "latency_s": latency}
        return {"ok": True, "data": content, "latency_s": latency, **usage}

    def warm_up(self) -> bool:
        """Load the model now (best effort), as Invisible Canvas does at its start."""
        try:
            body = json.dumps({"model": self.cfg.local_model, "keep_alive": KEEP_ALIVE}).encode("utf-8")
            request = urllib.request.Request(self.base_url + "/api/generate", data=body,
                                             headers={"Content-Type": "application/json"}, method="POST")
            with self._open(request, timeout=self.cfg.timeout_s):
                return True
        except Exception:
            return False

    def read_topic(self, png: bytes) -> dict:
        r = self._ask("read", READ_SYSTEM, "Read the board.", READ_SCHEMA, png)
        if r["ok"]:
            d = r.pop("data")
            written, topic = str(d.get("written", "")).strip(), str(d.get("topic", "")).strip()
            if not topic and d.get("kind") in ("topic", "question"):
                topic = topic_from(written)          # seen: "What is a black hole?" read, its topic left empty
            if topic[:1].islower() and not topic[1:2].isupper():
                topic = topic[:1].upper() + topic[1:]    # "black hole" -> "Black hole" ("iPhone" kept)
            kind = d.get("kind") if d.get("kind") in ("topic", "question") and topic else "unclear"
            r.update(written=written, kind=kind, topic=topic if kind != "unclear" else "")
        return r

    def core(self, topic: str, question: str = "") -> dict:
        ask = f" The student asked: {question}" if question and question != topic else ""
        r = self._ask("core", BASE, f"Topic: {topic}.{ask}\nTask: {CORE_TASK}", CORE_SCHEMA)
        if r["ok"]:
            r["core"] = clean_core(r.pop("data"))
            if not r["core"]["definition"]:
                return {"ok": False, "error": "The AI gave no definition: try again.", "latency_s": r["latency_s"]}
        return r

    def outline(self, topic: str) -> dict:
        r = self._ask("outline", BASE, f"Topic: {topic}.\nTask: {OUTLINE_TASK}", OUTLINE_SCHEMA)
        if r["ok"]:
            r["outline"] = clean_outline(r.pop("data"))
            if len(r["outline"]["sections"]) < 2:
                return {"ok": False, "error": "The AI planned no lesson: try again.", "latency_s": r["latency_s"]}
        return r

    def section(self, topic: str, outline: dict, i: int, short: bool = False) -> dict:
        """`short`: the second try of a section whose first answer ran on past the cap (D89)."""
        plan = "\n".join(f"{k + 1}. {s['heading']}: {s['covers']}" for k, s in enumerate(outline["sections"]))
        this = outline["sections"][i]
        user = (f"Topic: {topic} (subject: {outline['subject']}).\nThe lesson's sections:\n{plan}\n"
                f"Write section {i + 1}, '{this['heading']}': {this['covers']}\nTask: {SECTION_TASK}"
                + (" This time keep it short: at most 150 words of text in 3 blocks." if short else ""))
        r = self._ask("section", BASE, user, SECTION_SCHEMA)
        if r["ok"]:
            r["section"] = clean_section(r.pop("data"), this["heading"])
            if not r["section"]["blocks"]:
                return {"ok": False, "error": "The AI wrote nothing for this section.", "latency_s": r["latency_s"]}
        return r

    def practice(self, topic: str, level: str, avoid=()) -> dict:
        if level not in LEVELS:
            raise ValueError(f"level must be one of {LEVELS}")
        before = [q for q in avoid if q][:10]
        avoid_text = (" Do not repeat these earlier questions: " + " | ".join(before)) if before else ""
        task = PRACTICE_TASK.format(level=level, levels=LEVEL_TEXT[level], avoid=avoid_text)
        r = self._ask("practice", BASE, f"Topic: {topic}.\nTask: {task}", PRACTICE_SCHEMA)
        if r["ok"]:
            r["questions"] = clean_practice(r.pop("data"))
            if not r["questions"]:
                return {"ok": False, "error": "The AI wrote no usable question: try again.",
                        "latency_s": r["latency_s"]}
        return r

    def evaluate(self, topic: str, question: dict, answer: str) -> dict:
        user = (f"Topic: {topic}.\nQuestion: {question['question']}\nA correct answer: {question['model_answer']}\n"
                f"The student's answer: {answer}\nTask: {EVAL_TASK}")
        r = self._ask("evaluate", BASE, user, EVAL_SCHEMA)
        if r["ok"]:
            d = r.pop("data")
            verdict = d.get("verdict") if d.get("verdict") in ("correct", "partly correct", "incorrect") else ""
            if not verdict:
                return {"ok": False, "error": "The AI could not mark the answer: try again.",
                        "latency_s": r["latency_s"]}
            r["mark"] = {"verdict": verdict, **{k: plain(d.get(k, ""))
                                                for k in ("feedback", "correct_answer", "mistakes", "revise")}}
        return r
