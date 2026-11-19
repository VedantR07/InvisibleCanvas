"""Document Studio's AI (brain.md D107, phase 3): ANALYSE, SUMMARISE (short or detailed), DEEP LEARNING and PRACTICE
(questions, then marking a typed answer) on what the user chose: the selection, the page or the whole document.
Phase 5: ASK, a question about the content or about an answer on show, with the conversation so far (follow-ups
without selecting again).

Through the project's one AI chain (`ai.provider.AIProvider`, D93/D94): the user's choice for Document Studio is the
local AI first; only with the Cloud AI switch on may Gemini, then Groq, read the content (`private` otherwise: the
local model only). Every answer is JSON with length limits (as AI Learning's, D92), laid out by our own code, and
keeps what comes FROM the content apart from what the AI adds BEYOND it (the prompt: "clearly distinguish answers
grounded in the uploaded document from additional general AI explanations"). A selected region (a diagram) goes as
a picture: only to a model that reads pictures (the chain skips Groq without a vision model). Nothing raises: each
call returns {"ok": True, ...} or {"ok": False, "error": a sentence for the wall}, with who answered."""

from __future__ import annotations

import json
import re

from ..ai.client import NO_GUESS

MAX_CHARS = 9000                      # the content sent (the local model's context is 8192 tokens, as AI Learning's)
OLLAMA_OPTIONS = {"num_ctx": 8192, "repeat_penalty": 1.15}
MAX_TOKENS = {"analyse": 1400, "summarise": 1100, "deep": 2600, "practice": 2000, "evaluate": 600, "ask": 900}
ASK_HISTORY = 4                       # earlier questions and answers sent with a follow-up
EXPLANATION_CHARS = 2500              # the answer on show, sent with a question about it
LEVELS = ("easy", "medium", "hard")

BASE = ("You are a patient teacher helping a student with a document on a classroom smart board. Your text is shown "
        "on a projected board: plain sentences, no markdown, no emoji. Base everything on the CONTENT given; never "
        "say the content says something it does not. When you add something from your own general knowledge that is "
        "not in the content, put it only in the fields named `beyond` (or say so in it). If the content is too short "
        "or unclear for a field, keep that field short or empty instead of inventing." + NO_GUESS)


def _s(n: int) -> dict:
    return {"type": "string", "maxLength": n}


def _list(item: dict, n: int) -> dict:
    return {"type": "array", "maxItems": n, "items": item}


TERM = {"type": "object", "properties": {"term": _s(60), "meaning": _s(240)}, "required": ["term", "meaning"]}

ANALYSE_TASK = ("ANALYSE the content so the student understands it. `main_idea`: the main idea in one or two "
                "sentences. `concepts`: the important concepts (2-6, one sentence each). `facts`: key facts stated in "
                "the content (2-6). `terms`: difficult terms in the content with simple meanings (0-6). "
                "`relationships`: how the concepts connect (0-4 sentences). `observations`: anything important to "
                "notice, such as assumptions or conditions (0-3). `examples`: relevant examples, from the content where "
                "it has them (0-3). `beyond`: 0-3 short notes from general knowledge that help, marked as not from the "
                "content.")
ANALYSE_SCHEMA = {"type": "object", "properties": {
    "main_idea": _s(400), "concepts": _list(_s(260), 6), "facts": _list(_s(240), 6), "terms": _list(TERM, 6),
    "relationships": _list(_s(260), 4), "observations": _list(_s(240), 3), "examples": _list(_s(260), 3),
    "beyond": _list(_s(260), 3)},
    "required": ["main_idea", "concepts", "facts", "terms", "relationships", "observations", "examples", "beyond"]}

SUMMARISE_TASK = ("SUMMARISE the content to reduce information overload ({length}). `overview`: {overview}. "
                  "`points`: the main points ({points}). `definitions`: important definitions in the content (0-{defs}). "
                  "`takeaways`: the key takeaways (2-{take}). `facts`: essential facts, numbers or dates in the content "
                  "(0-{facts}). Only what the content says: no `beyond` here.")
