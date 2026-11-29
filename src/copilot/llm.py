"""Gemini client with model fall-through. The key is read from the environment or .env only."""
from __future__ import annotations

import os
import time

from dotenv import dotenv_values

from src import config

# Cost-efficient and fastest first. Measured with this project's key on 29-30 Nov 2026 (free tier): the two lite models
# answered in 1-5 s; the larger Flash models allow only 20 requests a day and were often overloaded (503/504), so they come last.
DEFAULT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash", "gemini-3.5-flash"]
TIMEOUT_MS = 30_000
THINKING = "medium"
_cooldown: dict[str, float] = {}
_last_error: dict[str, str] = {}


class LLMUnavailable(RuntimeError):
    pass


def _env(name: str) -> str:
    return (os.environ.get(name) or dotenv_values(config.ROOT / ".env").get(name) or "").strip()


def api_key() -> str:
    if os.environ.get("CAMPUSPULSE_DISABLE_LLM") == "1":
        return ""
    return _env("GEMINI_API_KEY")


def models() -> list[str]:
    custom = [m.strip() for m in _env("GEMINI_MODELS").split(",") if m.strip()]
    return custom or DEFAULT_MODELS


def redact(text) -> str:
    key = api_key()
    s = str(text)
    return s.replace(key, "***") if key else s


def status() -> dict:
    if not api_key():
        return {"mode": "fallback", "detail": "No GEMINI_API_KEY found. Running the deterministic analyst."}
    waiting = [m for m in models() if _cooldown.get(m, 0) > time.time()]
    if len(waiting) == len(models()):
        return {"mode": "cooling", "detail": "All configured Gemini models are at a rate or daily limit. The deterministic analyst answers until they recover."}
    return {"mode": "live", "detail": "Gemini: " + next(m for m in models() if m not in waiting)}


def generate(contents, system: str, declarations: list[dict], allow_tools: bool = True, deadline: float | None = None):
    """One model turn. Tries each model; a 404/429/5xx puts that model on a short cool-down."""
    key = api_key()
    if not key:
        raise LLMUnavailable("No GEMINI_API_KEY configured")
    from google import genai
    from google.genai import errors, types
    fns = [types.FunctionDeclaration(name=d["name"], description=d["description"], parameters_json_schema=d["parameters"]) for d in declarations]
    cfg = types.GenerateContentConfig(
        system_instruction=system, temperature=0.1, max_output_tokens=6000,
        thinking_config=types.ThinkingConfig(thinking_level=THINKING),
        tools=[types.Tool(function_declarations=fns)],
        tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode="AUTO" if allow_tools else "NONE")),
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
    tried = []
    for m in models():
        if _cooldown.get(m, 0) > time.time():
            tried.append(f"{m}: cooling down")
            continue
        for attempt in range(2):
            left = (deadline - time.time()) if deadline else TIMEOUT_MS / 1000
            if left < 8:
                raise LLMUnavailable("answer time budget used up; " + "; ".join(tried))
            client = genai.Client(api_key=key, http_options=types.HttpOptions(
                timeout=int(min(TIMEOUT_MS, left * 1000)), retry_options=types.HttpRetryOptions(attempts=1)))
            try:
                r = client.models.generate_content(model=m, contents=contents, config=cfg)
                if not r.candidates or not r.candidates[0].content or not r.candidates[0].content.parts:
                    raise ValueError(f"empty response ({r.candidates[0].finish_reason if r.candidates else 'no candidate'})")
                return r, m
            except errors.APIError as exc:
                code = getattr(exc, "code", 0) or 0
                _last_error[m] = f"{code}"
                if code == 500 and attempt == 0:
                    time.sleep(1)
                    continue
                daily = code == 429 and "PerDay" in str(exc)
                if code != 400:      # 400 is about this conversation, not the model's health
                    _cooldown[m] = time.time() + (300 if daily else {404: 86400, 403: 86400, 429: 35, 504: 60, 503: 20}.get(code, 30))
                tried.append(f"{m}: " + ("daily free quota used" if daily else f"HTTP {code}"))
                break
            except Exception as exc:  # network errors, empty candidates
                if attempt == 0 and "imeout" not in type(exc).__name__:
                    time.sleep(1)
                    continue
                _cooldown[m] = time.time() + 60
                tried.append(f"{m}: {type(exc).__name__}")
                break
    raise LLMUnavailable("; ".join(tried) or "no model available")


def forgive_transient(max_wait: float = 70) -> None:
    """Let a restarted question retry models whose cool-down was a short one (overload, per-minute limit)."""
    for m, until in list(_cooldown.items()):
        if until - time.time() <= max_wait:
            _cooldown.pop(m)
