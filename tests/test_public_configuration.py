from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_public_configuration_uses_environment_placeholders():
    rag_config = yaml.safe_load((PROJECT_ROOT / "config" / "rag.yml").read_text(encoding="utf-8"))
    auth_config = yaml.safe_load((PROJECT_ROOT / "config" / "auth.yml").read_text(encoding="utf-8"))
    agent_config = yaml.safe_load((PROJECT_ROOT / "config" / "agent.yml").read_text(encoding="utf-8"))

    assert rag_config["chat_api_key"] == "${CHAT_API_KEY}"
    assert rag_config["embedding_api_key"] == "${EMBEDDING_API_KEY}"
    assert auth_config["jwt_secret"] == "${JWT_SECRET}"
    assert agent_config["gaodekey"] == "${GAODE_KEY}"
