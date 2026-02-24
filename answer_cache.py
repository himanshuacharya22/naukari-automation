"""answer_cache.py — Persistent Q&A cache for application form answers.

Stores question→answer pairs in `answer_cache.json`.
- Checked BEFORE calling Gemini → avoids redundant API calls.
- New Gemini answers are automatically saved back.
- Users can manually edit the JSON to pre-fill or override any answer.

Cache key normalisation: lowercase + stripped whitespace, so
"What is your Current CTC?" and "what is your current ctc?" hit the same entry.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

CACHE_PATH = Path("answer_cache.json")


# ── Internal state ────────────────────────────────────────────────────────────

_cache: dict[str, str] = {}
_dirty: bool = False          # True when in-memory cache has unsaved changes


# ── Helpers ───────────────────────────────────────────────────────────────────

def _normalise(question: str) -> str:
    """Lowercase + collapse whitespace for consistent key lookup."""
    return re.sub(r"\s+", " ", question.strip().lower())


# ── Public API ────────────────────────────────────────────────────────────────

def load() -> None:
    """Load the cache from disk (call once at startup)."""
    global _cache
    if CACHE_PATH.exists():
        try:
            with CACHE_PATH.open("r", encoding="utf-8") as f:
                _cache = json.load(f)
            print(f"[cache] Loaded {len(_cache)} cached answer(s) from {CACHE_PATH}")
        except (json.JSONDecodeError, OSError) as e:
            print(f"[cache] Could not load cache ({e}) — starting fresh.")
            _cache = {}
    else:
        _cache = {}


def save() -> None:
    """Flush in-memory cache to disk (call after each application attempt)."""
    global _dirty
    if not _dirty:
        return
    try:
        # Sort keys alphabetically so the file is easy to scan / edit
        sorted_cache = dict(sorted(_cache.items()))
        CACHE_PATH.write_text(
            json.dumps(sorted_cache, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        _dirty = False
        print(f"[cache] Saved {len(_cache)} answer(s) → {CACHE_PATH}")
    except OSError as e:
        print(f"[cache] Could not save cache: {e}")


def get(question: str) -> str:
    """
    Look up a cached answer.
    Returns the cached answer string, or '' if not found.
    """
    return _cache.get(_normalise(question), "")


def put(question: str, answer: str) -> None:
    """
    Store a new answer in the cache (in-memory only; call save() to persist).
    Overwrites any existing entry for the same normalised question.
    """
    global _dirty
    if not answer:
        return
    key = _normalise(question)
    if _cache.get(key) != answer:
        _cache[key] = answer
        _dirty = True


def get_or_generate(
    question: str,
    generator,          # callable() → str
    *,
    fallback: str = "",
) -> str:
    """
    Return a cached answer if available, otherwise call generator() to produce
    one, cache it, and return it.

    Args:
        question:  The form question text.
        generator: A zero-arg callable that returns a string answer
                   (e.g. a lambda wrapping gemini.answer_question(...)).
        fallback:  Returned (and NOT cached) when generator returns empty.
    """
    cached = get(question)
    if cached:
        print(f"  [cache] HIT  '{question[:60]}' → '{cached}'")
        return cached

    answer = generator()
    if answer:
        put(question, answer)
        print(f"  [cache] MISS '{question[:60]}' → '{answer}' (saved)")
    else:
        answer = fallback

    return answer
