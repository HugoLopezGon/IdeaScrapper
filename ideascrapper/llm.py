"""Thin, budget-guarded Claude client.

Claude participates in divergence (creative/discovery) and not only as final
judge (§4). Every call goes through BudgetGuard; if there is no credential or
budget, callers get ``None`` and the deterministic/stochastic engine continues.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

from .budget import BudgetGuard, cost_eur

log = logging.getLogger(__name__)

try:  # optional dependency: the system works fully offline without it
    import anthropic
except ImportError:  # pragma: no cover
    anthropic = None  # type: ignore[assignment]

# Server-side refusal fallback (beta) for current Opus/Sonnet models.
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def credentials_available() -> bool:
    return any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"))


class ClaudeClient:
    def __init__(self, cfg: dict[str, Any], guard: BudgetGuard, client: Any = None):
        c = cfg["claude"]
        self.models = c["models"]
        self.effort = c["effort"]
        self.max_tokens = c["max_output_tokens"]
        self.guard = guard
        self.enabled = bool(c.get("enabled", True)) and (client is not None or (anthropic is not None and credentials_available()))
        self._client = client
        self.calls = 0
        self.skipped_for_budget = 0

    @property
    def client(self) -> Any:
        if self._client is None and anthropic is not None:
            self._client = anthropic.Anthropic()
        return self._client

    def estimate(self, phase: str, prompt_chars: int, max_tokens: int, model: str | None = None) -> float:
        # ~3.5 chars/token for input; worst case for output (incl. thinking).
        return cost_eur(model or self.models[phase], int(prompt_chars / 3.5) + 200, max_tokens, self.guard.usd_to_eur)

    def complete_json(self, phase: str, system: str, user: str, schema: dict[str, Any], purpose: str,
                      max_tokens: int | None = None, model: str | None = None) -> dict[str, Any] | None:
        """model overrides the phase's model (e.g. a cheap model for small bookkeeping calls)."""
        if not self.enabled:
            return None
        max_tokens = max_tokens or self.max_tokens
        est = self.estimate(phase, len(system) + len(user) + len(json.dumps(schema)), max_tokens, model)
        if not self.guard.can_spend(phase, est):
            self.skipped_for_budget += 1
            log.info("budget: skip %s call (%s, est %.4f €)", phase, purpose, est)
            return None
        model = model or self.models[phase]
        kwargs: dict[str, Any] = dict(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": self.effort.get(phase, "medium"),
                           "format": {"type": "json_schema", "schema": schema}},
        )
        try:
            if model in FALLBACK_MODELS:
                resp = self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
            else:
                resp = self.client.messages.create(**kwargs)
        except Exception as exc:  # network, auth, rate limit: degrade gracefully
            log.warning("Claude call failed (%s): %s", purpose, exc)
            return None
        self.calls += 1
        usage = resp.usage
        self.guard.record(phase, model, usage.input_tokens, usage.output_tokens, purpose)
        if resp.stop_reason in ("refusal", "max_tokens"):
            log.warning("Claude stop_reason=%s for %s", resp.stop_reason, purpose)
            return None
        text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            log.warning("invalid JSON from Claude for %s", purpose)
            return None
