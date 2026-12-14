"""Signal collectors. Each source is optional; failures never stop a run."""
from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from typing import Any, Callable

from ..models import Signal

log = logging.getLogger(__name__)
UA = "IdeaScrapper/1.0 (open-source opportunity research bot)"


def http_json(url: str, timeout: float = 15.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed https hosts
        return json.loads(r.read().decode("utf-8"))


def hackernews(cfg: dict[str, Any], fetch: Callable[[str], Any] = http_json) -> list[Signal]:
    out: list[Signal] = []
    for q in cfg["queries"]:
        url = "https://hn.algolia.com/api/v1/search_by_date?" + urllib.parse.urlencode(
            {"query": q, "tags": "(story,comment,ask_hn)", "hitsPerPage": cfg["hits_per_query"]})
        for h in fetch(url).get("hits", []):
            text = h.get("comment_text") or h.get("story_text") or ""
            title = h.get("title") or h.get("story_title") or text[:90]
            out.append(Signal(source="hackernews", title=title, body=text[:2000],
                              url=f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                              score=int(h.get("points") or 0), comments=int(h.get("num_comments") or 0),
                              created_at=h.get("created_at", "")))
    return out


def reddit(cfg: dict[str, Any], fetch: Callable[[str], Any] = http_json) -> list[Signal]:
    out: list[Signal] = []
    for sub in cfg["subreddits"]:
        url = f"https://www.reddit.com/r/{sub}/top.json?t=week&limit={cfg['limit']}"
        for c in fetch(url).get("data", {}).get("children", []):
            d = c.get("data", {})
            out.append(Signal(source=f"reddit/{sub}", title=d.get("title", ""), body=(d.get("selftext") or "")[:2000],
                              url="https://www.reddit.com" + d.get("permalink", ""), score=int(d.get("score", 0)),
                              comments=int(d.get("num_comments", 0))))
    return out


def github_issues(cfg: dict[str, Any], fetch: Callable[[str], Any] = http_json) -> list[Signal]:
    out: list[Signal] = []
    for q in cfg["queries"]:
        url = "https://api.github.com/search/issues?" + urllib.parse.urlencode(
            {"q": f"{q} is:issue is:open", "sort": "reactions", "per_page": cfg["per_page"]})
        for it in fetch(url).get("items", []):
            out.append(Signal(source="github", title=it.get("title", ""), body=(it.get("body") or "")[:2000],
                              url=it.get("html_url", ""), score=int(it.get("reactions", {}).get("total_count", 0)),
                              comments=int(it.get("comments", 0)), created_at=it.get("created_at", "")))
    return out


def fixtures(cfg: dict[str, Any], fetch: Callable[[str], Any] | None = None) -> list[Signal]:
    from pathlib import Path
    p = Path(__file__).with_name("fixtures.json")
    return [Signal(**d) for d in json.loads(p.read_text(encoding="utf-8"))]


SOURCES: dict[str, Callable[..., list[Signal]]] = {
    "hackernews": hackernews, "reddit": reddit, "github_issues": github_issues, "fixtures": fixtures,
}


def collect_all(cfg: dict[str, Any], offline: bool = False) -> tuple[list[Signal], dict[str, str]]:
    signals: list[Signal] = []
    status: dict[str, str] = {}
    for name, fn in SOURCES.items():
        scfg = cfg["sources"].get(name, {})
        if not scfg.get("enabled", False) or (offline and name != "fixtures"):
            status[name] = "disabled"
            continue
        try:
            got = fn(scfg)
            signals.extend(got)
            status[name] = f"ok ({len(got)})"
        except Exception as exc:  # noqa: BLE001 - a dead source must not kill the run
            log.warning("source %s failed: %s", name, exc)
            status[name] = f"error: {type(exc).__name__}"
    return signals, status
