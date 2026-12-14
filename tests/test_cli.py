import json

from ideascrapper.cli import main
from ideascrapper.storage import Store


def _conf(cfg, tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text(json.dumps({"paths": cfg["paths"]}))
    return str(p)


def test_run_output_and_notification_never_contain_idea_content(cfg, tmp_path, capsys, monkeypatch):
    summary = tmp_path / "summary.txt"
    monkeypatch.setenv("IDEASCRAPPER_SUMMARY_FILE", str(summary))
    c = _conf(cfg, tmp_path)
    assert main(["--config", c, "run", "--offline", "--no-llm", "--seed", "3"]) == 0
    out = capsys.readouterr().out + summary.read_text(encoding="utf-8")
    store = Store(cfg["paths"]["db"])
    for idea in store.ideas():
        assert idea.title not in out and idea.problem not in out
    assert (tmp_path / "reports" / "README.md").exists() and (tmp_path / "site" / "kpis.json").exists()
    store.conn.close()


def test_other_commands(cfg, tmp_path, capsys):
    c = _conf(cfg, tmp_path)
    main(["--config", c, "run", "--offline", "--no-llm"])
    capsys.readouterr()
    main(["--config", c, "portfolio"])
    first = capsys.readouterr().out.split()[0]
    main(["--config", c, "feedback", first, "missing_current_skills", "--note", "graphs"])
    assert json.loads(capsys.readouterr().out)["generation_policy_changed"] is False
    main(["--config", c, "status"])
    assert json.loads(capsys.readouterr().out)["budget"]["cap_eur"] == 10.0
    main(["--config", c, "dashboard"])
    assert "index.html" in capsys.readouterr().out
    md = (tmp_path / "reports" / "README.md").read_text(encoding="utf-8")
    assert md.startswith("# IdeaScrapper") and "| Idea |" in md
