import json
from pathlib import Path

import pytest

from scripts.doctor_runtime import diagnose, manifest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("host", "events"),
    [
        ("codex", set()),
        (
            "claude",
            {"SessionStart", "Stop", "SubagentStop", "PreToolUse", "PostToolUse"},
        ),
    ],
)
def test_reports_config_not_execution(host, events):
    result = diagnose(ROOT, host, None)
    assert result["comparison"] == "unavailable"
    assert set(result["configured_events"]) == events
    assert result["explicit_verification"]


def test_build_and_release_differences(tmp_path):
    path = tmp_path / ".codex-plugin/plugin.json"
    path.parent.mkdir()
    version = manifest(ROOT, "codex")["version"]
    for v, status in [
        (version, "same_version"),
        (version.split("+")[0] + "+codex.test", "different_build"),
        ("0.0.0", "different_version"),
    ]:
        path.write_text(json.dumps({"name": "maigo", "version": v}))
        assert diagnose(ROOT, "codex", tmp_path)["comparison"] == status
    path.write_text('{"name":"other","version":"1"}')
    with pytest.raises(ValueError):
        diagnose(ROOT, "codex", tmp_path)
