"""Interview practice (v2.2): grade an answer, then probe its weakest points.

A real interviewer does not grade an answer and move on. They come back at the
weakest part of it. A practice case can carry a follow up question per required
point ("follow_ups"); after a grading, the points the judge lists as missing
decide which follow up is asked next. The replies are graded together with the
first answer, through the same pipeline as every other grading.

Two rules:
- Nothing is saved. No run file, no history row. Practice is for the person
  practising, so their answers leave no trace on disk.
- While follow ups remain, the caller is not told what is missing. The follow
  up question is the hint, exactly as in a real interview.

Case sets are data. Anyone can practise with their own set (a JSON file in the
same format as jai/eval/cases.json); it is validated here before it reaches the
judge and it is never stored.
"""

import difflib
import re

from jai.eval.runner import MISSING_KEYS, STATUS_GRADED, run_single_case
from jai.eval.templates import TEMPLATES

MAX_FOLLOW_UPS = 2
MAX_TEXT = 4000        # one question, or one answer part
MAX_POINT = 400        # one marking scheme item
MAX_POINTS = 12

# What a finished practice result may show. While follow ups remain, only the
# keys in OPEN_KEYS are returned.
OPEN_KEYS = ("score", "verdict", "reason", "rubric_check", "score_check")


def _text(value, limit):
    return isinstance(value, str) and 0 < len(value.strip()) <= limit


def _text_list(value, limit=MAX_POINTS):
    return isinstance(value, list) and len(value) <= limit and all(_text(v, MAX_POINT) for v in value)


def clean_case(case):
    """Validate a case supplied from outside and return a clean copy, or raise ValueError.

    Only known keys are copied, so nothing unexpected reaches the prompt.
    """
    if not isinstance(case, dict):
        raise ValueError("case must be an object")
    template = case.get("prompt_template")
    if template not in TEMPLATES:
        raise ValueError(f"unknown prompt_template: {template!r}")
    key = "question" if "{question}" in TEMPLATES[template] else "scenario"
    text = (case.get("input") or {}).get(key) if isinstance(case.get("input"), dict) else None
    if not _text(text, MAX_TEXT):
        raise ValueError(f"case needs input.{key} (text, at most {MAX_TEXT} characters)")
    expected = case.get("expected")
    if not isinstance(expected, dict) or not _text_list(expected.get("must_include")) or not expected["must_include"]:
        raise ValueError(f"case needs expected.must_include (1 to {MAX_POINTS} required points)")
    required = expected["must_include"]
    min_points = expected.get("min_points", len(required))
    if isinstance(min_points, bool) or not isinstance(min_points, int) or not 1 <= min_points <= len(required):
        raise ValueError("expected.min_points must be between 1 and the number of required points")
    must_avoid = expected.get("must_avoid", [])
    if not _text_list(must_avoid):
        raise ValueError("expected.must_avoid must be a list of short texts")
    follow_ups = case.get("follow_ups", {})
    if not isinstance(follow_ups, dict) or len(follow_ups) > MAX_POINTS or not all(
            _text(k, MAX_POINT) and _text(v, MAX_POINT) for k, v in follow_ups.items()):
        raise ValueError("follow_ups must map a required point to one short question")
    return {
        "id": str(case.get("id") or "PRACTICE")[:64],
        "type": str(case.get("type") or template.rsplit("_v", 1)[0])[:64],
        "prompt_template": template,
        "input": {key: text.strip()},
        "expected": {"must_include": list(required), "must_avoid": list(must_avoid), "min_points": min_points},
        "follow_ups": dict(follow_ups),
    }


def public_case(case):
    """What a person practising may see before answering: never the marking scheme."""
    expected = case.get("expected") or {}
    return {
        "id": case.get("id"),
        "type": case.get("type"),
        "question": case["input"].get("scenario") or case["input"].get("question"),
        "required_points": len(expected.get("must_include", [])),
        "min_points": expected.get("min_points"),
        "follow_ups": bool(case.get("follow_ups")),
    }


def _words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def match_point(missing, points):
    """The required point a judge's "missing" entry refers to, or None.

    Judges usually repeat the scheme's wording, sometimes shortened or reworded,
    so this accepts a close match rather than only an exact one.
    """
    best, best_score = None, 0.0
    m_words = _words(missing)
    for point in points:
        ratio = difflib.SequenceMatcher(None, missing.lower(), point.lower()).ratio()
        p_words = _words(point)
        overlap = len(m_words & p_words) / max(1, min(len(m_words), len(p_words)))
        score = max(ratio, overlap)
        if score > best_score:
            best, best_score = point, score
    return best if best_score >= 0.6 else None


def next_follow_up(case, result, asked):
    """The next follow up question, chosen from what the judge listed as missing."""
    follow_ups = case.get("follow_ups") or {}
    if not follow_ups or len(asked) >= MAX_FOLLOW_UPS:
        return None
    for key in MISSING_KEYS:
        for missing in result.get(key) or []:
            point = match_point(str(missing), follow_ups)
            if point and follow_ups[point] not in asked:
                return follow_ups[point]
    return None


def combined_answer(answer, replies):
    parts = [answer.strip()]
    for reply in replies:
        parts.append(f"Follow up question: {reply['question']}\nReply: {reply['answer'].strip()}")
    return "\n\n".join(parts)


def clean_replies(replies):
    if replies is None:
        return []
    if not isinstance(replies, list) or len(replies) > MAX_FOLLOW_UPS:
        raise ValueError(f"replies must be a list of at most {MAX_FOLLOW_UPS}")
    out = []
    for r in replies:
        if not isinstance(r, dict) or not _text(r.get("question"), MAX_POINT) or not isinstance(r.get("answer"), str):
            raise ValueError("each reply needs the question that was asked and an answer")
        if len(r["answer"]) > MAX_TEXT:
            raise ValueError(f"a reply is at most {MAX_TEXT} characters")
        out.append({"question": r["question"], "answer": r["answer"]})
    return out


def practise(case, judge, answer, replies=None, finish=False):
    """Grade one practice step. Returns the result and the next follow up, if any.

    `replies` are the follow ups already answered, as [{"question", "answer"}].
    `finish` ends the follow ups early. Nothing is written to disk. While a
    follow up is open the result carries "held": the full view, for the caller
    to keep in memory and show if the person skips the remaining follow ups.
    """
    replies = clean_replies(replies)
    outcome = run_single_case(case, judge, combined_answer(answer, replies))
    result = outcome.get("result") or {}
    follow_up = None
    if outcome.get("status") == STATUS_GRADED and not finish:
        follow_up = next_follow_up(case, result, [r["question"] for r in replies])
    result.pop("raw_output", None)
    view = {
        "saved": False,
        "final": True,
        "status": outcome.get("status"),
        "latency_seconds": outcome.get("latency_seconds"),
        "template": outcome.get("template"),
        "result": result,
        "follow_up": None,
    }
    if not follow_up:
        return view
    # Follow ups remain: return the open view, and hand the full one to the
    # caller under "held" so it can be shown later without grading again.
    return dict(view, final=False, held=view,
                result={k: result[k] for k in OPEN_KEYS if k in result},
                follow_up={"question": follow_up, "number": len(replies) + 1, "of": MAX_FOLLOW_UPS})
