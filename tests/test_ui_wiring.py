"""UI wiring + Studio v0.4.0 flagship tests.

Static guards run without a browser: every id referenced from the ES modules
under ``web/js/`` must exist in ``web/index.html`` (or be minted dynamically),
the module entry point must be the only local script, dynamic rendering must
stay XSS-safe (no ``innerHTML``), and the HTML shell must carry no hardcoded
demo numbers. Behavioural tests drive the real API through ``api_client``:
the ``proposer_model`` LLM-config round-trip, the mock-safe ``/llm/test``
wire probe, static serving of ``/js/**`` + ``/tokens.css``, and the
Simulator -> Proof -> Steward -> Downstream end-to-end flow.
"""

from __future__ import annotations

import re
from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parents[1] / "web"

EXPECTED_JS_MODULES = [
    "js/main.js",
    "js/core/api.js",
    "js/core/state.js",
    "js/core/dom.js",
    "js/core/shortcuts.js",
    "js/components/cluster_graph.js",
    "js/components/proof_drawer.js",
    "js/components/dataset_modal.js",
    "js/views/overview.js",
    "js/views/simulator.js",
    "js/views/explorer.js",
    "js/views/steward.js",
    "js/views/policy_models.js",
]

EXPECTED_VIEWS = ["overview", "simulator", "explorer", "steward", "policy-models"]


def _all_js() -> dict[str, str]:
    return {
        str(path.relative_to(WEB_ROOT)): path.read_text(encoding="utf-8")
        for path in sorted((WEB_ROOT / "js").rglob("*.js"))
    }


def _combined_js() -> str:
    return "\n".join(_all_js().values())


def _js_referenced_ids() -> set[str]:
    src = _combined_js()
    ids = set(re.findall(r"""\$\("([^"]+)"\)""", src))
    ids.update(re.findall(r"""byId\(["']([^"']+)["']\)""", src))
    ids.update(re.findall(r"""getElementById\(["']([^"']+)["']\)""", src))
    ids.update(re.findall(r"""querySelector\(["']#([A-Za-z0-9_-]+)["']\)""", src))
    return ids


def _html_ids() -> set[str]:
    html = (WEB_ROOT / "index.html").read_text(encoding="utf-8")
    src = _combined_js()
    created = set(re.findall(r'id="([^"]+)"', src))
    created.update(re.findall(r'\.id\s*=\s*"([^"]+)"', src))
    created.update(re.findall(r"""setAttribute\(["']id["'],\s*["']([^"']+)["']\)""", src))
    return set(re.findall(r'id="([^"]+)"', html)) | created


def _html() -> str:
    return (WEB_ROOT / "index.html").read_text(encoding="utf-8")


def test_js_ids_exist_in_html():
    missing = sorted(_js_referenced_ids() - _html_ids())
    assert not missing, f"web/js references missing HTML ids: {missing}"


def test_module_entry_is_the_only_local_script():
    html = _html()
    local = [s for s in re.findall(r'<script[^>]*src="([^"]+)"', html) if not s.startswith("http")]
    assert local == ["/js/main.js"], local
    assert '<script type="module" src="/js/main.js"></script>' in html
    assert not (WEB_ROOT / "studio.js").exists(), "monolithic web/studio.js must be removed"


def test_no_dead_legacy_scripts_at_top_level():
    for name in ("app.js", "chat.js", "drawers.js", "config.js", "studio.js"):
        assert not (WEB_ROOT / name).exists(), f"dead file web/{name}"


