"""YAML configuration helpers."""
import os
import yaml
from utils.path_tool import get_abs_path


def _apply_env_overrides(conf: dict, mapping: dict[str, str]) -> dict:
    for key, env_name in mapping.items():
        value = os.getenv(env_name)
        if value not in (None, ""):
            conf[key] = value
        elif conf.get(key) == f"${{{env_name}}}":
            conf[key] = ""
    return conf


def load_rag_config(config_path: str=get_abs_path("config/rag.yml"), encoding: str="utf-8"):
    with open(config_path, "r", encoding=encoding) as f:
        conf = yaml.load(f, Loader=yaml.FullLoader) or {}
    return _apply_env_overrides(conf, {
        "chat_model_name": "CHAT_MODEL_NAME",
        "chat_api_base": "CHAT_API_BASE",
        "chat_api_key": "CHAT_API_KEY",
        "embedding_model_name": "EMBEDDING_MODEL_NAME",
        "embedding_api_key": "EMBEDDING_API_KEY",
        "local_base_model": "LOCAL_BASE_MODEL",
        "local_lora_model": "LOCAL_LORA_MODEL",
        "local_device": "LOCAL_DEVICE",
    })


def load_chroma_config(config_path: str=get_abs_path("config/chroma.yml"), encoding: str="utf-8"):
    with open(config_path, "r", encoding=encoding) as f:
        return yaml.load(f, Loader=yaml.FullLoader) or {}


def load_prompts_config(config_path: str=get_abs_path("config/prompts.yml"), encoding: str="utf-8"):
    with open(config_path, "r", encoding=encoding) as f:
        return yaml.load(f, Loader=yaml.FullLoader) or {}


def load_agent_config(config_path: str=get_abs_path("config/agent.yml"), encoding: str="utf-8"):
    with open(config_path, "r", encoding=encoding) as f:
        conf = yaml.load(f, Loader=yaml.FullLoader) or {}

    filename = os.path.basename(config_path)
    if filename == "auth.yml":
        return _apply_env_overrides(conf, {
            "jwt_secret": "JWT_SECRET",
            "github_client_id": "GITHUB_CLIENT_ID",
            "github_client_secret": "GITHUB_CLIENT_SECRET",
            "github_redirect_uri": "GITHUB_REDIRECT_URI",
        })
    if filename == "redis.yml":
        return _apply_env_overrides(conf, {
            "host": "REDIS_HOST",
            "port": "REDIS_PORT",
            "db": "REDIS_DB",
            "password": "REDIS_PASSWORD",
        })
    return _apply_env_overrides(conf, {
        "external_data_path": "EXTERNAL_DATA_PATH",
        "gaodekey": "GAODE_KEY",
        "gaode_base_url": "GAODE_BASE_URL",
        "gaode_timeout": "GAODE_TIMEOUT",
    })


def _to_bool(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def load_observability_config(config_path: str=get_abs_path("config/observability.yml"), encoding: str="utf-8"):
    if not os.path.exists(config_path):
        return {}
    with open(config_path, "r", encoding=encoding) as f:
        conf = yaml.load(f, Loader=yaml.FullLoader) or {}
    conf = _apply_env_overrides(conf, {
        "enabled": "OBSERVABILITY_ENABLED",
        "metrics_enabled": "OBSERVABILITY_METRICS_ENABLED",
        "tracing_enabled": "OBSERVABILITY_TRACING_ENABLED",
        "metrics_require_admin": "OBSERVABILITY_METRICS_REQUIRE_ADMIN",
        "service_name": "OBSERVABILITY_SERVICE_NAME",
        "sample_rate": "OBSERVABILITY_SAMPLE_RATE",
        "otlp_endpoint": "OTEL_EXPORTER_OTLP_ENDPOINT",
        "currency": "OBSERVABILITY_CURRENCY",
    })
    for key in ("enabled", "metrics_enabled", "tracing_enabled", "metrics_require_admin"):
        if key in conf:
            conf[key] = _to_bool(conf[key])
    if "sample_rate" in conf:
        try:
            conf["sample_rate"] = float(conf["sample_rate"])
        except (TypeError, ValueError):
            conf["sample_rate"] = 1.0
    return conf


def load_logging_config(config_path: str=get_abs_path("config/logging.yml"), encoding: str="utf-8"):
    defaults = {
        "console_level": "WARNING",
        "file_level": "DEBUG",
        "third_party_level": "WARNING",
        "file_format": "json",
        "rotation_when": "midnight",
        "rotation_interval": 1,
        "backup_count": 14,
    }
    if not os.path.exists(config_path):
        return defaults
    with open(config_path, "r", encoding=encoding) as f:
        conf = yaml.load(f, Loader=yaml.FullLoader) or {}
    defaults.update(conf)
    conf = _apply_env_overrides(defaults, {
        "console_level": "LOG_CONSOLE_LEVEL",
        "file_level": "LOG_FILE_LEVEL",
        "third_party_level": "LOG_THIRD_PARTY_LEVEL",
        "file_format": "LOG_FILE_FORMAT",
        "rotation_when": "LOG_ROTATION_WHEN",
        "rotation_interval": "LOG_ROTATION_INTERVAL",
        "backup_count": "LOG_BACKUP_COUNT",
    })
    for key, default in (("rotation_interval", 1), ("backup_count", 14)):
        try:
            conf[key] = int(conf[key])
        except (TypeError, ValueError):
            conf[key] = default
    return conf


rag_conf = load_rag_config()
chroma_conf = load_chroma_config()
prompts_conf = load_prompts_config()
agent_conf = load_agent_config()
observability_conf = load_observability_config()
logging_conf = load_logging_config()


if __name__ == '__main__':
    print(rag_conf["chat_model_name"])
