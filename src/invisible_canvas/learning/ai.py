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

import json
import os
import re
import urllib.request

from ..ai.client import NO_GUESS, facts_text
from ..ai.env import EnvSettings
from ..ai.provider import AIProvider
from ..canvas.model import Stroke
from ..canvas.selection import png_bytes, strokes_image
from ..config import AIConfig
from . import research as web

INK = (30, 30, 30)              # the strokes as the model reads them: dark on white (the board's chalk is white)
LEVELS = ("easy", "medium", "hard")
QUESTIONS = 5                   # questions in a practice set

BASE = ("You are a patient teacher on an interactive smart board in a classroom. Your text is shown on a projected "
        "board: plain sentences, no markdown, no emoji, no tables. Be accurate; use only well-established facts. "
        "Your knowledge stops at a date: for a product, a version, an event or a person that may be newer than what "
        "you know, say plainly that your information may be out of date instead of guessing its details."
        + NO_GUESS)


def _s(n: int) -> dict:
    """D92: a string the model cannot make longer than `n` characters (Ollama keeps maxLength: tested 2026-11-17)."""
    return {"type": "string", "maxLength": n}


def _list(item: dict, n: int) -> dict:
    return {"type": "array", "maxItems": n, "items": item}


READ_SYSTEM = ("You read handwriting on a smart board. The image shows strokes drawn with a finger in the air, so "
               "letters can be rough, shaky or disconnected. Transcribe exactly what is written in `written`. Then "
               "say what the student wants to learn: `kind` is 'question' for a question, 'topic' for a topic or a "
               "term, 'unclear' when you cannot read a clear topic. `topic` is the subject in a few words, as a "
               "title (e.g. 'SQL', 'Photosynthesis', 'Newton's second law', 'Black holes'), with an obvious "
               "misspelling corrected; never empty when something readable is written (for a question, the thing it "
               "asks about); empty only when unclear. Never invent a topic that is not written. `alternatives`: up "
               "to 3 other topics the handwriting could also be read as, most likely first, only when some letters "
               "are unclear; else an empty list.")
READ_SCHEMA = {"type": "object", "properties": {
    "written": _s(200), "kind": {"type": "string", "enum": ["topic", "question", "unclear"]},
    "topic": _s(80), "alternatives": _list(_s(80), 3)}, "required": ["written", "kind", "topic", "alternatives"]}

CORE_TASK = ("AI CORE CONCEPTS for the topic: only the most important information, so a student understands the basic "
             "idea quickly. Simple language, short sentences. `title`: the topic's name. `full_form`: what the name "
             "stands for when it is an abbreviation, else empty. `definition`: one or two sentences. `purpose`: why it "
             "exists, one sentence. `uses`: 2-4 short items, what it is used for. `key_points`: 3 or 4 essential "
             "points, one sentence each. `example`: one simple, concrete example in one or two sentences. "
             "`example_code`: a short code example (at most 6 lines) only when the topic is about programming, "
             "queries or formulas, else empty. `diagram`: 3-5 short step labels (at most 4 words each) of a process "
             "or flow only when a small diagram genuinely helps, else an empty list. `caution`: one sentence when the "
             "topic may be newer than your knowledge or you are not sure of its facts, else empty.")
CORE_SCHEMA = {"type": "object", "properties": {
    "title": _s(80), "full_form": _s(120), "definition": _s(400), "purpose": _s(300), "uses": _list(_s(140), 4),
    "key_points": _list(_s(220), 4), "example": _s(400), "example_code": _s(500), "diagram": _list(_s(40), 5),
    "caution": _s(240)},
    "required": ["title", "full_form", "definition", "purpose", "uses", "key_points", "example", "example_code",
                 "diagram", "caution"]}

SUBJECTS = ["computer science", "mathematics", "physics", "chemistry", "biology", "history", "geography",
            "economics", "language", "technology", "other"]