def test_flagship_ui_shell_and_es_modules():
    html = _html()
    # Left-rail shell: 5 workspace views, aria-current navigation, utility bar.
    for view in EXPECTED_VIEWS:
        assert f'data-view="{view}"' in html, view
        assert f'id="view-{view}"' in html, view
    assert 'aria-current="page"' in html
    for shell_id in (
        "cmd-palette",
        "proof-drawer",
        "toast-root",
        "theme-toggle",
        "sidebar-toggle",
        "model-router-pill",
        "dataset-pill",
        "policy-select",
        "copilot-open",
    ):
        assert f'id="{shell_id}"' in html, shell_id
    # Zero hardcoded demo numbers in the initial markup: skeletons only.
    for fake in ("2,554", "14.2", ">163<", "95.9%"):
        assert fake not in html, f"hardcoded demo value survived in index.html: {fake}"
    assert "—" in html
    # Design tokens ship as their own stylesheet with light + dark semantics.
    tokens = (WEB_ROOT / "tokens.css").read_text(encoding="utf-8")
    for token in ("--bg-canvas", "--bg-surface", "--text-primary", "--status-golden"):
        assert token in tokens, token
    assert '[data-theme="dark"]' in tokens
    # Every planned module exists and is a real ES module.
    modules = _all_js()
    for rel in EXPECTED_JS_MODULES:
        assert rel in modules, rel
        # The entry point wires everything together; it need not export.
        if rel != "js/main.js":
            assert "export " in modules[rel], f"{rel} exports nothing"
    # XSS-safe rendering: dynamic UI is built with textContent helpers only.
    assert "innerHTML" not in _combined_js()


def test_no_secrets_persisted_to_local_storage():
    state_js = (WEB_ROOT / "js/core/state.js").read_text(encoding="utf-8")
    assert "localStorage.setItem" in state_js
    for benign in ("theme", "sidebarCollapsed", "activeView"):
        assert benign in state_js, benign
    combined = _combined_js()
    for rel, module in _all_js().items():
        for line in module.splitlines():
            if "localStorage.setItem" in line and rel != "js/core/state.js":
                raise AssertionError(f"localStorage write outside core/state.js ({rel}): {line}")
    assert "LLM_API_KEY" not in combined.replace("llm_api_key", "")


def test_studio_gates_otp_and_bcbs_for_unattested_profiles():
    """Analytical Mesh publishes unverified multi-valued output: OTP and the
    BCBS dossier must not read as ready/certified under it."""
    src = _combined_js()
    assert "isUnattestedPolicy" in src
    assert src.count("Gated by Policy (Unattested Mode)") >= 2


def test_studio_has_no_runtime_tailwind_cdn():
    html = _html()
    assert "cdn.tailwindcss.com" not in html
    assert (WEB_ROOT / "studio.css").exists()
    assert (WEB_ROOT / "tokens.css").exists()


def test_studio_kpis_use_disjoint_cluster_buckets():
    """Certified + held must never exceed clusters: a partial golden (some
    attributes published, some held) is counted once, as held."""
    src = _combined_js()
    assert "partial_goldens_count" in src
    assert "partial" in src and "readable" in src


def test_header_has_no_duplicate_action_buttons_and_deck_owns_downloads():
    html = _html()
    for gone in ("btn-run", "btn-manifest", "btn-export"):
        assert f'id="{gone}"' not in html, gone
    assert 'id="copilot-open"' in html
    js = _combined_js()
    assert 'addEventListener("click", downloadManifest)' in js
    assert 'addEventListener("click", exportGoldens)' in js


def test_es_modules_and_tokens_served_with_mime_types(api_client):
    for path, mime in (
        ("/js/main.js", "javascript"),
        ("/js/core/dom.js", "javascript"),
        ("/js/views/steward.js", "javascript"),
        ("/tokens.css", "text/css"),
        ("/studio.css", "text/css"),
    ):
        response = api_client.get(path)
        assert response.status_code == 200, (path, response.status_code)
        assert mime in response.headers.get("content-type", ""), (path, response.headers)
    assert api_client.get("/studio.js").status_code == 404