SUMMARISE_SCHEMA = {"type": "object", "properties": {
    "overview": _s(500), "points": _list(_s(260), 8), "definitions": _list(TERM, 5), "takeaways": _list(_s(200), 5),
    "facts": _list(_s(200), 6)}, "required": ["overview", "points", "definitions", "takeaways", "facts"]}
SUMMARY_SIZES = {
    False: {"length": "a concise summary", "overview": "two or three sentences", "points": "3-5, one line each",
            "defs": 2, "take": 3, "facts": 3},
    True: {"length": "a detailed summary", "overview": "one short paragraph", "points": "5-8, one or two sentences "
           "each", "defs": 5, "take": 5, "facts": 6}}

BLOCK = {"type": "object", "properties": {
    "type": {"type": "string", "enum": ["text", "bullets", "code", "formula", "example", "table"]},
    "text": _s(700), "items": _list(_s(220), 8)}, "required": ["type", "text", "items"]}
DEEP_TASK = ("DEEP LEARNING: teach the concept in the content thoroughly, from the basics up. `title`: the name of "
             "the concept being taught, in a few words (e.g. 'Cells', 'Photosynthesis'). Choose 4 to 7 sections "
             "that suit this topic, from: Introduction, Fundamental concepts, Detailed explanation, How it works, "
             "Examples, Applications, Important terminology, Related concepts, Advantages and limitations, Common "
             "mistakes; always end with 'Revision summary'. Never add a section that does not fit, never pad. Each "
             "section: `heading`, `from_content` (true when it explains what the content says, false when it is "
             "general knowledge beyond it) and 1-3 `blocks`: 'text' (a paragraph, at most 80 words, in `text`), "
             "'bullets' (2-6 points in `items`, an optional lead-in in `text`), 'code' (a code example in `text`, "
             "at most 12 lines, its language as the one item), 'formula' (a formula in plain text in `text`, its "
             "symbols in `items`), 'example' (a worked example in `text`), 'table' (rows in `items`, cells "
             "separated by ' | ', the first row the header, at most 6 rows). Use [] and '' where a type does not "
             "use them. At most 500 words in all.")
DEEP_SCHEMA = {"type": "object", "properties": {
    "title": _s(80),
    "sections": _list({"type": "object", "properties": {
        "heading": _s(60), "from_content": {"type": "boolean"}, "blocks": _list(BLOCK, 3)},
        "required": ["heading", "from_content", "blocks"]}, 7)},
    "required": ["title", "sections"]}

PRACTICE_TASK = ("PRACTICE questions on the content for a student at the {level} level ({what}). Exactly 5 "
                 "questions, each testing a different idea in the content: 2 multiple-choice (`kind` 'mcq'), 1 "
                 "short-answer ('short'), 1 conceptual ('conceptual') and 1 application or problem-solving "
                 "('application'). For an mcq: 4 plausible `options`, only one right, `answer` its index (0-3). For "
                 "the others: `options` = [], `answer` = -1, `model_answer` a full correct answer in 1-3 sentences. "
                 "Every question: `explanation` (why the answer is right; for an mcq also why the others are wrong) "
                 "and `revise` (the concept to revise if it is answered wrongly, a few words).")
PRACTICE_SCHEMA = {"type": "object", "properties": {"questions": _list({
    "type": "object", "properties": {
        "kind": {"type": "string", "enum": ["mcq", "short", "conceptual", "application"]}, "question": _s(400),
        "options": _list(_s(160), 4), "answer": {"type": "integer"}, "model_answer": _s(500),
        "explanation": _s(500), "revise": _s(120)},
    "required": ["kind", "question", "options", "answer", "model_answer", "explanation", "revise"]}, 5)},
    "required": ["questions"]}
