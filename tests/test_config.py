"""Settings: PROPOSER_LLM_MODEL override falls back to LLM_MODEL (v0.3.2)."""

from __future__ import annotations

import logging

from config import Settings


def test_proposer_model_override_and_fallback():
    base = Settings.from_env({"LLM_MODEL": "muse-spark"})
    assert base.muse_model_id == "muse-spark"
    assert base.proposer_model_id == ""
    assert base.effective_proposer_model_id == "muse-spark"

    overridden = Settings.from_env(
        {"LLM_MODEL": "muse-spark", "PROPOSER_LLM_MODEL": "muse-ember-1.1"}
    )
    assert overridden.muse_model_id == "muse-spark"
    assert overridden.proposer_model_id == "muse-ember-1.1"
    assert overridden.effective_proposer_model_id == "muse-ember-1.1"

    blank = Settings.from_env({"LLM_MODEL": "muse-spark", "PROPOSER_LLM_MODEL": "  "})
    assert blank.effective_proposer_model_id == "muse-spark"


def test_wonder_deprecation_warning_still_fires(caplog):
    with caplog.at_level(logging.WARNING, logger="config"):
        settings = Settings.from_env(
            {"LLM_MODEL": "muse-spark", "WONDER_MODEL_ID": "muse-wonder-1.0"}
        )
    assert settings.muse_model_id == "muse-spark"
    assert settings.effective_proposer_model_id == "muse-spark"
    assert any("WONDER_MODEL_ID is set but ignored" in rec.message for rec in caplog.records)
