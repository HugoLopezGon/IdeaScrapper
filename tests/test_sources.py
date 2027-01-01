from ideascrapper.sources import base
from ideascrapper.sources.base import collect_all, github_issues, hackernews, reddit


def test_hackernews_parsing():
    fake = lambda url: {"hits": [{"objectID": "1", "title": "Is there a tool for X?", "points": 12, "num_comments": 3,
                                  "created_at": "2026-01-01"}, {"objectID": "2", "comment_text": "I wish this existed"}]}
    out = hackernews({"queries": ["q"], "hits_per_query": 2}, fetch=fake)
    assert [s.score for s in out] == [12, 0] and out[0].url.endswith("id=1") and out[1].title == "I wish this existed"


def test_reddit_and_github_parsing():
    r = reddit({"subreddits": ["SaaS"], "limit": 1},
               fetch=lambda u: {"data": {"children": [{"data": {"title": "t", "selftext": "b", "permalink": "/r/x", "score": 5, "num_comments": 2}}]}})
    assert r[0].source == "reddit/SaaS" and r[0].url == "https://www.reddit.com/r/x"
    g = github_issues({"queries": ["q"], "per_page": 1},
                      fetch=lambda u: {"items": [{"title": "t", "body": None, "html_url": "h", "reactions": {"total_count": 7}, "comments": 1}]})
    assert g[0].score == 7 and g[0].body == ""


def test_failing_source_never_stops_the_run(cfg, monkeypatch):
    def boom(_cfg, **_):
        raise TimeoutError("down")
    monkeypatch.setitem(base.SOURCES, "hackernews", boom)
    monkeypatch.setitem(base.SOURCES, "reddit", lambda c, **_: [])
    monkeypatch.setitem(base.SOURCES, "github_issues", lambda c, **_: [])
    signals, status = collect_all(cfg)
    assert status["hackernews"] == "error: TimeoutError" and status["reddit"] == "ok (0)"
    # synthetic data never fills the gap left by a dead source
    assert status["fixtures"] == "disabled" and signals == []


def test_offline_uses_only_fixtures(cfg):
    signals, status = collect_all(cfg, offline=True)
    assert {s.source for s in signals} == {"fixture"} and status["reddit"] == "disabled"
