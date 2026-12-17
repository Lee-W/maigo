from scripts.prompt_baseline import measure


def test_costs_count_unique_direct_documents_only(tmp_path):
    for name in ("skills/example", "commands"):
        (tmp_path / name).mkdir(parents=True)
    skill = "[more](../docs/indirect.md)"
    (tmp_path / "skills/example/SKILL.md").write_text(skill)
    text = "[first](../skills/example/SKILL.md) [again](https://github.com/Lee-W/maigo/blob/main/skills/example/SKILL.md#section) [self](../commands/demo.md)"
    (tmp_path / "commands/demo.md").write_text(text)
    assert measure(tmp_path, len) == {
        "demo": {"command": len(text), "direct_links": len(skill), "files": 1}
    }