def test_llm_config_proposer_and_test_endpoint(api_client):
    # Round-trip: proposer_model lands on Settings.proposer_model_id, the key
    # only ever comes back masked.
    updated = api_client.post(
        "/api/v1/llm/config",
        json={
            "mock_mode": True,
            "api_key": "test-secret-key-1234",
            "base_url": "https://api.meta.ai/v1",
            "model": "muse-spark",
            "proposer_model": "muse-ember-1.1",
        },
    )
    assert updated.status_code == 200, updated.text
    payload = updated.json()
    assert payload["model"] == "muse-spark"
    assert payload["proposer_model"] == "muse-ember-1.1"
    assert payload["api_key_masked"]
    assert "test-secret-key-1234" not in str(payload)
    settings = api_client.app.state.settings
    assert settings.proposer_model_id == "muse-ember-1.1"
    assert settings.effective_proposer_model_id == "muse-ember-1.1"
    assert settings.muse_model_id == "muse-spark"

    # Blank proposer override falls back to the governance model, unchanged.
    blanked = api_client.post(
        "/api/v1/llm/config",
        json={
            "mock_mode": True,
            "base_url": "https://api.meta.ai/v1",
            "model": "muse-spark",
            "proposer_model": "",
        },
    )
    assert blanked.status_code == 200, blanked.text
    assert blanked.json()["proposer_model"] == "muse-spark"
    assert api_client.app.state.settings.proposer_model_id == ""
    assert api_client.app.state.settings.effective_proposer_model_id == "muse-spark"

    # Mock-mode wire probe is deterministic and offline.
    probe = api_client.post("/api/v1/llm/test", json={})
    assert probe.status_code == 200, probe.text
    probe_body = probe.json()
    assert probe_body["ok"] is True
    assert probe_body["status"] == "mock"
    assert probe_body["parsed"]["name"] == "Acme <Holdings> Corp"


def test_llm_test_live_success_and_failure_are_structured(api_client, monkeypatch):
    import dataclasses

    import meta_client

    settings = dataclasses.replace(
        api_client.app.state.settings,
        use_mock_muse=False,
        meta_model_api_key="test-key",
        meta_model_api_base_url="https://api.meta.ai/v1",
        muse_model_id="muse-spark",
        proposer_model_id="muse-ember-1.1",
    )
    api_client.app.state.settings = settings
    seen: dict = {}

    async def fake_chat_json(_settings, **kwargs):
        seen.update(kwargs)
        return {"name": "Acme <Holdings> Corp"}, {"total_tokens": 42}

    monkeypatch.setattr(meta_client, "chat_json", fake_chat_json)
    ok = api_client.post("/api/v1/llm/test", json={})
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["ok"] is True
    assert body["model"] == "muse-ember-1.1"
    assert body["parsed"]["name"] == "Acme <Holdings> Corp"
    assert seen["model"] == "muse-ember-1.1"
    assert "latency_ms" in body

    async def failing_chat_json(_settings, **kwargs):
        raise meta_client.MetaCallError("refused", "Muse refused the call (HTTP 401)")

    monkeypatch.setattr(meta_client, "chat_json", failing_chat_json)
    err = api_client.post("/api/v1/llm/test", json={})
    assert err.status_code == 502, err.text
    err_body = err.json()
    assert err_body["ok"] is False
    assert err_body["status"] == "error"
    assert "401" in err_body["error"]


def _simulator_event(**overrides):
    payload = {
        "entity_type": "user",
        "entity_id": "P-901",
        "source": "sap-like",
        "source_id": "evt-clean-1",
        "authority_rank": 1,
        "event_time": "2026-10-27T09:00:00+07:00",
        "verified": True,
        "ttl_seconds": 31536000,
        "attributes": {"phone": "+84911111111", "email": "studio@example.com"},
    }
    payload.update(overrides)
    return payload


