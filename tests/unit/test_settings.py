import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from mcp_curb.env import EnvSubstitutionError
from mcp_curb.settings import Config, config_schema, load_config, parse_duration

PLAIN_GITHUB_CONFIG = {
    "servers": {
        "jira": {
            "type": "http",
            "url": "https://jira.example.com/mcp",
            "headers": {"Authorization": "Bearer abc"},
        },
        "local": {"command": "uvx", "args": ["thing"], "env": {"A": "b"}},
    },
    "inputs": [{"id": "x", "type": "promptString"}],
}


def write(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps(data))
    return path


def test_plain_github_config_accepted_unchanged() -> None:
    config = Config.model_validate(PLAIN_GITHUB_CONFIG)
    assert config.servers["jira"].url == "https://jira.example.com/mcp"
    assert config.servers["local"].is_stdio
    assert config.curb.unclassified == "risky"


def test_mcp_servers_alias() -> None:
    config = Config.model_validate({"mcpServers": PLAIN_GITHUB_CONFIG["servers"]})
    assert set(config.servers) == {"jira", "local"}


def test_both_server_keys_rejected() -> None:
    with pytest.raises(ValidationError, match="not both"):
        Config.model_validate({"servers": {}, "mcpServers": {}})


def test_unknown_key_rejected_but_foreign_x_keys_ignored() -> None:
    server = {"command": "x"}
    Config.model_validate({"servers": {"a": {**server, "x-other": 1}}, "x-vscode": True})
    with pytest.raises(ValidationError, match="bogus"):
        Config.model_validate({"servers": {"a": {**server, "bogus": 1}}})


def test_transport_exclusive() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        Config.model_validate({"servers": {"a": {"command": "x", "url": "http://y"}}})
    with pytest.raises(ValidationError, match="exactly one"):
        Config.model_validate({"servers": {"a": {}}})
    with pytest.raises(ValidationError, match="stdio"):
        Config.model_validate({"servers": {"a": {"url": "http://y", "type": "stdio"}}})


def test_x_curb_validation() -> None:
    config = Config.model_validate(
        {
            "servers": {
                "a": {
                    "command": "x",
                    "x-curb": {"allow": ["get_*"], "limit": {"max": 10, "per": "1h"}},
                }
            },
            "x-curb": {"listen": {"port": 9000}, "unclassified": "deny"},
        }
    )
    assert config.servers["a"].curb.limit is not None
    assert config.servers["a"].curb.limit.window_seconds == 3600
    assert config.curb.listen.port == 9000


@pytest.mark.parametrize(
    "curb",
    [
        {"allow": [""]},
        {"limit": {"max": 0}},
        {"limit": {"max": 1, "per": "1 hour"}},
        {"namespace": "Has Caps"},
        {"preset": "unknown"},
        {"mode": "x"},
    ],
)
def test_invalid_x_curb_rejected(curb: dict) -> None:
    with pytest.raises(ValidationError):
        Config.model_validate({"servers": {"a": {"command": "x", "x-curb": curb}}})


def test_duration() -> None:
    assert parse_duration("90s") == 90
    assert parse_duration("2d") == 172800
    with pytest.raises(ValueError, match="invalid duration"):
        parse_duration("0h")


def test_schema_generation() -> None:
    schema = config_schema()
    assert "servers" in schema["properties"]
    assert "x-curb" in schema["properties"]


def test_load_config_substitutes_and_tracks_secrets(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        {
            "servers": {
                "jira": {"url": "https://j", "headers": {"Authorization": "Bearer ${JIRA_PAT}"}}
            }
        },
    )
    config, redactor = load_config(path, environ={"JIRA_PAT": "s3cret-token"})
    assert config.servers["jira"].headers["Authorization"] == "Bearer s3cret-token"
    assert redactor.mask("got s3cret-token") == "got ***"


def test_load_config_reports_all_missing_variables(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        {
            "servers": {
                "a": {"url": "https://${HOST_A}"},
                "b": {"command": "x", "env": {"K": "${KEY_B}"}},
            }
        },
    )
    with pytest.raises(EnvSubstitutionError) as info:
        load_config(path, environ={})
    assert [name for name, _ in info.value.missing] == ["HOST_A", "KEY_B"]
    assert "servers.b.env.K" in str(info.value)
