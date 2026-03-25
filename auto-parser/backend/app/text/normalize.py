from __future__ import annotations

import re


_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[•·∙・,;/|]+")
_PARENS_RE = re.compile(r"\([^)]*\)")

# Normalize unit spacing (very pragmatic; tune as you add vendors)
_UNIT_FIXES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(\d)\s*(kg|g|mg|l|ml)\b", re.IGNORECASE), r"\1 \2"),
    (re.compile(r"\b(kg|g|mg|l|ml)\s*(\d)", re.IGNORECASE), r"\1 \2"),
    (re.compile(r"\s*(ea|EA)\b"), " EA"),
    (re.compile(r"\s*(box|BOX)\b"), " BOX"),
    (re.compile(r"\s*박스\b"), " 박스"),
]


def normalize_korean_text(s: str, *, drop_parens: bool = True) -> str:
    if s is None:
        return ""
    s = str(s).strip()
    if not s:
        return ""

    if drop_parens:
        s = _PARENS_RE.sub(" ", s)

    s = s.replace("\u00a0", " ")  # nbsp
    s = _PUNCT_RE.sub(" ", s)
    s = _WS_RE.sub(" ", s).strip()

    # Lowercase only affects latin; Korean unaffected.
    s = s.lower()

    for pat, repl in _UNIT_FIXES:
        s = pat.sub(repl, s)
        s = _WS_RE.sub(" ", s).strip()

    return s


def normalize_cells_for_search(cells: list[str]) -> str:
    """Concatenate and normalize all cells into a single searchable string.

    Deduplicates identical normalized cell values to prevent score inflation.
    """
    parts: list[str] = []
    seen: set[str] = set()
    for c in cells:
        if not c:
            continue
        n = normalize_korean_text(str(c))
        if n and n not in seen:
            parts.append(n)
            seen.add(n)
    return " ".join(parts)

