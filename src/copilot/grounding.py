"""Post-answer check: every figure in the reply must trace to a tool result or the question."""
from __future__ import annotations

import json
import re

NUM = re.compile(r"(?<![A-Za-z0-9_.])[-+−]?\d[\d,]*(?:\.\d+)?")
SCALE = {"lakh": 1e5, "lakhs": 1e5, "crore": 1e7, "k": 1e3}


def _numbers(text: str) -> list[tuple[str, float, int]]:
    out = []
    for m in NUM.finditer(text):
        raw = m.group(0)
        clean = raw.replace(",", "").replace("−", "-")
        try:
            v = float(clean)
        except ValueError:
            continue
        dec = len(clean.split(".")[1]) if "." in clean else 0
        tail = re.match(r"\s*(lakhs?|crore|k)\b", text[m.end():m.end() + 8], re.I)
        if tail:
            f = SCALE[tail.group(1).lower()]
            out.append((raw + tail.group(0), v * f, -(len(str(int(f))) - 1) + dec))
        else:
            out.append((raw, v, dec))
    return out


def _collect(obj, acc: set):
    if isinstance(obj, dict):
        for v in obj.values():
            _collect(v, acc)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect(v, acc)
    elif isinstance(obj, bool) or obj is None:
        return
    elif isinstance(obj, (int, float)):
        acc.add(float(obj))
    else:
        for _, v, _ in _numbers(str(obj)):
            acc.add(v)


def _strip(answer: str) -> str:
    t = re.sub(r"\b20\d\d-\d\d(-\d\d)?\b", " ", answer)                       # ISO dates
    t = re.sub(r"\b\d{1,2}(st|nd|rd|th)?\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?(\s+20\d\d)?", " ", t, flags=re.I)
    t = re.sub(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(st|nd|rd|th)?(,?\s*20\d\d)?", " ", t, flags=re.I)
    t = re.sub(r"\b(20[12]\d)\b", " ", t)                                       # years
    t = re.sub(r"\b[CPBUETR]\d{1,4}\b", " ", t)                                # ids
    t = re.sub(r"\b\d{1,2}:\d{2}\b", " ", t)
    t = re.sub(r"(?m)^\s*\d+[.)]\s", " ", t)                                    # list numbering
    return t


def check(answer: str, tool_results: list, question: str = "") -> dict:
    allowed: set = set()
    _collect(tool_results, allowed)
    for _, v, _ in _numbers(question):
        allowed.add(v)
    # Thresholds the analyst proposes are judgement, not observations: reported separately, not failed.
    m = re.search(r"\*\*Recommended next step[^*]*\*\*(.*?)(?=\n\s*\*\*[A-Z]|\nSource:|\Z)", answer, re.S)
    advice = m.group(1) if m else ""
    body = answer.replace(advice, " ") if advice else answer
    unknown, total = _scan(body, allowed)
    adv_unknown, _ = _scan(advice, allowed)
    return {"figures_checked": total, "untraced": unknown, "ok": not unknown, "proposed_thresholds": adv_unknown}


def _scan(text: str, allowed: set) -> tuple[list[str], int]:
    unknown, total = [], 0
    for raw, v, dec in _numbers(_strip(text)):
        if abs(v) <= 12 and dec == 0:      # small counts such as "two campaigns", "4 stages"
            continue
        total += 1
        tol = 0.5 * 10 ** (-dec) + 1e-9
        ok = any(abs(abs(v) - abs(a)) <= tol or abs(abs(v) - abs(a) * 100) <= tol for a in allowed)
        if not ok:
            unknown.append(raw.strip())
    return sorted(set(unknown)), total


def summarise_tools(calls: list[dict]) -> str:
    return json.dumps([{"tool": c["name"], "args": c["args"]} for c in calls])
