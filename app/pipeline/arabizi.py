"""Rule-based Arabizi -> Arabic-script transliteration and glossary expansion.

Arabizi spelling is not standardised: the same Darija word can be written
"chhal", "shhal", "ch7al"; digits stand for Arabic letters with no Latin
equivalent (3=ع, 7=ح, 9=ق, 2=ء, 5=خ, 6=ط, 8=ه). Short vowels are written
inconsistently. Exact transliteration is therefore ambiguous; this module is
the deterministic *baseline* ("rules" query mode). The "llm" query mode asks the
LLM to rewrite the question into MSA, and the evaluation compares both.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from .normalize import normalize_for_index

# Multi-letter sequences first (greedy longest match).
_DIGRAPHS = [
    ("ch", "ش"), ("sh", "ش"), ("kh", "خ"), ("gh", "غ"), ("dj", "ج"),
    ("ou", "و"), ("th", "ث"), ("dh", "ذ"),
]
_SINGLE = {
    "2": "ء", "3": "ع", "5": "خ", "6": "ط", "7": "ح", "8": "ه", "9": "ق",
    "a": "ا", "b": "ب", "c": "ك", "d": "د", "e": "", "f": "ف", "g": "ڭ",
    "h": "ه", "i": "ي", "j": "ج", "k": "ك", "l": "ل", "m": "م", "n": "ن",
    "o": "و", "p": "ب", "q": "ق", "r": "ر", "s": "س", "t": "ت", "u": "و",
    "v": "ف", "w": "و", "x": "كس", "y": "ي", "z": "ز",
}


def transliterate_token(token: str) -> str:
    t = token.lower()
    out, i = [], 0
    while i < len(t):
        for src, dst in _DIGRAPHS:
            if t.startswith(src, i):
                out.append(dst)
                i += len(src)
                break
        else:
            ch = t[i]
            # word-initial "e"/"a"+"l" is usually the article: keep "ل"/"ال"
            out.append(_SINGLE.get(ch, ch))
            i += 1
    word = "".join(out)
    # collapse doubled letters produced by geminate spelling ("bzzaf" -> "بزاف")
    return re.sub(r"(.)\1+", r"\1", word)


@lru_cache
def load_glossary(path: str) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))


def glossary_expand(text: str, glossary: list[dict]) -> list[str]:
    """Return the canonical MSA terms whose variants (Darija, Arabizi, FR, EN)
    appear in the text. This is query expansion, not translation."""
    norm = f" {normalize_for_index(text)} "
    found = []
    for entry in glossary:
        for variant in entry.get("variants", []):
            v = normalize_for_index(variant)
            if v and f" {v} " in norm:
                found.append(entry["msa"])
                break
    return found


def rules_rewrite(text: str, glossary: list[dict], arabizi_tokens: set[str]) -> str:
    """Baseline query rewrite: transliterate Arabizi tokens + append glossary terms."""
    parts = []
    for tok in re.findall(r"[\w']+", text, flags=re.UNICODE):
        parts.append(transliterate_token(tok) if tok.lower() in arabizi_tokens else tok)
    expansion = glossary_expand(text, glossary)
    return " ".join(parts + expansion)
