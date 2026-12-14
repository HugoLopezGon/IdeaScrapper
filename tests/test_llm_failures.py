from types import SimpleNamespace

import pytest

from ideascrapper import llm as llm_mod
from ideascrapper.budget import BudgetGuard
from ideascrapper.llm import ClaudeClient

SCHEMA = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"], "additionalProperties": False}


class Client:
    def __init__(self, resp=None, exc=None):
        self.resp, self.exc, self.used = resp, exc, []
        self.messages = SimpleNamespace(create=lambda **k: self._go("plain", k))
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **k: self._go("beta", k)))

    def _go(self, which, kw):
        self.used.append(which)
        if self.exc:
            raise self.exc
        return self.resp


def resp(text='{"x": "y"}', stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, usage=SimpleNamespace(input_tokens=100, output_tokens=50),
                           content=[SimpleNamespace(type="text", text=text)])


def make(cfg, store, client):
    return ClaudeClient(cfg, BudgetGuard(store, cfg), client=client)


def test_success_records_cost(cfg, store):
    c = make(cfg, store, Client(resp()))
    assert c.complete_json("creative", "s", "u", SCHEMA, "t") == {"x": "y"}
    assert store.spent(c.guard.month) > 0 and c.calls == 1


@pytest.mark.parametrize("r", [resp(stop="refusal"), resp(stop="max_tokens"), resp(text="not json")])
def test_unusable_answers_return_none_but_are_billed(cfg, store, r):
    c = make(cfg, store, Client(r))
    assert c.complete_json("creative", "s", "u", SCHEMA, "t") is None
    assert store.spent(c.guard.month) > 0          # what was consumed is always on the ledger


def test_api_error_degrades_gracefully(cfg, store):
    c = make(cfg, store, Client(exc=RuntimeError("503")))
    assert c.complete_json("creative", "s", "u", SCHEMA, "t") is None and store.spent(c.guard.month) == 0


def test_haiku_uses_plain_endpoint_without_fallbacks(cfg, store):
    cfg["claude"]["models"]["creative"] = "claude-haiku-5-5"
    cl = Client(resp())
    make(cfg, store, cl).complete_json("creative", "s", "u", SCHEMA, "t")
    assert cl.used == ["plain"]


def test_disabled_without_credentials(cfg, store, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    assert not llm_mod.credentials_available()
    c = ClaudeClient(cfg, BudgetGuard(store, cfg))
    assert not c.enabled and c.complete_json("creative", "s", "u", SCHEMA, "t") is None
