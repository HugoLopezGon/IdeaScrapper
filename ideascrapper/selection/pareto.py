"""Multi-objective selection: non-dominated sorting + crowding distance (NSGA-II style)."""
from __future__ import annotations


def dominates(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return all(x >= y for x, y in zip(a, b)) and any(x > y for x, y in zip(a, b))


def non_dominated_sort(points: list[tuple[float, ...]]) -> list[list[int]]:
    n = len(points)
    dominated_by: list[list[int]] = [[] for _ in range(n)]
    counts = [0] * n
    fronts: list[list[int]] = [[]]
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            if dominates(points[i], points[j]):
                dominated_by[i].append(j)
            elif dominates(points[j], points[i]):
                counts[i] += 1
        if counts[i] == 0:
            fronts[0].append(i)
    k = 0
    while k < len(fronts) and fronts[k]:
        nxt = []
        for i in fronts[k]:
            for j in dominated_by[i]:
                counts[j] -= 1
                if counts[j] == 0:
                    nxt.append(j)
        k += 1
        if nxt:
            fronts.append(nxt)
    return [f for f in fronts if f]


def crowding_distance(points: list[tuple[float, ...]], idx: list[int]) -> dict[int, float]:
    dist = {i: 0.0 for i in idx}
    if len(idx) <= 2:
        return {i: float("inf") for i in idx}
    for m in range(len(points[idx[0]])):
        s = sorted(idx, key=lambda i: points[i][m])
        lo, hi = points[s[0]][m], points[s[-1]][m]
        dist[s[0]] = dist[s[-1]] = float("inf")
        if hi == lo:
            continue
        for a, b, c in zip(s, s[1:], s[2:]):
            dist[b] += (points[c][m] - points[a][m]) / (hi - lo)
    return dist
