"""Signal collectors. Each source is optional; failures never stop a run."""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ..models import Signal

log = logging.getLogger(__name__)
UA = "IdeaScrapper/1.0 (open-source opportunity research bot)"


def http_json(url: str, timeout: float = 15.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed https hosts
        return json.loads(r.read().decode("utf-8"))


class SourceReport:
    """What happened while reading one source. Problems are reported, never hidden or worked around."""

    def __init__(self) -> None:
        self.requests = self.failed = self.received = self.dropped = self.repaired = 0
        self.errors: Counter = Counter()

    def status(self, kept: int) -> str:
        why = ", ".join(f"{k}" + (f" ×{n}" if n > 1 else "") for k, n in self.errors.most_common(3))
        if self.failed and self.failed == self.requests:
            return f"error: {why}"
        if self.failed or self.dropped:
            return f"degraded ({kept}): {self.failed}/{self.requests} consultas fallidas, {self.dropped} registros descartados" + (f" · {why}" if why else "")
        return f"ok ({kept})"


def error_name(exc: Exception) -> str:
    return f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__


def count(value: Any, report: SourceReport | None = None) -> int:
    """Engagement counters: missing, malformed or negative values become 0 (and are counted as repaired)."""
    try:
        n = int(value)
    except (TypeError, ValueError, OverflowError):
        n = -1
    if n < 0:
        if report:
            report.repaired += 1
        return 0
    return n


def timestamp(value: Any) -> str:
    """ISO-8601 in UTC; empty when unusable or in the future (a wrong date is worse than none)."""
    try:
        t = (datetime.fromtimestamp(float(value), timezone.utc) if isinstance(value, (int, float))
             else datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except (ValueError, OverflowError, OSError):
        return ""
    t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    return "" if t > datetime.now(timezone.utc) + timedelta(days=1) else t.astimezone(timezone.utc).isoformat(timespec="seconds")


def _collect(urls: list[str], fetch: Callable[[str], Any], items: Callable[[Any], Any], parse: Callable[[Any, int], Signal],
             report: SourceReport) -> list[Signal]:
    """One failing query or malformed record never discards the rest."""
    out: list[Signal] = []
    for n, url in enumerate(urls):
        report.requests += 1
        try:
            rows = items(fetch(url))
            if not isinstance(rows, list):
                raise TypeError("schema")
        except (KeyError, TypeError, AttributeError):
            report.failed += 1
            report.errors["formato de la API cambiado"] += 1
            continue
        except Exception as exc:  # noqa: BLE001 - a dead source must not kill the run
            report.failed += 1
            report.errors[error_name(exc)] += 1
            continue
        for row in rows:
            report.received += 1
            try:
                s = parse(row, n)
                if not s.title.strip() or not s.url:
                    raise ValueError("incomplete")
                out.append(s)
            except (KeyError, TypeError, AttributeError, ValueError):
                report.dropped += 1
    return out


def hackernews(cfg: dict[str, Any], fetch: Callable[[str], Any] = http_json, report: SourceReport | None = None) -> list[Signal]:
    rep = report or SourceReport()

    def parse(h: Any, _n: int) -> Signal:
        text = h.get("comment_text") or h.get("story_text") or ""
        return Signal(source="hackernews", title=h.get("title") or h.get("story_title") or text[:90], body=text[:2000],
                      url=f"https://news.ycombinator.com/item?id={h['objectID']}", score=count(h.get("points") or 0, rep),
                      comments=count(h.get("num_comments") or 0, rep), created_at=timestamp(h.get("created_at")))
    urls = ["https://hn.algolia.com/api/v1/search_by_date?" + urllib.parse.urlencode(
        {"query": q, "tags": "(story,comment,ask_hn)", "hitsPerPage": cfg["hits_per_query"]}) for q in cfg["queries"]]
    return _collect(urls, fetch, lambda d: d["hits"], parse, rep)


def reddit(cfg: dict[str, Any], fetch: Callable[[str], Any] = http_json, report: SourceReport | None = None) -> list[Signal]:
    rep = report or SourceReport()
    subs = cfg["subreddits"]

    def parse(c: Any, n: int) -> Signal:
        d = c["data"]
        return Signal(source=f"reddit/{subs[n]}", title=d.get("title") or "", body=(d.get("selftext") or "")[:2000],
                      url="https://www.reddit.com" + d["permalink"], score=count(d.get("score") or 0, rep),
                      comments=count(d.get("num_comments") or 0, rep), created_at=timestamp(d.get("created_utc")))
    urls = [f"https://www.reddit.com/r/{sub}/top.json?t=week&limit={cfg['limit']}" for sub in subs]
    return _collect(urls, fetch, lambda d: d["data"]["children"], parse, rep)


def github_issues(cfg: dict[str, Any], fetch: Callable[[str], Any] = http_json, report: SourceReport | None = None) -> list[Signal]:
    rep = report or SourceReport()

    def parse(it: Any, _n: int) -> Signal:
        return Signal(source="github", title=it.get("title") or "", body=(it.get("body") or "")[:2000], url=it["html_url"],
                      score=count((it.get("reactions") or {}).get("total_count") or 0, rep),
                      comments=count(it.get("comments") or 0, rep), created_at=timestamp(it.get("created_at")))
    urls = ["https://api.github.com/search/issues?" + urllib.parse.urlencode(
        {"q": f"{q} is:issue is:open", "sort": "reactions", "per_page": cfg["per_page"]}) for q in cfg["queries"]]
    return _collect(urls, fetch, lambda d: d["items"], parse, rep)


def fixtures(cfg: dict[str, Any], fetch: Callable[[str], Any] | None = None, report: SourceReport | None = None) -> list[Signal]:
    from pathlib import Path
    p = Path(__file__).with_name("fixtures.json")
    return [Signal(**d) for d in json.loads(p.read_text(encoding="utf-8"))]


SOURCES: dict[str, Callable[..., list[Signal]]] = {
    "hackernews": hackernews, "reddit": reddit, "github_issues": github_issues, "fixtures": fixtures,
}


def collect_all(cfg: dict[str, Any], offline: bool = False) -> tuple[list[Signal], dict[str, str]]:
    """Offline runs use ONLY the synthetic fixtures; normal runs never do unless the config says so explicitly."""
    signals: list[Signal] = []
    status: dict[str, str] = {}
    for name, fn in SOURCES.items():
        scfg = cfg["sources"].get(name, {})
        if (name != "fixtures") if offline else not scfg.get("enabled", False):
            status[name] = "disabled"
            continue
        report = SourceReport()
        try:
            got = fn(scfg, report=report)
            signals.extend(got)
            status[name] = report.status(len(got))
        except Exception as exc:  # noqa: BLE001 - a dead source must not kill the run
            status[name] = f"error: {error_name(exc)}"
        if not status[name].startswith("ok"):
            log.warning("source %s: %s", name, status[name])
    return signals, status
