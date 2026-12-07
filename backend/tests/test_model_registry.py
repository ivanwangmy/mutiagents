from app.core.config import settings
from app.model.registry import ModelRegistry


def test_ark_uses_configured_endpoint_for_persona_model(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ark_api_key", "test-ark-key")
    monkeypatch.setattr(settings, "ark_base_url", "https://ark.example.test/api/v3")
    monkeypatch.setattr(settings, "ark_model", "ep-test-endpoint")

    registry = ModelRegistry()
    config = registry.config_for(model="deepseek-flash")
    provider = registry.get(model="deepseek-flash")

    assert config.provider == "ark"
    assert config.model == "ep-test-endpoint"
    assert config.base_url == "https://ark.example.test/api/v3"
    assert provider.config.model == "ep-test-endpoint"
    assert provider._extra_body() == {"thinking": {"type": "disabled"}}
