"""Discover → Define: turn raw signals into normalised needs (deterministic, free)."""
from __future__ import annotations

import math

from .knowledge import PAIN_MARKERS, SECTORS, WILLINGNESS_MARKERS
from .models import Need, Signal
from .textsim import jaccard


def classify_sector(text: str) -> str:
    t = text.lower()
    best, best_hits = "general", 0
    for sector, kws in SECTORS.items():
        hits = sum(1 for k in kws if k in t)
        if hits > best_hits:
            best, best_hits = sector, hits
    return best


def markers(text: str, vocabulary: list[str]) -> list[str]:
    t = text.lower()
    return [m for m in vocabulary if m in t]


def engagement(s: Signal) -> float:
    return math.log1p(max(s.score, 0)) + 0.5 * math.log1p(max(s.comments, 0))


def extract_needs(signals: list[Signal], merge_threshold: float = 0.45) -> list[Need]:
    needs: list[Need] = []
    for s in signals:
        text = f"{s.title}. {s.body}"
        pains = markers(text, PAIN_MARKERS)
        if not pains and ("?" not in s.title or s.source == "github"):
            continue  # not a need-shaped signal (a product's feature request is not a market need)
        sector = classify_sector(text)
        stmt = s.title.strip().rstrip("?").strip()
        will = markers(text, WILLINGNESS_MARKERS)
        merged = False
        for n in needs:
            if n.sector == sector and jaccard(n.statement, stmt) >= merge_threshold:
                n.signal_ids.append(s.id)
                n.pain_markers = sorted(set(n.pain_markers) | set(pains))
                n.willingness_markers = sorted(set(n.willingness_markers) | set(will))
                n.demand += engagement(s)
                merged = True
                break
        if not merged:
            needs.append(Need(statement=stmt, sector=sector, pain_markers=pains, signal_ids=[s.id],
                              demand=engagement(s), willingness_markers=will))
    return needs
