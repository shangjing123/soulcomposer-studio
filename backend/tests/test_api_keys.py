from pathlib import Path

import pytest

from app.config import Settings


def test_backend_env_and_shell_precedence(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("KILO_API_KEY=demo-kilo\nGEMINI_API_KEY=demo-gemini\n")
    monkeypatch.delenv("KILO_API_KEY")
    monkeypatch.delenv("GEMINI_API_KEY")
    settings = Settings(_env_file=path)
    assert settings.kilo_api_key.get_secret_value() == "demo-kilo"
    assert settings.gemini_api_key.get_secret_value() == "demo-gemini"
    assert "demo-" not in repr(settings) + settings.model_dump_json()
    monkeypatch.setenv("KILO_API_KEY", "process-key")
    assert Settings(_env_file=path).kilo_api_key.get_secret_value() == "process-key"


def test_gateway_requires_its_own_key(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from kilo_audition import credential

    monkeypatch.setenv("GEMINI_API_KEY", "other-provider")
    for invalid in ("", "bad value", "bad\nvalue"):
        monkeypatch.setenv("KILO_API_KEY", invalid)
        with pytest.raises(ValueError, match="KILO_API_KEY"):
            credential()
    monkeypatch.setenv("KILO_API_KEY", "unit-test-only")
    assert credential() == "unit-test-only"