# D92 (the user: wrong answers): asked for "iPhone 17 Pro Max" the model planned a lesson on Economics, twice in two,
# after choosing the subject first. The topic now comes first (`topic`, repeated), the subject last, and a plan
# whose sections do not name the topic is refused (`on_topic`) and asked again more strictly.
OUTLINE_TASK = ("Plan a DEEP LEARNING lesson about exactly this topic: {topic}. Every section is about {topic} itself, "
                "never about the wider field it belongs to. First repeat the topic in `topic`. Choose 6 to 9 sections "
                "that suit it, from beginner to advanced (for example, for a programming topic: what it is, why it was "
                "developed, how it works, syntax, categories, detailed examples, practical use, advantages and "
                "limitations, common mistakes, advanced ideas; for mathematics: idea, definitions, formulas, "
                "derivation, worked examples; for history: background, events in order, causes, consequences; for a "
                "product: what it is, its parts and features, how it works, how it compares, uses). Never add a "
                "section that does not fit the topic. The last section is a summary with key takeaways. For each "
                "section: a short `heading` and `covers`, one sentence of at most 20 words saying exactly what it "
                "covers, so that no two sections overlap. `subject`: the field the topic belongs to.")
STRICT = (" Your last plan was about the wider field, not the topic: every section heading must name {topic} or a "
          "part of it.")
OUTLINE_SCHEMA = {"type": "object", "properties": {
    "topic": _s(80),
    "sections": _list({"type": "object", "properties": {"heading": _s(60), "covers": _s(160)},
                       "required": ["heading", "covers"]}, 9),
    "subject": {"type": "string", "enum": SUBJECTS}},
    "required": ["topic", "sections", "subject"]}

BLOCK_TYPES = ["text", "bullets", "code", "formula", "example", "diagram"]
TEXT_MAX, ITEM_MAX = 800, 220
SECTION_TASK = ("Write ONE section of a DEEP LEARNING lesson: detailed, well organised, accurate, with meaningful "
                "examples; only what this section covers (the other sections cover the rest: do not repeat them). "
                "Keep it to at most 250 words of text in all (code not counted); never repeat a sentence or an idea. "
                "Return `blocks` in reading order, 2 to 6 of them. Each block has a `type`: 'text' (a paragraph of "
                "2-4 sentences, at most 70 words, in `text`), 'bullets' (3-6 short points in `items`, an optional "
                "lead-in in `text`), 'code' (a code example in `text`, at most 12 lines, with its language in "
                "`items` as one word), 'formula' (a formula in plain text in `text`, its symbols explained in "
                "`items`), 'example' (a worked example in `text`), 'diagram' (3-6 short step labels in `items`, a "
                "title in `text`, only when a flow diagram genuinely helps). Use `items` = [] and `text` = '' where a "
                "type does not use them.")
SECTION_SCHEMA = {"type": "object", "properties": {
    "heading": _s(80),
    "blocks": _list({"type": "object", "properties": {
        "type": {"type": "string", "enum": BLOCK_TYPES}, "text": _s(TEXT_MAX), "items": _list(_s(ITEM_MAX), 6)},
        "required": ["type", "text", "items"]}, 6)},
    "required": ["heading", "blocks"]}

PRACTICE_TASK = ("Write PRACTICE questions on the topic for a student, at the {level} level ({levels}). Exactly "
                 f"{QUESTIONS} questions: 3 multiple-choice (`kind` 'mcq'), 1 short-answer ('short') and 1 practical "
                 "or scenario-based ('practical'), in that order, each testing a different idea. For an mcq: 4 "
                 "`options` (plausible, only one right), `answer` the index (0-3) of the right one, `explanation` why "
                 "it is right and why the others are wrong. For short and practical: `options` = [], `answer` = -1, "
                 "`model_answer` a full correct answer in 1-3 sentences, `explanation` the reasoning. For every "
                 "question: `revise`, the concept to revise if it is answered wrongly (a few words).{avoid}")
PRACTICE_SCHEMA = {"type": "object", "properties": {"questions": _list({
    "type": "object", "properties": {
        "kind": {"type": "string", "enum": ["mcq", "short", "practical"]}, "question": _s(400),
        "options": _list(_s(160), 4), "answer": {"type": "integer"}, "model_answer": _s(500),
        "explanation": _s(500), "revise": _s(120)},
    "required": ["kind", "question", "options", "answer", "model_answer", "explanation", "revise"]}, QUESTIONS)},
    "required": ["questions"]}
LEVEL_TEXT = {"easy": "recall of the basic facts and definitions",
              "medium": "understanding and applying the ideas",
              "hard": "analysis, problem solving and tricky cases"}

