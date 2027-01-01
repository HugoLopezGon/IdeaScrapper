"""The repo is public: guard the workflow properties that keep secrets and ideas private."""
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def load(name):
    d = yaml.safe_load((WF / name).read_text(encoding="utf-8"))
    return d, d.get("on", d.get(True))   # PyYAML parses the key `on` as True


def test_no_workflow_exposes_secrets_to_untrusted_triggers():
    for f in WF.glob("*.yml"):
        text = f.read_text(encoding="utf-8")
        _, on = load(f.name)
        assert "pull_request_target" not in on, f.name
        if "secrets." in text:
            # only triggers that strangers cannot fire: cron, manual, or a push to main (owner only)
            assert set(on) <= {"schedule", "workflow_dispatch", "push"}, f"{f.name} uses secrets with {set(on)}"
            if "push" in on:
                assert on["push"]["branches"] == ["main"], f.name
            assert "repository_owner" in text, f.name


def test_run_workflow_keeps_data_private():
    d, on = load("run.yml")
    text = (WF / "run.yml").read_text(encoding="utf-8")
    assert d["permissions"] == {"contents": "read"}                  # cannot push to the public repo
    assert "upload-artifact" not in text and "upload-pages-artifact" not in text
    assert "${{ inputs.feedback }}" not in text.split("FEEDBACK:")[1].split("\n", 1)[1]  # only via env, no injection
    assert "-v run" not in text                                         # no verbose logs in public CI
    job = d["jobs"]["run"]
    assert "repository_owner" in job["if"]                              # forks don't run it


def test_published_artifacts_contain_code_only():
    app = (WF / "app.yml").read_text(encoding="utf-8")
    assert "path: app}" in app
    android = (WF / "android.yml").read_text(encoding="utf-8")
    # the only secret is the private-repo token used to fetch the signing key; the key never leaves the runner
    assert set(__import__("re").findall(r"secrets\.(\w+)", android)) == {"STATE_REPO_TOKEN"}
    assert "::add-mask::" in android and "rm -rf _state" in android and "upload-artifact" not in android
    gitignore = (WF.parent.parent / ".gitignore").read_text(encoding="utf-8")
    for p in ("data/", "reports/", "site/", "_state/", ".env", "inbox/"):
        assert p in gitignore


def test_notes_never_travel_through_public_workflow():
    app = "".join(p.read_text(encoding="utf-8") for p in (WF.parent.parent / "app").glob("*.js"))
    # with the notes token, the app writes to the private repo and dispatches with an EMPTY feedback input
    assert "await putInbox(" in app and 'dispatch({ mode: "feedback", feedback: "" })' in app
    assert "dataRepo()}/contents/inbox/" in app and "token: S.notesToken" in app
    run = (WF / "run.yml").read_text(encoding="utf-8")
    assert "python -m ideascrapper ingest-inbox" in run
    persist = (WF.parent.parent / "scripts" / "persist_state.sh").read_text(encoding="utf-8")
    assert '[ "$ok" = 1 ]' in persist and "set -euo pipefail" in persist      # fails loudly if it cannot push


def test_run_refuses_a_public_data_repo_and_saves_feedback_first():
    steps = [s.get("name", "") for s in load("run.yml")[0]["jobs"]["run"]["steps"]]
    order = [next(n for n, s in enumerate(steps) if s.startswith(p)) for p in
             ("Refuse to continue", "Restore private", "Read notes", "Save learning", "Run Double", "Persist to private")]
    assert order == sorted(order)
    last = next(s for s in load("run.yml")[0]["jobs"]["run"]["steps"] if s.get("name") == "Persist to private repo")
    assert last["if"].startswith("always()") and "ingest.outcome" in last["if"]


def test_android_bridge_only_copies_shares_and_reports_version():
    java = next((WF.parent.parent / "android").rglob("MainActivity.java")).read_text(encoding="utf-8")
    exposed = java.count("@JavascriptInterface")
    assert exposed == 3 and "public void copy(" in java and "public void share(" in java and "public int version(" in java
    assert "isOurs(url)" in java          # any other URL opens in the browser, never inside the WebView
    assert "setAllowFileAccess(false)" in java
