from __future__ import annotations

import math
import re
from collections import Counter
from difflib import SequenceMatcher


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_+-]{3,}", text.lower())


def score_similarity(query: str, candidate: str, query_keywords: list[str] | None = None, candidate_tags: list[str] | None = None) -> float:
    query_tokens = tokenize(query)
    candidate_tokens = tokenize(candidate)
    if not query_tokens or not candidate_tokens:
        return 0.0

    query_counter = Counter(query_tokens)
    candidate_counter = Counter(candidate_tokens)
    shared = set(query_counter) & set(candidate_counter)
    cosine_num = sum(query_counter[token] * candidate_counter[token] for token in shared)
    cosine_den = math.sqrt(sum(v * v for v in query_counter.values())) * math.sqrt(sum(v * v for v in candidate_counter.values()))
    cosine = cosine_num / cosine_den if cosine_den else 0.0

    phrase_ratio = SequenceMatcher(None, query[:500], candidate[:500]).ratio()
    keyword_bonus = 0.0
    if query_keywords and candidate_tags:
        overlap = len(set(map(str.lower, query_keywords)) & set(map(str.lower, candidate_tags)))
        keyword_bonus = min(overlap * 0.05, 0.2)

    return round(cosine * 0.65 + phrase_ratio * 0.35 + keyword_bonus, 4)