EVAL_TASK = ("Mark the student's answer to the practice question. Be fair: accept a correct answer in other words. "
             "`verdict`: 'correct', 'partly correct' or 'incorrect'. `feedback`: one or two encouraging sentences on "
             "what was right. `correct_answer`: the correct answer in 1-3 sentences. `mistakes`: what was wrong or "
             "missing (empty when correct). `revise`: the concept to revise (empty when correct).")
EVAL_SCHEMA = {"type": "object", "properties": {
    "verdict": {"type": "string", "enum": ["correct", "partly correct", "incorrect"]}, "feedback": _s(300),
    "correct_answer": _s(500), "mistakes": _s(400), "revise": _s(160)},
    "required": ["verdict", "feedback", "correct_answer", "mistakes", "revise"]}

# D92: with the length limits a text can no longer run on, so the caps only stop a model that never closes its JSON
# D97: Web Research: an explanation of the student's query from the numbered web sources (Wikipedia)
RESEARCH_TASK = ("Explain this to a student using the numbered web sources above. Take the facts from the sources and "
                 "put the source's number in square brackets right after each fact taken from it, e.g. [1] or [2][3]; "
                 "use only the numbers 1 to {n}, never any other, and never name a source or a link that is not in "
                 "the list. You may add a little general knowledge to connect the ideas, without a number (it is the "
                 "AI's own knowledge, not the sources'). The excerpts are short extracts of articles, not the whole "
                 "articles: do not claim more than they say. `title`: the topic in a few words. `summary`: 2-4 clear "
                 "sentences. `points`: 3-6 key points, one sentence each. `disagreement`: one sentence naming the "
                 "numbers when the sources disagree or contradict each other, else empty.")
RESEARCH_NONE = ("No web sources could be used. Explain it to a student from your general knowledge, in simple "
                 "language, with no source numbers. `title`: the topic in a few words. `summary`: 2-4 clear sentences. "
                 "`points`: 3-6 key points, one sentence each. `disagreement`: empty.")
RESEARCH_SCHEMA = {"type": "object", "properties": {
    "title": _s(80), "summary": _s(700), "points": _list(_s(260), 6), "disagreement": _s(300)},
    "required": ["title", "summary", "points", "disagreement"]}

MAX_TOKENS = {"read": 250, "core": 800, "outline": 900, "section": 1100, "practice": 2000, "evaluate": 500,
              "research": 900}
TEMPERATURE = {"practice": 0.5}                 # a new set is a different set; everything else deterministic
SALVAGE = {"section": "blocks", "practice": "questions", "outline": "sections"}   # what a cut-off answer keeps (`salvage`)
STOP_WORDS = {"the", "and", "for", "what", "are", "how", "why", "does", "with", "its", "from", "into", "about", "this",
              "that", "explain", "define", "describe", "tell"}


def keywords(topic: str) -> set:
    """D92: the topic's own words (numbers kept: '17' in 'iPhone 17')."""
    return {w for w in re.findall(r"[a-z0-9]+", str(topic).lower()) if w not in STOP_WORDS and (len(w) >= 3 or w.isdigit())}


def _names(word: str, key: str) -> bool:
    """The same word, or one with a long common start (photosynthetic ~ photosynthesis; not iphone ~ economics)."""
    if word == key:
        return True
    if len(word) < 5 or len(key) < 5:
        return False
    common = len(os.path.commonprefix([word, key]))
    return common >= max(5, int(0.75 * min(len(word), len(key))))


def on_topic(outline: dict, topic: str) -> bool:
    """D92: at least a third of the sections name the topic (or a word of it)."""
    keys = keywords(topic)
    if not keys or not outline["sections"]:
        return True
    hits = 0
    for sec in outline["sections"]:
        words = set(re.findall(r"[a-z0-9]+", (sec["heading"] + " " + sec["covers"]).lower()))
        hits += any(_names(w, k) for w in words for k in keys)
    return hits * 3 >= len(outline["sections"])


def trim_cut(text: str, limit: int) -> str:
    """D92: a text the length limit cut in the middle of a sentence ends at its last full sentence."""
    t = str(text).strip()
    if len(t) < limit - 2 or t.endswith((".", "!", "?")):
        return t
    end = max(t.rfind(". "), t.rfind("! "), t.rfind("? "))
    return t[:end + 1] if end >= limit // 4 else t.rstrip(",;: ") + "..."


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


