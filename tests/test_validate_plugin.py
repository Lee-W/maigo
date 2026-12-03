"""Tests for scripts.validate_plugin."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import scripts.validate_plugin as validate_plugin
from tests.conftest import (
    make_agents_model_catalog,
    make_command_file,
    make_command_overviews,
    make_docs_skill_shim,
    make_mkdocs_yml,
    make_skill,
    make_skills_catalog,
)


def _plugin_json_path(tmp_path: Path) -> Path:
    """Return the canonical .claude-plugin/plugin.json path, ensuring its parent exists."""
    d = tmp_path / ".claude-plugin"
    d.mkdir(parents=True, exist_ok=True)
    return d / "plugin.json"


# ---------------------------------------------------------------------------
# parse_frontmatter
# ---------------------------------------------------------------------------


class TestParseFrontmatter:
    def test_no_opening_fence_returns_none(self):
        assert validate_plugin.parse_frontmatter("name: foo\n") is None

    def test_opening_fence_no_closing_returns_none(self):
        assert validate_plugin.parse_frontmatter("---\nname: foo\n") is None

    def test_normal_key_value_dict(self):
        text = "---\nname: foo\ndescription: bar baz\n---\n"
        result = validate_plugin.parse_frontmatter(text)
        assert result == {"name": "foo", "description": "bar baz"}

    def test_indent_lines_skipped(self):
        text = "---\nname: foo\n  indented: line\n---\n"
        result = validate_plugin.parse_frontmatter(text)
        assert "indented" not in result
        assert result["name"] == "foo"

    def test_no_colon_lines_skipped(self):
        text = "---\nname: foo\nno colon here\n---\n"
        result = validate_plugin.parse_frontmatter(text)
        assert result == {"name": "foo"}


# ---------------------------------------------------------------------------
# check_plugin_json
# ---------------------------------------------------------------------------


class TestCheckPluginJson:
    def test_file_not_exists(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_plugin_json()
        assert not result.passed
        assert any("不存在" in e for e in result.errors)

    def test_bad_json(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        _plugin_json_path(tmp_path).write_text("{not valid json", encoding="utf-8")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_plugin_json()
        assert not result.passed
        assert any("JSON 解析失敗" in e for e in result.errors)

    def test_missing_version_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        data = {"name": "test", "description": "d", "license": "MIT"}
        _plugin_json_path(tmp_path).write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_plugin_json()
        assert not result.passed
        assert any("version" in e for e in result.errors)

    def test_all_fields_passes(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        data = {"name": "test", "version": "1.0", "description": "d", "license": "MIT"}
        _plugin_json_path(tmp_path).write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_plugin_json()
        assert result.passed

    def test_author_as_string_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        data = {
            "name": "test",
            "version": "1.0",
            "description": "d",
            "license": "MIT",
            "author": "Wei Lee",  # invalid — must be object
        }
        _plugin_json_path(tmp_path).write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_plugin_json()
        assert not result.passed
        assert any("author" in e and "object" in e for e in result.errors)

    def test_author_object_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        data = {
            "name": "test",
            "version": "1.0",
            "description": "d",
            "license": "MIT",
            "author": {"name": "Wei Lee"},
        }
        _plugin_json_path(tmp_path).write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_plugin_json()
        assert result.passed

    def test_author_object_missing_name_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        data = {
            "name": "test",
            "version": "1.0",
            "description": "d",
            "license": "MIT",
            "author": {"email": "x@y.com"},  # missing required name
        }
        _plugin_json_path(tmp_path).write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_plugin_json()
        assert not result.passed
        assert any("author.name" in e for e in result.errors)


# ---------------------------------------------------------------------------
# check_agent_frontmatter
# ---------------------------------------------------------------------------


class TestCheckAgentFrontmatter:
    def test_agents_dir_not_exists(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_agent_frontmatter()
        assert not result.passed
        assert any("不存在" in e for e in result.errors)

    def test_name_mismatch_fails(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        agents = tmp_path / "agents"
        agents.mkdir()
        (agents / "foo.md").write_text(
            "---\nname: bar\ndescription: d\nmodel: sonnet\ntools: [Read]\n---\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_agent_frontmatter()
        assert not result.passed
        assert any("bar" in e for e in result.errors)

    def test_missing_tools_fails(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        agents = tmp_path / "agents"
        agents.mkdir()
        (agents / "foo.md").write_text(
            "---\nname: foo\ndescription: d\nmodel: sonnet\n---\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_agent_frontmatter()
        assert not result.passed
        assert any("tools" in e for e in result.errors)

    def test_valid_agent_passes(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        agents = tmp_path / "agents"
        agents.mkdir()
        (agents / "foo.md").write_text(
            "---\nname: foo\ndescription: d\nmodel: sonnet\ntools: [Read]\n---\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_agent_frontmatter()
        assert result.passed


# ---------------------------------------------------------------------------
# check_agent_model_tier_alignment
# ---------------------------------------------------------------------------


class TestCheckAgentModelTierAlignment:
    def test_agents_dir_missing_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_agent_model_tier_alignment()
        assert result.passed
        assert any("不存在" in n for n in result.notes)

    def test_docs_page_missing_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        agents = tmp_path / "agents"
        agents.mkdir()
        (agents / "foo.md").write_text(
            "---\nname: foo\ndescription: d\nmodel: sonnet\ntools: [Read]\n---\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_agent_model_tier_alignment()
        assert result.passed
        assert any("不存在" in n for n in result.notes)

    def test_matching_model_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        agents = tmp_path / "agents"
        agents.mkdir()
        (agents / "foo.md").write_text(
            "---\nname: foo\ndescription: d\nmodel: sonnet\ntools: [Read]\n---\n",
            encoding="utf-8",
        )
        make_agents_model_catalog(tmp_path, {"foo": "sonnet"})
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_agent_model_tier_alignment()
        assert result.passed

    def test_mismatched_model_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """frontmatter 說 opus，docs 表還寫舊值 sonnet——retier 沒同步 docs 的情境。"""
        agents = tmp_path / "agents"
        agents.mkdir()
        (agents / "foo.md").write_text(
            "---\nname: foo\ndescription: d\nmodel: opus\ntools: [Read]\n---\n",
            encoding="utf-8",
        )
        make_agents_model_catalog(tmp_path, {"foo": "sonnet"})
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_agent_model_tier_alignment()
        assert not result.passed
        assert any("opus" in e and "sonnet" in e and "foo" in e for e in result.errors)

    def test_missing_row_fails(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        agents = tmp_path / "agents"
        agents.mkdir()
        (agents / "foo.md").write_text(
            "---\nname: foo\ndescription: d\nmodel: sonnet\ntools: [Read]\n---\n",
            encoding="utf-8",
        )
        make_agents_model_catalog(tmp_path, {"other-agent": "sonnet"})
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_agent_model_tier_alignment()
        assert not result.passed
        assert any("foo" in e for e in result.errors)


# ---------------------------------------------------------------------------
# check_command_persona_quotes
# ---------------------------------------------------------------------------


class TestCheckCommandPersonaQuotes:
    def test_commands_dir_missing_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_command_persona_quotes()
        assert result.passed
        assert any("不存在" in n for n in result.notes)

    def test_missing_quote_fails(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        cmds_dir = tmp_path / "commands"
        cmds_dir.mkdir()
        (cmds_dir / "bar.md").write_text(
            "---\ndescription: test command\n---\n\n<!-- mkdocs-include-start -->\n\n# bar\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_command_persona_quotes()
        assert not result.passed
        assert any("bar.md" in e for e in result.errors)

    def test_quote_without_persona_marker_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """引號存在但旁邊沒有角色 emoji / 名字（如純 UI/error 訊息）——必須擋下。"""
        cmds_dir = tmp_path / "commands"
        cmds_dir.mkdir()
        (cmds_dir / "bar.md").write_text(
            "---\ndescription: test command\n---\n\n<!-- mkdocs-include-start -->\n\n"
            "# bar\n\n不存在 / 空 → 印友善訊息：「目前無跨專案記憶。」並結束。\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_command_persona_quotes()
        assert not result.passed
        assert any("bar.md" in e for e in result.errors)

    def test_quote_present_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_command_file(tmp_path, "bar")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_command_persona_quotes()
        assert result.passed

    def test_blockquote_epigraph_without_attribution_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """go.md 樣式：`> 「...」` blockquote epigraph，即使沒有 —— <emoji> 附加歸屬也算數。"""
        cmds_dir = tmp_path / "commands"
        cmds_dir.mkdir()
        (cmds_dir / "bar.md").write_text(
            "---\ndescription: test command\n---\n\n<!-- mkdocs-include-start -->\n\n"
            "# bar\n\n> 「測試台詞。」\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_command_persona_quotes()
        assert result.passed

    def test_marker_on_preceding_line_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """repo-audit.md 樣式：角色 emoji 在緊鄰的前一個非空白行，隔了一個 code fence。"""
        cmds_dir = tmp_path / "commands"
        cmds_dir.mkdir()
        (cmds_dir / "bar.md").write_text(
            "---\ndescription: test command\n---\n\n<!-- mkdocs-include-start -->\n\n"
            "# bar\n\n```\n🌑 Mortis：<結算句>\n```\n\n- 全乾淨：「這次是乾淨的。就這樣。」\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_command_persona_quotes()
        assert result.passed

    def test_multiline_quote_with_marker_on_preceding_line_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """crystallize.md:30-31 樣式：引號跨行收尾，掛名 marker 在前一個非空白行（regression）。"""
        cmds_dir = tmp_path / "commands"
        cmds_dir.mkdir()
        (cmds_dir / "bar.md").write_text(
            "---\ndescription: test command\n---\n\n<!-- mkdocs-include-start -->\n\n"
            "# bar\n\n的輕量模式（愛音實作 + 輕量 🟡 爽世 4 項 review）。\n\n"
            "為什麼這樣切：這是「跨行台詞範例\n延續到下一行才收尾。」也是這樣。\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_command_persona_quotes()
        assert result.passed

    def test_unterminated_quote_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """只有開口沒收尾的殘缺引號——即使旁邊掛了角色 emoji，也不能算數。"""
        cmds_dir = tmp_path / "commands"
        cmds_dir.mkdir()
        (cmds_dir / "bar.md").write_text(
            "---\ndescription: test command\n---\n\n<!-- mkdocs-include-start -->\n\n"
            "# bar\n\n🎀 愛音：「這句沒有結尾\n\n下一段是別的內容，跟這句引號無關。\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_command_persona_quotes()
        assert not result.passed
        assert any("bar.md" in e for e in result.errors)


# ---------------------------------------------------------------------------
# check_hook_scripts
# ---------------------------------------------------------------------------


class TestCheckHookScripts:
    def _make_hooks_json(self, tmp_path: Path, script_path: str) -> None:
        hooks_dir = tmp_path / "hooks"
        hooks_dir.mkdir(exist_ok=True)
        data = {
            "hooks": {
                "Stop": [
                    {
                        "hooks": [
                            {
                                "type": "command",
                                "command": f'python3 "${{CLAUDE_PLUGIN_ROOT}}/{script_path}"',
                            }
                        ]
                    }
                ]
            }
        }
        (hooks_dir / "hooks.json").write_text(json.dumps(data), encoding="utf-8")

    def test_script_not_exists_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._make_hooks_json(tmp_path, "hooks/missing.py")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_hook_scripts()
        assert not result.passed
        assert any("不存在" in e for e in result.errors)

    def test_python_syntax_error_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hooks_dir = tmp_path / "hooks"
        hooks_dir.mkdir(exist_ok=True)
        broken_py = hooks_dir / "broken.py"
        broken_py.write_text("def foo(\n", encoding="utf-8")
        self._make_hooks_json(tmp_path, "hooks/broken.py")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_hook_scripts()
        assert not result.passed
        assert any("語法錯" in e for e in result.errors)

    @pytest.mark.parametrize("filename", ["good.py", "with space.py"])
    def test_valid_script_passes(
        self, filename, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hooks_dir = tmp_path / "hooks"
        hooks_dir.mkdir(exist_ok=True)
        good_py = hooks_dir / filename
        good_py.write_text("print('hello')\n", encoding="utf-8")
        self._make_hooks_json(tmp_path, f"hooks/{filename}")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_hook_scripts()
        assert result.passed

    def test_unclosed_quote_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._make_hooks_json(tmp_path, "hooks/good.py")
        path = tmp_path / "hooks/hooks.json"
        data = json.loads(path.read_text())
        data["hooks"]["Stop"][0]["hooks"][0]["command"] = (
            'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/good.py'
        )
        path.write_text(json.dumps(data))
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_hook_scripts()
        assert not result.passed
        assert any("command 無法解析" in error for error in result.errors)


# ---------------------------------------------------------------------------
# check_hooks_schema
# ---------------------------------------------------------------------------


class TestCheckHooksSchema:
    def _write_hooks_json(self, tmp_path: Path, data: dict) -> None:
        hooks_dir = tmp_path / "hooks"
        hooks_dir.mkdir(exist_ok=True)
        (hooks_dir / "hooks.json").write_text(json.dumps(data), encoding="utf-8")

    def test_valid_schema_passes(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        self._write_hooks_json(
            tmp_path,
            {
                "hooks": {
                    "Stop": [
                        {
                            "hooks": [
                                {
                                    "type": "command",
                                    "command": "python3 ${CLAUDE_PLUGIN_ROOT}/hooks/check.py",
                                    "timeout": 30,
                                }
                            ]
                        }
                    ]
                }
            },
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_hooks_schema()
        assert result.passed

    def test_post_tool_use_event_is_supported(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write_hooks_json(
            tmp_path,
            {
                "hooks": {
                    "PostToolUse": [
                        {
                            "matcher": "Agent",
                            "hooks": [
                                {
                                    "type": "command",
                                    "command": "python3 ${CLAUDE_PLUGIN_ROOT}/hooks/check.py",
                                }
                            ],
                        }
                    ]
                }
            },
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        assert validate_plugin.check_hooks_schema().passed

    def test_unknown_event_fails(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        self._write_hooks_json(
            tmp_path,
            {
                "hooks": {
                    "TypoEvent": [
                        {
                            "hooks": [
                                {
                                    "type": "command",
                                    "command": "python3 ${CLAUDE_PLUGIN_ROOT}/hooks/check.py",
                                }
                            ]
                        }
                    ]
                }
            },
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_hooks_schema()
        assert not result.passed
        assert any("TypoEvent" in e for e in result.errors)

    def test_non_command_type_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write_hooks_json(
            tmp_path,
            {
                "hooks": {
                    "Stop": [
                        {
                            "hooks": [
                                {
                                    "type": "prompt",
                                    "command": "python3 ${CLAUDE_PLUGIN_ROOT}/hooks/check.py",
                                }
                            ]
                        }
                    ]
                }
            },
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_hooks_schema()
        assert not result.passed
        assert any("type" in e and "command" in e for e in result.errors)

    def test_missing_plugin_root_placeholder_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write_hooks_json(
            tmp_path,
            {
                "hooks": {
                    "Stop": [
                        {
                            "hooks": [
                                {"type": "command", "command": "python3 hooks/check.py"}
                            ]
                        }
                    ]
                }
            },
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_hooks_schema()
        assert not result.passed
        assert any("CLAUDE_PLUGIN_ROOT" in e for e in result.errors)


# ---------------------------------------------------------------------------
# check_skill_crossrefs
# ---------------------------------------------------------------------------


class TestCheckFrontmatterStrictYaml:
    def _skill(self, tmp_path: Path, description_line: str) -> None:
        skill_file = make_skill(tmp_path, "demo")
        skill_file.write_text(
            f"---\nname: demo\n{description_line}\n---\n\nbody\n", encoding="utf-8"
        )

    def test_quoted_colon_space_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._skill(tmp_path, 'description: "Use when: a thing happens."')
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        assert validate_plugin.check_frontmatter_strict_yaml().passed

    def test_unquoted_colon_space_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._skill(tmp_path, "description: Use when: a thing happens.")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_frontmatter_strict_yaml()
        assert not result.passed
        assert any("demo" in e and "YAML" in e for e in result.errors)

    def test_non_string_description_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._skill(tmp_path, "description: [a, b]")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        assert not validate_plugin.check_frontmatter_strict_yaml().passed


class TestCheckSkillSize:
    def _write(self, tmp_path: Path, lines: int) -> None:
        skill_file = make_skill(tmp_path, "big")
        skill_file.write_text("\n".join(["x"] * lines) + "\n", encoding="utf-8")

    def test_at_limit_passes(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        self._write(tmp_path, validate_plugin.SKILL_MAX_LINES)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        assert validate_plugin.check_skill_size().passed

    def test_over_limit_fails_and_points_to_references(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, validate_plugin.SKILL_MAX_LINES + 1)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skill_size()
        assert not result.passed
        assert any("references/" in e and "big" in e for e in result.errors)

    def test_references_files_are_not_counted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, 10)
        ref = tmp_path / "skills" / "big" / "references" / "long.md"
        ref.parent.mkdir()
        ref.write_text("y\n" * 2000, encoding="utf-8")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        assert validate_plugin.check_skill_size().passed


class TestCheckSkillCrossrefs:
    def test_missing_skill_reference_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        agents_dir = tmp_path / "agents"
        agents_dir.mkdir()
        (agents_dir / "foo.md").write_text(
            "Use skills/missing-skill for this task.\n",
            encoding="utf-8",
        )
        skills_dir = tmp_path / "skills"
        skills_dir.mkdir()
        # "missing-skill" dir does NOT exist
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skill_crossrefs()
        assert not result.passed
        assert any("missing-skill" in e for e in result.errors)

    def test_existing_skill_reference_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        agents_dir = tmp_path / "agents"
        agents_dir.mkdir()
        (agents_dir / "foo.md").write_text(
            "Use skills/existing-skill for this task.\n",
            encoding="utf-8",
        )
        skills_dir = tmp_path / "skills"
        (skills_dir / "existing-skill").mkdir(parents=True)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skill_crossrefs()
        assert result.passed

    def test_skill_referencing_missing_skill_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """skills/*/SKILL.md 本身引用不存在的 skill 也要擋下（不只 agents/commands）。"""
        make_skill(tmp_path, "foo")
        skill_file = tmp_path / "skills" / "foo" / "SKILL.md"
        skill_file.write_text(
            skill_file.read_text(encoding="utf-8")
            + "\nSee [bar](https://github.com/Lee-W/maigo/blob/main/skills/bar/SKILL.md).\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skill_crossrefs()
        assert not result.passed
        assert any("bar" in e and "foo/SKILL.md" in e for e in result.errors)

    def test_skill_referencing_existing_skill_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_skill(tmp_path, "foo")
        make_skill(tmp_path, "bar")
        skill_file = tmp_path / "skills" / "foo" / "SKILL.md"
        skill_file.write_text(
            skill_file.read_text(encoding="utf-8")
            + "\nSee [bar](https://github.com/Lee-W/maigo/blob/main/skills/bar/SKILL.md).\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skill_crossrefs()
        assert result.passed


# ---------------------------------------------------------------------------
# check_plugin_json — empty JSON reports all missing fields (S-1)
# ---------------------------------------------------------------------------


class TestCheckPluginJsonAllMissing:
    def test_empty_plugin_json_reports_all_missing_fields(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        _plugin_json_path(tmp_path).write_text("{}", encoding="utf-8")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_plugin_json()
        assert not result.passed
        required = {"name", "version", "description", "license"}
        reported = {e.split("`")[1] for e in result.errors if "`" in e}
        assert required == reported


# ---------------------------------------------------------------------------
# check_version_sync — plugin.json ↔ pyproject.toml
# ---------------------------------------------------------------------------


class TestCheckVersionSync:
    def _write(
        self, tmp_path: Path, plugin_ver: str | None, pyproject_ver: str | None
    ) -> None:
        if plugin_ver is not None:
            _plugin_json_path(tmp_path).write_text(
                json.dumps({"version": plugin_ver}), encoding="utf-8"
            )
        if pyproject_ver is not None:
            (tmp_path / "pyproject.toml").write_text(
                f'[project]\nname = "x"\nversion = "{pyproject_ver}"\n',
                encoding="utf-8",
            )

    def test_versions_match_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, "1.2.3", "1.2.3")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_version_sync()
        assert result.passed

    def test_versions_differ_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, "1.2.3", "1.2.4")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_version_sync()
        assert not result.passed
        assert "1.2.3" in str(result.errors)
        assert "1.2.4" in str(result.errors)

    def test_missing_pyproject_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, "1.2.3", None)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_version_sync()
        assert result.passed
        assert any("跳過" in n for n in result.notes)


# ---------------------------------------------------------------------------
# check_skills_docs_alignment — 4-way check (SKILL marker / shim / mkdocs / catalog)
# ---------------------------------------------------------------------------


class TestCheckSkillsDocsAlignment:
    def test_skills_dir_missing_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skills_docs_alignment()
        assert result.passed
        assert any("不存在" in n for n in result.notes)

    def test_all_four_components_present_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_skill(tmp_path, "foo")
        make_docs_skill_shim(tmp_path, "foo")
        make_mkdocs_yml(tmp_path, ["foo"])
        make_skills_catalog(tmp_path, ["foo"])
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skills_docs_alignment()
        assert result.passed

    def test_missing_mkdocs_marker_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        skill_dir = tmp_path / "skills" / "foo"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\nname: foo\ndescription: d\n---\n\n# foo\n",  # no marker
            encoding="utf-8",
        )
        make_docs_skill_shim(tmp_path, "foo")
        make_mkdocs_yml(tmp_path, ["foo"])
        make_skills_catalog(tmp_path, ["foo"])
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skills_docs_alignment()
        assert not result.passed
        assert any("mkdocs-include-start" in e for e in result.errors)

    def test_missing_docs_shim_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_skill(tmp_path, "foo")
        # no shim
        make_mkdocs_yml(tmp_path, ["foo"])
        make_skills_catalog(tmp_path, ["foo"])
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skills_docs_alignment()
        assert not result.passed
        assert any("docs/skills/foo.md" in e for e in result.errors)

    def test_missing_mkdocs_nav_entry_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_skill(tmp_path, "foo")
        make_docs_skill_shim(tmp_path, "foo")
        make_mkdocs_yml(tmp_path, ["other-skill"])  # foo not in nav
        make_skills_catalog(tmp_path, ["foo"])
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skills_docs_alignment()
        assert not result.passed
        assert any("mkdocs.yml" in e for e in result.errors)

    def test_missing_catalog_row_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_skill(tmp_path, "foo")
        make_docs_skill_shim(tmp_path, "foo")
        make_mkdocs_yml(tmp_path, ["foo"])
        make_skills_catalog(tmp_path, ["other-skill"])  # foo not in catalog
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skills_docs_alignment()
        assert not result.passed
        assert any("catalog" in e for e in result.errors)


# ---------------------------------------------------------------------------
# check_command_overview_coverage
# ---------------------------------------------------------------------------


class TestCheckCommandOverviewCoverage:
    def test_all_commands_mentioned_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_command_file(tmp_path, "go")
        make_command_file(tmp_path, "review")
        make_command_overviews(tmp_path, ["go", "review"])
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_command_overview_coverage()
        assert result.passed

    def test_missing_command_slug_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_command_file(tmp_path, "go")
        make_command_file(tmp_path, "review")
        make_command_overviews(tmp_path, ["go"])
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_command_overview_coverage()
        assert not result.passed
        assert any("/maigo:review" in e for e in result.errors)


# ---------------------------------------------------------------------------
# check_skills_graph
# ---------------------------------------------------------------------------


class TestCheckSkillsGraph:
    def test_all_skills_in_graph_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_skill(tmp_path, "foo")
        make_skills_catalog(tmp_path, ["foo"])
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skills_graph()
        assert result.passed

    def test_missing_skill_node_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_skill(tmp_path, "foo")
        make_skills_catalog(tmp_path, ["other-skill"])  # foo not in graph
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skills_graph()
        assert not result.passed
        assert any("foo" in e for e in result.errors)

    def test_no_mermaid_block_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_skill(tmp_path, "foo")
        docs_ref_dir = tmp_path / "docs" / "reference"
        docs_ref_dir.mkdir(parents=True, exist_ok=True)
        (docs_ref_dir / "skills.md").write_text(
            "# Skills\n\n| Skill |\n|---|\n| `foo` |\n", encoding="utf-8"
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skills_graph()
        assert not result.passed
        assert any("mermaid" in e for e in result.errors)

    def test_missing_page_is_note_not_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        make_skill(tmp_path, "foo")  # no docs/reference/skills.md at all
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_skills_graph()
        assert result.passed
        assert result.notes


class TestCheckRelativeLinks:
    def _make_md(self, tmp_path: Path, subpath: str, content: str) -> Path:
        p = tmp_path / subpath
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return p

    def test_existing_relative_link_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._make_md(tmp_path, "docs/foo.md", "hello")
        self._make_md(tmp_path, "docs/index.md", "[Foo](foo.md)\n")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_relative_links()
        assert result.passed

    def test_nonexistent_relative_link_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._make_md(tmp_path, "docs/index.md", "[Missing](missing.md)\n")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_relative_links()
        assert not result.passed
        assert any("missing.md" in e for e in result.errors)

    @pytest.mark.parametrize(
        "link_content",
        [
            pytest.param("[Foo](<path/to/file.md>)\n", id="placeholder-angle-bracket"),
            pytest.param("[Foo](*.md)\n", id="placeholder-glob-star"),
            pytest.param("[Foo](...)\n", id="placeholder-ellipsis"),
            pytest.param("[Foo](https://example.com/foo.md)\n", id="http"),
            pytest.param("[Foo](#section)\n", id="anchor-only"),
            pytest.param("[Email](mailto:foo@example.com)\n", id="mailto"),
            pytest.param("[Foo](/docs/foo.md)\n", id="absolute-path"),
        ],
    )
    def test_skip_cases_pass(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, link_content: str
    ):
        self._make_md(tmp_path, "docs/index.md", link_content)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_relative_links()
        assert result.passed

    def test_anchor_suffix_stripped_existing_file_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._make_md(tmp_path, "docs/foo.md", "# Section\nhello")
        self._make_md(tmp_path, "docs/index.md", "[Foo](foo.md#section)\n")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_relative_links()
        assert result.passed

    def test_link_in_fenced_code_block_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        content = "```\n[Missing](missing.md)\n```\n"
        self._make_md(tmp_path, "docs/index.md", content)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_relative_links()
        assert result.passed

    def test_link_in_inline_code_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        content = "See `[Title](missing.md)` for details.\n"
        self._make_md(tmp_path, "docs/index.md", content)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)
        result = validate_plugin.check_relative_links()
        assert result.passed


# ---------------------------------------------------------------------------
# check_hooks_reference_coverage
# ---------------------------------------------------------------------------

# Script registration order and event layout of hooks/hooks.json at 81a0410.
_REAL_SCRIPTS_81A0410 = (
    "repo_detect",
    "delegation_criteria_check",
    "commit_trailer_check",
    "legacy_artifact_path_check",
    "token_usage",
    "teammate_quality_check",
    "verify_completion",
)


def _hook_entry(name: str) -> dict:
    return {
        "type": "command",
        "command": f'python3 "${{CLAUDE_PLUGIN_ROOT}}/hooks/{name}.py"',
        "timeout": 5,
    }


# 81a0410 的 hooks/hooks.json 結構：PreToolUse 三個 config、SubagentStop 兩個 config，
# token_usage 同時掛在 PostToolUse 與 SubagentStop（共 7 支 script、8 個掛載點）。
REAL_HOOKS_JSON_81A0410: dict = {
    "hooks": {
        "SessionStart": [{"hooks": [_hook_entry("repo_detect")]}],
        "PreToolUse": [
            {"matcher": "Agent", "hooks": [_hook_entry("delegation_criteria_check")]},
            {"matcher": "Bash", "hooks": [_hook_entry("commit_trailer_check")]},
            {
                "matcher": "Write|Edit",
                "hooks": [_hook_entry("legacy_artifact_path_check")],
            },
        ],
        "PostToolUse": [{"matcher": "Agent", "hooks": [_hook_entry("token_usage")]}],
        "SubagentStop": [
            {"hooks": [_hook_entry("teammate_quality_check")]},
            {"hooks": [_hook_entry("token_usage")]},
        ],
        "Stop": [{"hooks": [_hook_entry("verify_completion")]}],
    }
}

_REAL_HEADINGS_81A0410 = (
    "## SessionStart — `hooks/repo_detect.py`\n\n",
    "## PreToolUse — `hooks/delegation_criteria_check.py`\n\n",
    "## PreToolUse — `hooks/legacy_artifact_path_check.py`\n\n",
    "## PreToolUse — `hooks/commit_trailer_check.py`\n\n",
    "## PostToolUse／SubagentStop — `hooks/token_usage.py`\n\n",
    "## SubagentStop — `hooks/teammate_quality_check.py`\n\n",
    "## Stop — `hooks/verify_completion.py`\n\n",
)


def _table(scripts: tuple[str, ...]) -> str:
    rows = "".join(f"| rule | `hooks/{s}.py` |\n" for s in scripts)
    return f"## 規則與強制機制對照\n\n| 規則 | 強制機制 |\n|---|---|\n{rows}\n"


class TestCheckHooksReferenceCoverage:
    def _write(self, tmp_path: Path, hooks_json: dict | None, doc: str | None) -> None:
        if hooks_json is not None:
            (tmp_path / "hooks").mkdir(parents=True, exist_ok=True)
            (tmp_path / "hooks" / "hooks.json").write_text(
                json.dumps(hooks_json), encoding="utf-8"
            )
        if doc is not None:
            (tmp_path / "docs" / "reference").mkdir(parents=True, exist_ok=True)
            (tmp_path / "docs" / "reference" / "hooks.md").write_text(
                doc, encoding="utf-8"
            )

    def test_real_drift_2026_12_03_six_hooks_intro_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        # 2026-12-03 實況：81a0410 的 docs/reference/hooks.md 第 3 行寫「註冊六個 hook」，
        # hooks.json 實際註冊 7 支 script；文件沒有對照表。
        doc = (
            "# Hooks Reference\n\n"
            "Maigo 的 Claude Code plugin 註冊六個 hook，定義在 `hooks/hooks.json`。\n"
            "只要 Claude Code plugin 載入就自動生效，使用者不用設定。\n\n"
            + "".join(_REAL_HEADINGS_81A0410)
        )
        self._write(tmp_path, REAL_HOOKS_JSON_81A0410, doc)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_hooks_reference_coverage()

        assert not result.passed
        assert any("註冊 7 支 hook script" in e for e in result.errors)
        assert any("規則與強制機制對照" in e for e in result.errors)

    def test_control_current_layout_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        doc = (
            "# Hooks Reference\n\n"
            "Maigo 的 Claude Code plugin 在 `hooks/hooks.json` 註冊 7 支 hook script"
            "（`token_usage.py` 同時掛在兩個事件）。\n\n"
            + _table(_REAL_SCRIPTS_81A0410)
            + "".join(_REAL_HEADINGS_81A0410)
        )
        self._write(tmp_path, REAL_HOOKS_JSON_81A0410, doc)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        assert validate_plugin.check_hooks_reference_coverage().passed

    def test_script_registered_on_two_events_counts_once(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hooks_json = {
            "hooks": {
                "PostToolUse": [{"hooks": [_hook_entry("token_usage")]}],
                "SubagentStop": [{"hooks": [_hook_entry("token_usage")]}],
            }
        }
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        self._write(
            tmp_path, hooks_json, "註冊 1 支 hook script\n\n" + _table(("token_usage",))
        )
        assert validate_plugin.check_hooks_reference_coverage().passed

        self._write(
            tmp_path, hooks_json, "註冊 2 支 hook script\n\n" + _table(("token_usage",))
        )
        result = validate_plugin.check_hooks_reference_coverage()
        assert not result.passed
        assert any("註冊 1 支 hook script" in e for e in result.errors)

    def test_script_only_in_heading_outside_table_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        doc = (
            "註冊 7 支 hook script\n\n"
            + _table(_REAL_SCRIPTS_81A0410[:-1])
            + "".join(_REAL_HEADINGS_81A0410)
        )
        self._write(tmp_path, REAL_HOOKS_JSON_81A0410, doc)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_hooks_reference_coverage()

        assert not result.passed
        assert any("hooks/verify_completion.py" in e for e in result.errors)

    def test_chinese_numeral_count_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        doc = "註冊七支 hook script\n\n" + _table(_REAL_SCRIPTS_81A0410)
        self._write(tmp_path, REAL_HOOKS_JSON_81A0410, doc)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_hooks_reference_coverage()

        assert not result.passed
        assert any("阿拉伯數字" in e for e in result.errors)

    def test_missing_doc_is_note_not_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, REAL_HOOKS_JSON_81A0410, None)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_hooks_reference_coverage()

        assert result.passed
        assert result.notes

    def test_missing_hooks_json_is_note_not_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, None, "註冊 1 支 hook script\n")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_hooks_reference_coverage()

        assert result.passed
        assert result.notes

    def test_unparseable_command_is_left_to_check_hook_scripts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        hooks_json = {
            "hooks": {
                "Stop": [
                    {
                        "hooks": [
                            {
                                "type": "command",
                                "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/x.py',
                            },
                            _hook_entry("verify_completion"),
                        ]
                    }
                ]
            }
        }
        self._write(
            tmp_path,
            hooks_json,
            "註冊 1 支 hook script\n\n" + _table(("verify_completion",)),
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        assert validate_plugin.check_hooks_reference_coverage().passed


# ---------------------------------------------------------------------------
# check_contributor_instructions
# ---------------------------------------------------------------------------

# 2026-12-03 實況：81a0410 的 CLAUDE.md 與 AGENTS.md 各自寫了一份共用規則（檔頭「鏡射檔同步」），
# CLAUDE.md 沒有 import AGENTS.md。節錄：保留第一行、檔頭說明第一行與全部標題，每段內文只留第一行。
REAL_CLAUDE_MD_81A0410 = """\
# maigo contributor instructions for Claude Code agents

> **鏡射檔同步**：`CLAUDE.md` 與 `AGENTS.md` 共用下列 contributor conventions。

## Tone

This project is emoji-friendly. When working in this repository

### Agent & narrator emoji — quick-ref (always in context)

**Every mention** of an agent or narrator name in prose, summaries, and chat output

## Hooks vs Skills boundary

- **`hooks/`** = 機器擋。Code-driven 強制檢查，agent 沒得繞過。例：🩵 Tomori 沒寫

## Verification quirks

- **ruff 只能經 pre-commit 跑**：`uv run ruff` 會 `Failed to spawn`；改用
"""

REAL_AGENTS_MD_81A0410 = """\
# maigo contributor instructions for Codex agents

> **鏡射檔同步**：`CLAUDE.md` 與 `AGENTS.md` 共用下列 contributor conventions。

## Tone

This project is emoji-friendly. When working in this repository

### Agent & narrator emoji — quick-ref (always in context)

**Every mention** of an agent or narrator name in prose, summaries, and chat output

## Hooks vs Skills boundary

- **`hooks/`** = machine-enforced checks inside a **Claude Code** session —

## Verification quirks

- **ruff 只能經 pre-commit 跑**：`uv run ruff` 會 `Failed to spawn`；改用
"""

_AGENTS_MD_MINIMAL = (
    "# Contributor instructions\n\n## Tone\n\n- tone\n\n"
    "## Hooks vs Skills boundary\n\n- boundary\n\n"
    "## Verification quirks\n\n- shared rule\n"
)


class TestCheckContributorInstructions:
    def _write(self, tmp_path: Path, claude: str | None, agents: str | None) -> None:
        if claude is not None:
            (tmp_path / "CLAUDE.md").write_text(claude, encoding="utf-8")
        if agents is not None:
            (tmp_path / "AGENTS.md").write_text(agents, encoding="utf-8")

    def test_real_mirrored_layout_2026_12_03_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, REAL_CLAUDE_MD_81A0410, REAL_AGENTS_MD_81A0410)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_contributor_instructions()

        assert not result.passed
        assert any("@AGENTS.md" in e for e in result.errors)
        for heading in (
            "Tone",
            "Agent & narrator emoji — quick-ref (always in context)",
            "Hooks vs Skills boundary",
            "Verification quirks",
        ):
            assert any(f"「{heading}」" in e for e in result.errors), heading

    def test_control_import_only_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, "@AGENTS.md\n", _AGENTS_MD_MINIMAL)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        assert validate_plugin.check_contributor_instructions().passed

    def test_claude_only_section_with_distinct_heading_passes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(
            tmp_path,
            "@AGENTS.md\n\n## Claude Code only\n\n- note\n",
            _AGENTS_MD_MINIMAL,
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        assert validate_plugin.check_contributor_instructions().passed

    def test_leading_blank_lines_and_trailing_spaces_allowed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, "\n\n@AGENTS.md  \n", _AGENTS_MD_MINIMAL)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        assert validate_plugin.check_contributor_instructions().passed

    def test_import_not_on_first_line_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, "# Claude\n\n@AGENTS.md\n", _AGENTS_MD_MINIMAL)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_contributor_instructions()

        assert not result.passed
        assert any("@AGENTS.md" in e and "# Claude" in e for e in result.errors)

    def test_import_path_variant_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, "@./AGENTS.md\n", _AGENTS_MD_MINIMAL)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        assert not validate_plugin.check_contributor_instructions().passed

    def test_half_migrated_duplicate_heading_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        # 構造樣本（非真實事件）：只加了 import 行、沒刪共用段落的中間狀態。
        self._write(
            tmp_path,
            "@AGENTS.md\n\n## Verification quirks\n\n- shared rule\n",
            _AGENTS_MD_MINIMAL,
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_contributor_instructions()

        assert not result.passed
        assert any("Verification quirks" in e for e in result.errors)

    def test_heading_level_is_ignored_when_comparing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(
            tmp_path,
            "@AGENTS.md\n\n### Verification quirks\n\n- shared rule\n",
            _AGENTS_MD_MINIMAL,
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        assert not validate_plugin.check_contributor_instructions().passed

    def test_heading_inside_code_fence_is_ignored(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(
            tmp_path,
            "@AGENTS.md\n\n```markdown\n## Verification quirks\n```\n",
            _AGENTS_MD_MINIMAL,
        )
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        assert validate_plugin.check_contributor_instructions().passed

    # 2026-12-03 審查 check_contributor_instructions 時實測發現：檔首 BOM 看不見，
    # 錯誤訊息原樣印出第一行，讀的人看不出問題在哪。
    def test_leading_bom_fails_with_explicit_message(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, "\ufeff@AGENTS.md\n", _AGENTS_MD_MINIMAL)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_contributor_instructions()

        assert not result.passed
        assert any("BOM" in e for e in result.errors)

    def test_leading_bom_before_other_content_still_names_bom(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, "\ufeff# Claude\n\n@AGENTS.md\n", _AGENTS_MD_MINIMAL)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_contributor_instructions()

        assert not result.passed
        assert any("BOM" in e for e in result.errors)

    # 2026-12-03 審查 check_contributor_instructions 時實測發現：舊的 fenced code
    # 判斷只認三個反引號，`~~~` 圍欄與未閉合圍欄裡的標題被誤判成重複標題。
    @pytest.mark.parametrize(
        ("claude", "passes"),
        [
            pytest.param(
                "@AGENTS.md\n\n~~~markdown\n## Verification quirks\n~~~\n",
                True,
                id="tilde-fence-heading-ignored",
            ),
            pytest.param(
                "@AGENTS.md\n\n```markdown\n## Verification quirks\n",
                True,
                id="unclosed-fence-runs-to-eof",
            ),
            pytest.param(
                "@AGENTS.md\n\n```markdown\nnote\n```\n\n## Verification quirks\n",
                False,
                id="heading-after-closed-fence-fails",
            ),
            pytest.param(
                "@AGENTS.md\n\n````markdown\n```\n## Verification quirks\n````\n",
                True,
                id="four-backtick-fence-not-closed-by-three",
            ),
            pytest.param(
                "@AGENTS.md\n\n````markdown\n```\n````\n\n## Verification quirks\n",
                False,
                id="heading-after-four-backtick-close-fails",
            ),
            pytest.param(
                "@AGENTS.md\n\n~~~markdown\n```\n## Verification quirks\n",
                True,
                id="tilde-fence-not-closed-by-backticks",
            ),
            pytest.param(
                "@AGENTS.md\n\n    ```\n## Verification quirks\n",
                False,
                id="four-space-indent-is-not-a-fence-opener",
            ),
            pytest.param(
                "@AGENTS.md\n\n```markdown\n``` trailing\n## Verification quirks\n",
                True,
                id="closer-with-trailing-text-keeps-fence-open",
            ),
            pytest.param(
                "@AGENTS.md\n\n~~~~markdown\n~~~\n## Verification quirks\n",
                True,
                id="shorter-tilde-closer-keeps-fence-open",
            ),
        ],
    )
    def test_fence_handling_follows_commonmark(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        claude: str,
        passes: bool,
    ):
        self._write(tmp_path, claude, _AGENTS_MD_MINIMAL)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        assert validate_plugin.check_contributor_instructions().passed is passes

    @pytest.mark.parametrize(
        ("claude", "agents", "expected"),
        [
            pytest.param("@AGENTS.md\n", None, "AGENTS.md 不存在", id="agents-missing"),
            pytest.param(
                None, _AGENTS_MD_MINIMAL, "CLAUDE.md 不存在", id="claude-missing"
            ),
            pytest.param(
                "@AGENTS.md\n",
                "# Contributor instructions\n\nNo shared section\n",
                "AGENTS.md 缺",
                id="agents-missing-section",
            ),
            pytest.param("", _AGENTS_MD_MINIMAL, "空檔", id="claude-empty"),
        ],
    )
    def test_missing_input_fails(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        claude: str | None,
        agents: str | None,
        expected: str,
    ):
        self._write(tmp_path, claude, agents)
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_contributor_instructions()

        assert not result.passed
        assert any(expected in e for e in result.errors)

    def test_symlinked_claude_md_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        self._write(tmp_path, None, _AGENTS_MD_MINIMAL)
        os.symlink("AGENTS.md", tmp_path / "CLAUDE.md")
        monkeypatch.setattr(validate_plugin, "ROOT", tmp_path)

        result = validate_plugin.check_contributor_instructions()

        assert not result.passed
        assert any("symlink" in e for e in result.errors)


# ---------------------------------------------------------------------------
# main() happy-path integration (M-1)
# ---------------------------------------------------------------------------


class TestMain:
    def test_main_all_checks_pass(
        self, plugin_tree: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(validate_plugin, "ROOT", plugin_tree)
        exit_code = validate_plugin.main()
        assert exit_code == 0
