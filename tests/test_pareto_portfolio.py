from collections import Counter

from ideascrapper.pipeline import run
from ideascrapper.selection.pareto import crowding_distance, dominates, non_dominated_sort


def test_dominance_and_fronts():
    pts = [(5, 5), (6, 6), (7, 1), (1, 7), (2, 2)]
    assert dominates((6, 6), (5, 5)) and not dominates((7, 1), (1, 7))
    fronts = non_dominated_sort(pts)
    assert sorted(fronts[0]) == [1, 2, 3]
    assert 4 in fronts[-1]
    cd = crowding_distance(pts, fronts[0])
    assert all(v > 0 for v in cd.values())


def test_specialist_survives_on_front():
    # an idea with extraordinary growth but poor commercial value must stay non-dominated (§6)
    pts = [(8, 3, 5, 5, 5), (7, 4, 6, 6, 6), (2, 10, 4, 4, 4)]
    assert 2 in non_dominated_sort(pts)[0]


def test_portfolio_is_diversified(cfg, store):
    res = run(cfg, offline=True, store=store)
    size = cfg["selection"]["portfolio_size"]
    port = res["portfolio"]
    assert 0 < len(port) <= size
    primaries = Counter(p["primary"] for p in port)
    assert max(primaries.values()) <= int(size * cfg["selection"]["max_category_share"])
    ideas = {i.id: i for i in store.ideas()}
    sectors = Counter(ideas[p["idea_id"]].sector for p in port)
    assert max(sectors.values()) <= int(size * cfg["selection"]["max_sector_share"])
    assert any(p["reason"].startswith("protected") for p in port)