LEVEL_TEXT = {"easy": "recall of the basic facts and definitions", "medium": "understanding and applying the ideas",
              "hard": "analysis, problem solving and tricky cases"}

EVAL_TASK = ("Mark the student's answer to the practice question about the content. Be fair: accept a correct answer "
             "in other words. `verdict`: 'correct', 'partly correct' or 'incorrect'. `feedback`: one or two "
             "encouraging sentences on what was right. `correct_answer`: the correct answer in 1-3 sentences. "
             "`mistakes`: what was wrong or missing (empty when correct). `revise`: topics to revise (empty when "
             "correct). Judge only this one answer: never say the student has mastered the topic.")
EVAL_SCHEMA = {"type": "object", "properties": {
    "verdict": {"type": "string", "enum": ["correct", "partly correct", "incorrect"]}, "feedback": _s(300),
    "correct_answer": _s(500), "mistakes": _s(400), "revise": _s(200)},
    "required": ["verdict", "feedback", "correct_answer", "mistakes", "revise"]}


ASK_TASK = ("Answer the student's QUESTION about the content{about}. `answer`: a direct answer in 1-4 sentences, "
            "using what the content says. `from_content`: true when the content (or the explanation on show) answers "
            "the question, false when it does not. `points`: 0-4 short supporting points from the content. `beyond`: "
            "0-3 notes from general knowledge, only when they help, never presented as the content's. If the content "
            "does not answer the question, say so plainly in `answer` and give general knowledge only in `beyond`. A "
            "follow-up refers to the conversation so far.")
ASK_SCHEMA = {"type": "object", "properties": {
    "answer": _s(700), "from_content": {"type": "boolean"}, "points": _list(_s(260), 4), "beyond": _list(_s(300), 3)},
    "required": ["answer", "from_content", "points", "beyond"]}


def content_block(text: str, source: str) -> tuple[str, bool]:
    """The content as the request gives it (cut at `MAX_CHARS`, said), and whether it was cut."""
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    cut = len(text) > MAX_CHARS
    if cut:
        text = text[:MAX_CHARS].rsplit(" ", 1)[0] + " ..."
    return f"SOURCE: {source}\nCONTENT:\n{text}" if text else f"SOURCE: {source}\nCONTENT: (a picture only)", cut


