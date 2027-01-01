"""The phone app against the real agent. Only GitHub is simulated: dispatching the workflow runs the real CLI.

Covers the acceptance criteria that span both sides: discard → history → restore, full catalog, full reports,
observable processing, before/after, no-change explanations and no silent loss when a run fails.
"""
import base64
import functools
import http.server
import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from ideascrapper.cli import main  # noqa: E402
from ideascrapper.storage import Store  # noqa: E402

APP = Path(__file__).resolve().parent.parent / "app"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class GitHub:
    """The five API calls the app makes."""

    def __init__(self, tmp, conf):
        self.tmp, self.conf, self.runs, self.private, self.fail_next, self.seen = tmp, conf, [], True, False, []

    def handle(self, route):
        req, url = route.request, route.request.url.split("api.github.com")[1]
        if req.method == "OPTIONS":
            return route.fulfill(status=204, headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*"})
        self.seen.append((req.method, url, req.post_data))

        def send(body="", status=200):
            route.fulfill(status=status, body=body if isinstance(body, str) else json.dumps(body),
                          headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"})
        if "/dispatches" in url:
            now = datetime.now(timezone.utc).isoformat()
            ok, self.fail_next = not self.fail_next, False
            if ok:
                main(["--config", self.conf, "ingest-inbox"])
            self.runs.insert(0, {"id": len(self.runs) + 1, "status": "completed", "conclusion": "success" if ok else "failure",
                                 "created_at": now, "html_url": "https://github.com/x"})
            return send(status=204)
        if "/runs?" in url:
            return send({"workflow_runs": self.runs})
        if "/releases/" in url:
            return send({}, 404)
        m = re.search(r"/contents/(.+)$", url)
        if m and req.method == "PUT":
            f = self.tmp / m[1]
            f.parent.mkdir(exist_ok=True)
            f.write_bytes(base64.b64decode(json.loads(req.post_data)["content"]))
            return send({}, 201)
        if m:
            f = self.tmp / m[1]
            return send(f.read_text(encoding="utf-8")) if f.exists() else send({}, 404)
        return send({"private": self.private})


@pytest.fixture
def phone(cfg, tmp_path):
    conf = tmp_path / "c.yaml"
    conf.write_text(json.dumps({"paths": cfg["paths"] | {"inbox": str(tmp_path / "inbox")}}))
    for seed in ("3", "4"):
        main(["--config", str(conf), "run", "--offline", "--no-llm", "--seed", seed])
    hub = GitHub(tmp_path, str(conf))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(APP)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # noqa: BLE001
            srv.shutdown()
            srv.server_close()
            pytest.skip(f"no browser: {type(exc).__name__}")
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
        ctx.add_init_script("if(!localStorage.is_token){localStorage.is_token='t';localStorage.is_token_notes='n'}")
        page = ctx.new_page()
        page.route("https://api.github.com/**", hub.handle)
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.hub, page.cfg = hub, cfg
        page.goto(f"http://127.0.0.1:{srv.server_port}/index.html")
        page.wait_for_selector(".tiles")
        yield page
        assert page.errors == []
        browser.close()
    srv.shutdown()
    srv.server_close()


def view(page, key):
    page.click("[data-tab=ideas]")
    page.select_option("#view-sel", key)


def cards(page):
    return page.eval_on_selector_all("[data-card]", "els => els.map(e => e.dataset.card)")


def test_discard_history_restore_from_the_phone(phone):
    view(phone, "portfolio")
    iid = cards(phone)[0]
    card = f"[data-card={iid}]"
    phone.click(f"{card} [data-act=ask-discard]")
    phone.select_option("#why-discard", "bad_idea")
    phone.click(f"{card} [data-act=discard]")
    assert iid not in cards(phone)                                   # gone at once, before sending anything
    view(phone, "discarded")
    assert cards(phone) == [iid]
    phone.click("#sendfb")
    phone.wait_for_selector(".pill.completed", timeout=15000)
    text = phone.inner_text("#view")
    assert "Comercial ·" in text and "1" in text and "0.95" in text and "Nueva → 🗑 Descartada" in text
    phone.click("details:has-text('Ver cómo se procesó') summary")
    detail = phone.inner_text("#view")
    for stage in ("Validación y deduplicación", "Clasificación", "Persistencia", "v0 → v1", "no se ha usado"):
        assert stage in detail
    view(phone, "discarded")
    assert "Creo" not in phone.inner_text(card) and "Mala idea" in phone.inner_text(card)
    phone.click(f"{card} [data-act=restore]")
    phone.click("#sendfb")
    phone.wait_for_selector(".pill.completed >> nth=1", timeout=15000)
    view(phone, "portfolio")
    assert iid in cards(phone)


def test_every_idea_is_reachable_with_its_report(phone):
    store = Store(phone.cfg["paths"]["db"])
    expected = {i.id for i in store.ideas()}
    store.close()
    view(phone, "all")
    while phone.query_selector("[data-act=more]"):
        phone.click("[data-act=more]")
    got = cards(phone)
    assert set(got) == expected and len(got) == len(expected)
    out = next(i for i in got if "Por qué no está en el portfolio" in phone.inner_text(f"[data-card={i}]"))
    phone.click(f"[data-card={out}] [data-report]")
    phone.wait_for_selector(f"#r-{out} h1")
    assert "Selección y evidencia" in phone.inner_text(f"#r-{out}")
    phone.fill("#search", "zzzz-nothing")
    assert cards(phone) == []
    phone.fill("#search", "")
    phone.click("#filters summary")
    phone.fill("[data-filter=commercial]", "5")
    phone.press("[data-filter=commercial]", "Tab")
    assert 0 < len(cards(phone)) and "1 activos" in phone.inner_text("#filters summary")


def test_personal_taste_changes_nothing_and_says_so(phone):
    view(phone, "portfolio")
    iid = cards(phone)[0]
    phone.click(f"[data-card={iid}] [data-act=ask-discard]")
    phone.click(f"[data-card={iid}] [data-act=discard]")
    phone.click("#sendfb")
    phone.wait_for_selector(".pill.completed", timeout=15000)
    assert "Ningún parámetro ha cambiado" in phone.inner_text("#view")


def test_failed_run_keeps_feedback_and_retry_works(phone):
    phone.hub.fail_next = True
    view(phone, "portfolio")
    iid = cards(phone)[0]
    phone.click(f"[data-card={iid}] [data-act=save]")
    phone.click("#sendfb")
    phone.wait_for_selector("text=falló: tu feedback sigue guardado", timeout=15000)
    phone.click("[data-act=sync] >> nth=0")
    phone.wait_for_selector(".pill.completed", timeout=15000)
    view(phone, "favs")
    assert cards(phone) == [iid]


def test_nothing_is_written_to_a_public_data_repo(phone):
    phone.hub.private = False
    view(phone, "portfolio")
    phone.click(f"[data-card={cards(phone)[0]}] [data-act=save]")
    phone.click("#sendfb")
    phone.wait_for_selector("text=NO es privado")
    assert not any(m == "PUT" for m, _, _ in phone.hub.seen)
    assert phone.evaluate("S.outbox.length") == 1                    # still on the phone
