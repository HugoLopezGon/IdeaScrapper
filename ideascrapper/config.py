from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "default.yaml"


def _merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | Path | None = None, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = yaml.safe_load(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    if path:
        cfg = _merge(cfg, yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {})
    if overrides:
        cfg = _merge(cfg, overrides)
    _validate(cfg)
    return cfg


def load_profile(cfg: dict[str, Any]) -> dict[str, Any]:
    p = Path(cfg["paths"]["founder_profile"])
    if not p.is_absolute():
        p = ROOT / p
    if not p.exists():
        return {"current_skills": {}, "career_targets": [], "weekly_hours": 10, "preferences": {"risk_tolerance": 0.7}}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def resolve(cfg: dict[str, Any], key: str) -> Path:
    p = Path(cfg["paths"][key])
    return p if p.is_absolute() else ROOT / p


def _validate(cfg: dict[str, Any]) -> None:
    cap = cfg["budget"]["monthly_cap_eur"]
    if cap > 10.0:
        raise ValueError("budget.monthly_cap_eur no puede superar 10 € (restricción de la especificación)")
    if cfg["budget"]["mvp_cap_eur"] > 50.0:
        raise ValueError("budget.mvp_cap_eur no puede superar 50 €")
    alloc = cfg["reasoning_allocation"]["initial"]
    if abs(sum(alloc.values()) - 1.0) > 1e-6:
        raise ValueError("reasoning_allocation.initial debe sumar 1.0")
    if cfg["reasoning_allocation"]["floor"] * len(alloc) > 1.0:
        raise ValueError("reasoning_allocation.floor demasiado alto")