def _parse(text: str) -> dict | None:
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, TypeError):
        m = re.search(r"\{.*\}", text or "", re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                return None
    return None


class StudioAI:
    """`provider`: the project's AIProvider (or a stand-in with the same `chat`)."""

    def __init__(self, provider):
        self.provider = provider

    def _ask(self, kind: str, task: str, schema: dict, content: str, png: bytes | None, cloud: bool) -> dict:
        reply = self.provider.chat(f"studio:{kind}", BASE, f"{task}\n\n{content}", schema, png=png,
                                   max_tokens=MAX_TOKENS[kind], ollama_options=OLLAMA_OPTIONS,
                                   timeout_s=240, cloud_timeout_s=60, private=not cloud)
        if not reply.ok:
            return {"ok": False, "error": reply.error or "The AI could not answer.", "provider": reply.provider}
        data = _parse(reply.text)
        if data is None:
            return {"ok": False, "error": "The AI's answer could not be read; try again.", "provider": reply.provider}
        return {"ok": True, "data": data, "provider": reply.provider, "truncated": reply.truncated,
                "latency_s": round(reply.latency_s, 1), "skipped": list(reply.skipped)}

    def analyse(self, text, source, png=None, cloud=False) -> dict:
        content, cut = content_block(text, source)
        return self._ask("analyse", ANALYSE_TASK, ANALYSE_SCHEMA, content, png, cloud) | {"cut": cut}

    def summarise(self, text, source, detailed=False, png=None, cloud=False) -> dict:
        content, cut = content_block(text, source)
        task = SUMMARISE_TASK.format(**SUMMARY_SIZES[bool(detailed)])
        return self._ask("summarise", task, SUMMARISE_SCHEMA, content, png, cloud) | {"cut": cut}

    def deep(self, text, source, png=None, cloud=False) -> dict:
        content, cut = content_block(text, source)
        out = self._ask("deep", DEEP_TASK, DEEP_SCHEMA, content, png, cloud) | {"cut": cut}
        if out["ok"] and str(out["data"].get("title", "")).upper().startswith("DEEP LEARNING"):
            out["data"]["title"] = ""                    # live: the local model once echoed the task as the title
        return out

    def practice(self, text, source, level="medium", png=None, cloud=False) -> dict:
        content, cut = content_block(text, source)
        task = PRACTICE_TASK.format(level=level, what=LEVEL_TEXT[level])
        out = self._ask("practice", task, PRACTICE_SCHEMA, content, png, cloud) | {"cut": cut}
        if out["ok"]:
            out["data"]["questions"] = [q for q in out["data"].get("questions", []) if clean_question(q)]
            if not out["data"]["questions"]:
                return {"ok": False, "error": "The AI's questions could not be used; try again.",
                        "provider": out["provider"]}
        return out

    def ask(self, question: str, text, source, history=(), explanation: str = "", png=None, cloud=False) -> dict:
        """A question about the content (or about the answer on show, `explanation`), with the conversation so far
        (`history`: (question, answer) pairs, the last `ASK_HISTORY` sent)."""
        content, cut = content_block(text, source)
        parts = [ASK_TASK.format(about=" and the explanation on show" if explanation else "")]
        if explanation:
            ex = explanation.strip()
            if len(ex) > EXPLANATION_CHARS:
                ex = ex[:EXPLANATION_CHARS].rsplit(" ", 1)[0] + " ..."
            parts.append("THE EXPLANATION ON SHOW (written earlier by the AI about this content):\n" + ex)
        turns = [(str(q).strip(), str(a).strip()) for q, a in list(history)[-ASK_HISTORY:] if str(q).strip()]
        if turns:
            said = "\n".join(f"Student: {q}\nTeacher: {a[:500]}" for q, a in turns)
            parts.append("THE CONVERSATION SO FAR:\n" + said)
        parts.append(f"QUESTION: {question.strip()}")
        return self._ask("ask", "\n\n".join(parts), ASK_SCHEMA, content, png, cloud) | {"cut": cut}

    def evaluate(self, question: dict, answer: str, text, source, cloud=False) -> dict:
        content, _ = content_block(text, source)
        task = (EVAL_TASK + f"\n\nQUESTION: {question.get('question', '')}\nMODEL ANSWER: "
                f"{question.get('model_answer', '')}\nSTUDENT'S ANSWER: {answer.strip()}")
        return self._ask("evaluate", task, EVAL_SCHEMA, content, None, cloud)


def clean_question(q: dict) -> bool:
    """A usable question (an mcq needs 4 options and a right one among them); the model's own option letters
    ("A) Nucleus") removed, as the panel letters them (live: "A. A) Nucleus")."""
    if not isinstance(q, dict) or not str(q.get("question", "")).strip():
        return False
    q["options"] = [re.sub(r"^\s*\(?[A-Da-d][\).:]\s+", "", str(o)) for o in q.get("options", [])]
    if q.get("kind") == "mcq":
        opts = [o for o in q.get("options", []) if str(o).strip()]
        return len(opts) >= 2 and isinstance(q.get("answer"), int) and 0 <= q["answer"] < len(opts)
    return True


def mark_choice(question: dict, chosen: int) -> dict:
    """An mcq answered by the hand: marked here (no AI call)."""
    right = int(question.get("answer", -1))
    ok = chosen == right
    options = question.get("options", [])
    return {"verdict": "correct" if ok else "incorrect", "chosen": chosen,
            "correct_answer": options[right] if 0 <= right < len(options) else "",
            "feedback": "Right." if ok else "Not quite.", "explanation": question.get("explanation", ""),
            "revise": "" if ok else question.get("revise", "")}
