import random

from ideascrapper.ideation.allocator import STATE_KEY
from ideascrapper.learning import LearningEngine
from ideascrapper.models import Outcome
from ideascrapper.pipeline import run


def test_technical_failure_is_not_a_bad_idea(cfg, store):
    run(cfg, offline=True, store=store)
    le = LearningEngine(store, cfg)
    idea = store.ideas()[0]
    gen_before = store.get_state(STATE_KEY)
    for o in (Outcome.BAD_IMPLEMENTATION, Outcome.MISSING_SKILLS, Outcome.HIGH_TECH_COMPLEXITY):
        r = le.record(idea.id, o)
        assert r["generation_policy_changed"] is False
    assert le.models["commercial"].factor(idea.sector) == 1.0
    assert store.get_state(STATE_KEY) == gen_before
    assert idea not in le.rejected_ideas()
    assert store.get_state("learning_backlog")


def test_rejected_family_keeps_being_explored(cfg, store):
    run(cfg, offline=True, store=store)
    le = LearningEngine(store, cfg)
    idea = store.ideas()[0]
    le.record(idea.id, Outcome.BAD_IDEA)
    assert le.models["commercial"].factor(idea.sector) < 1.0
    assert [i.id for i in le.sample_rejected(random.Random(0))] == [idea.id]
    res = run(cfg, offline=True, store=store)
    assert res["metrics"]["quota"]["rejected_recombination"] >= 1
    assert any(i.strategy == "rejected_recombination" for i in store.ideas())


def test_requeue_for_reassessment(cfg, store):
    run(cfg, offline=True, store=store)
    le = LearningEngine(store, cfg)
    idea = store.ideas()[-1]
    le.record(idea.id, Outcome.MISSING_EVIDENCE)
    res = run(cfg, offline=True, store=store)
    assert res["metrics"]["reassessed"] >= 1
