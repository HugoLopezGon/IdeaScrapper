"""Cheap, dependency-free semantic proxy: hashed bag-of-words + bigrams.

Good enough for novelty/diversity accounting at zero cost. Swap for real
embeddings only if it measurably improves selection (see docs/DECISIONS.md).
"""
from __future__ import annotations

import math
import re
import zlib
from collections import Counter

DIM = 512
STOP = set("a an the of to for and or in on with by is are be this that it as at from your our we you i my not no can how do".split())
TOKEN = re.compile(r"[a-záéíóúñü0-9]+")


def tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP and len(t) > 2]


def vector(text: str) -> list[float]:
    toks = tokens(text)
    feats = toks + [a + "_" + b for a, b in zip(toks, toks[1:])]
    v = [0.0] * DIM
    for f, c in Counter(feats).items():
        v[zlib.crc32(f.encode()) % DIM] += 1.0 + math.log(c)
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def jaccard(a: str, b: str) -> float:
    sa, sb = set(tokens(a)), set(tokens(b))
    return len(sa & sb) / (len(sa | sb) or 1)


def mean_pairwise_distance(vectors: list[list[float]]) -> float:
    if len(vectors) < 2:
        return 0.0
    tot, n = 0.0, 0
    for i in range(len(vectors)):
        for j in range(i + 1, len(vectors)):
            tot += 1.0 - cosine(vectors[i], vectors[j])
            n += 1
    return tot / n
