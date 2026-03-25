from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz

from app.text.normalize import normalize_korean_text


@dataclass(frozen=True)
class MatchResult:
    score: float
    matched_tokens: list[str]
    method: str


def score_match(query: str, candidate: str) -> MatchResult:
    qn = normalize_korean_text(query)
    cn = normalize_korean_text(candidate)

    if not qn or not cn:
        return MatchResult(score=0.0, matched_tokens=[], method="empty")

    # Strong preference: substring
    if qn in cn:
        tokens = [t for t in qn.split(" ") if t and t in cn]
        return MatchResult(score=100.0, matched_tokens=tokens, method="substring")

    # Fuzzy: token set + partial ratio
    ts = fuzz.token_set_ratio(qn, cn)
    pr = fuzz.partial_ratio(qn, cn)
    score = max(ts, pr)

    tokens = [t for t in qn.split(" ") if t and t in cn]
    method = "token_set_ratio" if ts >= pr else "partial_ratio"
    return MatchResult(score=float(score), matched_tokens=tokens, method=method)