# D93: what the local model gets besides the request (Gemini ignores temperature on 3.6+ and has its own limits)
OLLAMA_OPTIONS = {"num_ctx": 8192, "repeat_penalty": 1.15}     # a section ran on, repeating itself (D89)
# D93: how long a cloud AI (Gemini, Groq: D94) may take per request before the next one answers instead (live 2026-11-18: reading 4.5 s,
# core 2.1 s when it answered; a hanging model ended only at the deadline)
CLOUD_TIMEOUT_S = {"read": 15.0, "core": 20.0, "outline": 20.0, "section": 25.0, "practice": 30.0, "evaluate": 15.0,
                   "research": 25.0}


# D94: Groq's gpt-oss writes "Light‑Dependent" (a non-breaking hyphen) and narrow no-break spaces, which the board's
# handwriting font (Ink Free, the titles) cannot draw: plain ones instead, in every text of every answer (`tidy`)
_PLAIN_CHARS = str.maketrans({"‑": "-", "‐": "-", " ": " ", " ": " "})


def tidy(value):
    """An answer with plain hyphens and spaces in all its texts (`_PLAIN_CHARS`), whichever AI wrote it."""
    if isinstance(value, str):
        return value.translate(_PLAIN_CHARS)
    if isinstance(value, list):
        return [tidy(v) for v in value]
    if isinstance(value, dict):
        return {k: tidy(v) for k, v in value.items()}
    return value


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
            "definition": trim_cut(plain(d.get("definition", "")), 400),
            "purpose": trim_cut(plain(d.get("purpose", "")), 300),
            "uses": _texts(d.get("uses"), 4), "key_points": [trim_cut(k, 220) for k in _texts(d.get("key_points"), 4)],
            "example": trim_cut(plain(d.get("example", "")), 400), "example_code": str(d.get("example_code", "")).strip(),
            "diagram": _texts(d.get("diagram"), 6), "caution": trim_cut(plain(d.get("caution", "")), 240)}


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
        text = (str(b.get("text", "")).strip() if b.get("type") in ("code", "formula")
                else trim_cut(plain(b.get("text", "")), TEXT_MAX))
        items = [trim_cut(t, ITEM_MAX) for t in _texts(b.get("items"))]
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
    """Blocking calls through the AI provider (D93, D94: Google Gemini, then Groq, then the local model):
    run them in the learning worker's thread (`learning/worker.py`). `provider`: an `ai.provider.AIProvider` (one per
    app); `opener`: a test's stand-in for Ollama, which then is the only AI asked."""

    def __init__(self, cfg: AIConfig, opener=None, provider=None, root=None, sources=None):
        self.cfg = cfg
        if sources is None:                              # D97: Wikipedia; a contact for its User-Agent if one is set
            contact = EnvSettings(root if root is not None else ".").get("RESEARCH_CONTACT", "")
            sources = (web.WikipediaSource(contact=contact),)
        self.sources = tuple(sources)
        if provider is None:
            env = EnvSettings(root if root is not None else ".", environ={"AI_PROVIDER": "ollama"}) \
                if opener is not None else None
            provider = AIProvider(cfg, env=env, opener=opener or urllib.request.urlopen, root=root)
        self.provider = provider

    def _ask(self, kind: str, system: str, user: str, schema: dict, png: bytes | None = None) -> dict:
        r = self.provider.chat(kind, system + facts_text(self.cfg.facts), user, schema, png, MAX_TOKENS[kind],
                               ollama_options=OLLAMA_OPTIONS | {"temperature": TEMPERATURE.get(kind, 0)},
                               cloud_timeout_s=CLOUD_TIMEOUT_S[kind])
        base = {"latency_s": r.latency_s, "provider": r.provider, "fallback": r.fallback,
                "skipped": [list(s) for s in r.skipped], **r.usage}
        if not r.ok:                                     # every failure is a sentence on the wall, never a crash
            return {"ok": False, "error": r.error, **base}
        if r.truncated:
            kept = salvage(r.text, SALVAGE.get(kind, ""))
            if kept is None:
                return {"ok": False, "error": "The AI's answer was cut off: try again.", **base}
            return {"ok": True, "data": tidy(kept), "cut_off": True, **base}
        try:
            content = json.loads(r.text or "")
            if not isinstance(content, dict):
                raise ValueError("not an object")
        except ValueError:
            return {"ok": False, "error": "The AI's answer could not be read: try again.", **base}
        return {"ok": True, "data": tidy(content), **base}

    def warm_up(self) -> bool:
        """Load the local model now (best effort) and check Gemini's key and model (no answer generated)."""
        ok = self.provider.warm_up()
        self.provider.probe()
        return ok

    def read_topic(self, png: bytes) -> dict:
        r = self._ask("read", READ_SYSTEM, "Read the board.", READ_SCHEMA, png)
        if r["ok"]:
            d = r.pop("data")
            written, topic = str(d.get("written", "")).strip(), str(d.get("topic", "")).strip()
            if not topic and d.get("kind") in ("topic", "question"):
                topic = topic_from(written)          # seen: "What is a black hole?" read, its topic left empty
            alternatives = [a for a in dict.fromkeys(_texts(d.get("alternatives"), 3))
                            if a.lower() != topic.lower()]
            if topic[:1].islower() and not topic[1:2].isupper():
                topic = topic[:1].upper() + topic[1:]    # "black hole" -> "Black hole" ("iPhone" kept)
            kind = d.get("kind") if d.get("kind") in ("topic", "question") and topic else "unclear"
            r.update(written=written, kind=kind, topic=topic if kind != "unclear" else "",
                     alternatives=alternatives if kind != "unclear" else [])
        return r

    def core(self, topic: str, question: str = "") -> dict:
        ask = f" The student asked: {question}" if question and question != topic else ""
        r = self._ask("core", BASE, f"Topic: {topic}.{ask}\nTask: {CORE_TASK}", CORE_SCHEMA)
        if r["ok"]:
            r["core"] = clean_core(r.pop("data"))
            if not r["core"]["definition"]:
                return {"ok": False, "error": "The AI gave no definition: try again.", "latency_s": r["latency_s"]}
        return r

    def outline(self, topic: str, strict: bool = False) -> dict:
        """`strict`: the second try after a plan that was not about the topic (D92)."""
        task = OUTLINE_TASK.format(topic=topic) + (STRICT.format(topic=topic) if strict else "")
        r = self._ask("outline", BASE, f"Topic: {topic}.\nTask: {task}", OUTLINE_SCHEMA)
        if r["ok"]:
            r["outline"] = clean_outline(r.pop("data"))
            if len(r["outline"]["sections"]) < 2:
                return {"ok": False, "error": "The AI planned no lesson: try again.", "latency_s": r["latency_s"]}
            if not on_topic(r["outline"], topic):
                return {"ok": False, "error": f"The AI's lesson plan was not about {topic}: try again.",
                        "off_topic": True, "latency_s": r["latency_s"]}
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

    def research(self, query: str) -> dict:
        """D97: the web sources for `query` (Wikipedia), then the explanation from them with numbered citations; with
        none (not found, no internet) an explanation from the AI's general knowledge, said so. `research`: what was
        searched and found (never fails); `answer`: {title, summary, points, disagreement, cited}."""
        found = web.research(query, self.sources)
        sources = found["sources"]
        if sources:
            user = (f"The student's question: {found['query']}\nWeb sources (excerpts from {self.sources[0].name}, "
                    f"numbered):\n{web.sources_text(sources)}\nTask: {RESEARCH_TASK.format(n=len(sources))}")
        else:
            user = f"The student's question: {found['query']}\nTask: {RESEARCH_NONE}"
        r = self._ask("research", BASE, user, RESEARCH_SCHEMA)
        r["research"] = found
        if r["ok"]:
            d, n = r.pop("data"), len(sources)
            summary = web.clean_citations(plain(d.get("summary", "")), n)
            points = [web.clean_citations(p, n) for p in _texts(d.get("points"), 6)]
            disagreement = web.clean_citations(plain(d.get("disagreement", "")), n) if n else ""
            if not summary and not points:
                return {"ok": False, "error": "The AI wrote no explanation: try again.", "research": found,
                        "latency_s": r["latency_s"]}
            r["answer"] = {"title": plain(d.get("title", "")) or found["query"], "summary": summary, "points": points,
                           "disagreement": disagreement, "cited": web.cited([summary, disagreement, *points], n)}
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