def test_simulator_steward_proof_e2e(api_client):
    # Preset 1: clean verified update publishes; downstream OTP reads golden.
    clean = api_client.post("/ingest/event", json=_simulator_event())
    assert clean.status_code == 200, clean.text
    clean_body = clean.json()
    assert clean_body["verdict"] == "published", clean_body
    decision_id = clean_body["decision_id"]

    otp = api_client.get(
        "/downstream/otp", params={"entity_type": "user", "entity_id": "P-901", "field": "phone"}
    )
    assert otp.json()["answer"] == "golden", otp.text

    # The proof payload behind the drawer: explain + persisted graph.
    proof = api_client.get(f"/explain/{decision_id}")
    assert proof.status_code == 200, proof.text
    proof_body = proof.json()
    assert proof_body["entity_id"] == "P-901"
    assert proof_body["input_facts"]
    graph = api_client.get("/graph/user/P-901")
    assert graph.status_code == 200, graph.text
    assert graph.json()["nodes"]

    # Preset 2: conflicting phone quarantines the field; downstream stops.
    conflict = api_client.post(
        "/ingest/event",
        json=_simulator_event(
            source="ticket",
            source_id="evt-conflict-2",
            authority_rank=3,
            verified=False,
            idempotency_key="evt-conflict-2",
            attributes={"phone": "+84922222222"},
        ),
    )
    assert conflict.status_code == 200, conflict.text
    conflict_body = conflict.json()
    assert conflict_body["verdict"] == "escalated", conflict_body
    otp_after = api_client.get(
        "/downstream/otp", params={"entity_type": "user", "entity_id": "P-901", "field": "phone"}
    )
    assert otp_after.json()["answer"] == "no_trusted_value"
    assert otp_after.json()["reason"] == "FIELD_WITHHELD"

    # A human steward approving the known-good value re-publishes the field.
    pending = api_client.get("/steward/pending").json()["pending"]
    phone_item = next(i for i in pending if i["attribute"] == "phone")
    approved = api_client.post(
        f"/steward/{phone_item['steward_id']}/approve", json={"value": "+84911111111"}
    )
    assert approved.status_code == 200, approved.text
    otp_restored = api_client.get(
        "/downstream/otp", params={"entity_type": "user", "entity_id": "P-901", "field": "phone"}
    )
    assert otp_restored.json()["answer"] == "golden", otp_restored.text


def test_dataset_modal_and_simulator_hotfix(api_client):
    """v0.4.1: #dataset-pill opens #source-modal (never the Simulator), the
    modal module serves, and simulator presets mint unique per-click keys."""
    html = _html()
    assert '<dialog id="source-modal"' in html
    for element_id in (
        "dataset-catalog-list",
        "dataset-upload-input",
        "dataset-run-build",
        "dataset-modal-close",
        "dataset-selected-info",
        "dataset-modal-status",
    ):
        assert f'id="{element_id}"' in html, element_id
    assert 'title="Select a built-in dataset or upload a file to run batch cleansing"' in html

    combined = _combined_js()
    assert "openDatasetModal" in combined
    assert "Dataset & Batch Build" in combined
    main_js = (WEB_ROOT / "js/main.js").read_text(encoding="utf-8")
    assert 'datasetPill.addEventListener("click", () => switchView("simulator"))' not in main_js

    modal = api_client.get("/js/components/dataset_modal.js")
    assert modal.status_code == 200, modal.status_code
    assert "javascript" in modal.headers.get("content-type", "")

    simulator = (WEB_ROOT / "js/views/simulator.js").read_text(encoding="utf-8")
    assert "sim-clean-1" not in simulator
    assert "sim-conflict-1" not in simulator
    assert "Date.now()" in simulator


def test_policy_preview_not_applied_at_boot():
    """Boot must not trigger the cold all-profile precompute: the policy
    preview loads lazily when the Policy & Models view first opens (the
    topbar selector still applies on explicit change)."""
    main_js = (WEB_ROOT / "js/main.js").read_text(encoding="utf-8")
    assert main_js.count("loadPolicyStudio()") == 1, main_js.count("loadPolicyStudio()")


def test_dataset_catalog_build_e2e(te_url, matching_engine, tmp_path):
    """Catalog -> payload -> POST /build lands rows in the ledger (offline)."""
    from conftest import make_api_client

    with make_api_client(te_url, tmp_path, matching_service_url=matching_engine) as client:
        catalog = client.get("/datasets/catalog")
        assert catalog.status_code == 200, catalog.text
        datasets = catalog.json()["datasets"]
        assert datasets, "catalog must list at least one bundled dataset"
        entry = next((d for d in datasets if d["dataset_id"] == "kaggle"), datasets[0])

        payload = client.get(f"/datasets/{entry['dataset_id']}")
        assert payload.status_code == 200, payload.text
        documents = payload.json()["documents"]
        assert documents, "bundled dataset payload must carry documents"

        built = client.post(
            "/build",
            json={
                "work_id": "work-hotfix-build-1",
                "idempotency_key": "hotfix-build-1",
                "dataset": {"documents": documents[:40]},
            },
        )
        assert built.status_code == 200, built.text[:500]
        body = built.json()
        assert body["decision_id"]
        assert body["verdict"] in ("published", "escalated")

        summary = client.get("/datasets/summary").json()
        assert summary["total_records"] > 0, summary
