import pytest

from motio import config, settings

HOOK = "https://hooks.slack.com/services/T0/B0/secret9876"


def test_mask():
    assert settings.mask("") == ""
    assert settings.mask("short") == "••••"
    assert settings.mask("sk-abcdef1234") == "••••1234"


def test_secrets_are_masked_and_env_is_layered(monkeypatch):
    monkeypatch.setenv("SLACK_WEBHOOK_URL", HOOK)
    monkeypatch.setenv("SOURCE_QUALITY", "720")
    pub = settings.public()
    assert pub["SLACK_WEBHOOK_URL"] == {"value": "••••9876", "secret": True, "source": "env"}
    assert pub["SOURCE_QUALITY"]["value"] == "720"
    assert pub["CONNECTOR_PASSWORD"]["source"] == "default"


def test_update_overrides_env_at_call_time(monkeypatch):
    monkeypatch.setenv("SOURCE_QUALITY", "720")
    settings.update({"SOURCE_QUALITY": "1440", "CONNECTOR_ENABLED": True})
    assert config.source_short() == 1440
    assert config.flag("CONNECTOR_ENABLED") is True
    settings.update({"SOURCE_QUALITY": None})  # xoá ghi đè → quay về .env
    assert config.source_short() == 720


def test_masked_value_is_not_saved():
    settings.update({"SLACK_WEBHOOK_URL": HOOK})
    settings.update({"SLACK_WEBHOOK_URL": "••••9876"})
    assert config.env("SLACK_WEBHOOK_URL") == HOOK


def test_empty_string_disables_env_value(monkeypatch):
    monkeypatch.setenv("SLACK_WEBHOOK_URL", HOOK)
    settings.update({"SLACK_WEBHOOK_URL": ""})
    assert config.env("SLACK_WEBHOOK_URL") == ""


def test_update_rejects_unknown_and_bad_values():
    with pytest.raises(KeyError):
        settings.update({"NOPE": "1"})
    with pytest.raises(KeyError):  # the video-making settings are gone
        settings.update({"ANTHROPIC_API_KEY": "sk-ant-x"})
    with pytest.raises(ValueError):
        settings.update({"REFRESH_EVERY_MIN": "abc"})
    settings.update({"REFRESH_EVERY_MIN": 3})
    assert config.refresh_every_min() == 3


def test_refresh_interval():
    assert config.refresh_every_min() == 0
    settings.update({"REFRESH_EVERY_MIN": "30"})
    assert config.refresh_every_min() == 30
    with pytest.raises(ValueError):
        settings.update({"REFRESH_EVERY_MIN": "-5"})
