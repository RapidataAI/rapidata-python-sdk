from __future__ import annotations

import importlib
import pkgutil
import re
from importlib import resources
from pathlib import Path

import pytest

from rapidata.rapidata_client import filter as filter_pkg
from rapidata.rapidata_client import settings as settings_pkg
from rapidata.rapidata_client.filter._base_filter import RapidataFilter
from rapidata.rapidata_client.settings._rapidata_setting import RapidataSetting
from scripts import build_skill

_SDK_TASK_TO_NAMES_TASKS: dict[str, set[str]] = {
    "Classification": {"classification"},
    "Compare": {"comparison", "ranking"},
    "Free Text": {"free_text"},
    "Locate": {"locate"},
    "Draw": {"draw"},
    "Select Words": {"select_words"},
    "Timestamp": {"timestamp"},
}


def _collect_subclasses(pkg, base: type) -> dict[str, type]:
    for module in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
        importlib.import_module(module.name)
    found: dict[str, type] = {}

    def walk(cls: type) -> None:
        for sub in cls.__subclasses__():
            found[sub.__name__] = sub
            walk(sub)

    walk(base)
    return found


def test_committed_guides_are_fresh():
    diffs = build_skill.check_guides_fresh(
        build_skill.DEFAULT_SOURCE_DIR,
        build_skill.DEFAULT_SDK_DIR,
        build_skill.DEFAULT_MCP_DIR,
    )
    assert diffs == [], "\n".join(diffs)
    assert build_skill.main(["--check"]) == 0


def test_every_placeholder_resolves_in_built_guides():
    for folder in (build_skill.DEFAULT_SDK_DIR, build_skill.DEFAULT_MCP_DIR):
        for path in sorted(folder.glob("*.md")):
            unframed = build_skill.strip_code_fences(path.read_text(encoding="utf-8"))
            assert not re.findall(r"\{\{[^}]*\}\}", unframed), path
            assert not re.search(r"<!--\s*for\b", unframed), path


def test_names_table_covers_every_sdk_setting_and_filter():
    names = build_skill.load_names(build_skill.DEFAULT_SOURCE_DIR / "names.toml")

    sdk_settings = _collect_subclasses(settings_pkg, RapidataSetting)
    table_settings = {
        build_skill.extract_sdk_identifier(entry.sdk): entry
        for (kind, _), entry in names.entries.items()
        if kind == "setting"
    }
    assert set(table_settings) == set(sdk_settings)

    for class_name, entry in table_settings.items():
        if entry.mcp is None:
            continue
        supported = getattr(sdk_settings[class_name], "supported_rapid_types", "all")
        if supported == "all":
            continue
        allowed: set[str] = set()
        for sdk_task in supported:
            allowed.update(_SDK_TASK_TO_NAMES_TASKS[sdk_task])
        assert (
            set(entry.tasks) <= allowed
        ), f"{class_name} lists tasks {entry.tasks}, but SDK supports {supported}"

    sdk_filters = _collect_subclasses(filter_pkg, RapidataFilter)
    table_filters = {
        build_skill.extract_sdk_identifier(entry.sdk)
        for (kind, _), entry in names.entries.items()
        if kind == "filter"
    }
    assert table_filters == set(sdk_filters)


EXPECTED_MCP_GUIDES = [
    "audiences.md",
    "benchmark-participants.md",
    "benchmark-results.md",
    "benchmarks.md",
    "billing.md",
    "capabilities.md",
    "classification.md",
    "comparison.md",
    "draw.md",
    "errors.md",
    "filters.md",
    "free_text.md",
    "locate.md",
    "ranking.md",
    "reference.md",
    "select_words.md",
    "settings.md",
]

_MCP_GUIDE_TASKS: dict[str, set[str]] = {
    "classification": {"classification"},
    "comparison": {"comparison"},
    "ranking": {"ranking"},
    "locate": {"locate"},
    "draw": {"draw"},
    "select_words": {"select_words"},
    "free_text": {"free_text"},
    "benchmarks": {"comparison"},
}


def test_every_sdk_guide_is_built_from_source():
    src_files = {p.name for p in build_skill.DEFAULT_SOURCE_DIR.glob("*.md")}
    sdk_files = {p.name for p in build_skill.DEFAULT_SDK_DIR.glob("*.md")}
    assert src_files == sdk_files


def test_mcp_guides_have_no_python_blocks_or_sdk_only_names():
    names = build_skill.load_names(build_skill.DEFAULT_SOURCE_DIR / "names.toml")
    mcp_files = sorted(build_skill.DEFAULT_MCP_DIR.glob("*.md"))
    assert [p.name for p in mcp_files] == EXPECTED_MCP_GUIDES

    creates_job = set(names.groups["creates-job-definition"])
    for path in mcp_files:
        text = path.read_text(encoding="utf-8")
        assert text.startswith("# "), path
        build_skill.validate_mcp_guide(text, names, path.name)
        assert "## Core Concepts" in text, path
        assert "python -m rapidata" not in text, path
        assert "RapidataClient" not in text, path
        assert not re.search(r"\bclient\.", text), path
        if path.stem in creates_job:
            assert "## Task design rules in detail" in text, path
            assert "## Key Gotchas" in text, path
        if path.stem == "audiences":
            assert "## Key Gotchas" in text, path
        if path.stem == "benchmarks":
            assert "Responses per matchup" in text, path


def test_mcp_capabilities_guide_renders_capability_blocks():
    from rapidata import _skill_capabilities

    text = (build_skill.DEFAULT_MCP_DIR / "capabilities.md").read_text(encoding="utf-8")
    assert _skill_capabilities.has_capability_blocks(text)
    for granted, logged_in in (
        (frozenset({"LowResponseCount"}), True),
        (frozenset(), True),
        (None, False),
    ):
        rendered = _skill_capabilities.render_capability_blocks(
            text, granted, logged_in
        )
        assert "<!--" not in rendered


def test_mcp_guides_only_reference_settings_valid_for_their_task():
    names = build_skill.load_names(build_skill.DEFAULT_SOURCE_DIR / "names.toml")
    for path in sorted(build_skill.DEFAULT_MCP_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        referenced = set(re.findall(r"`settings\.([a-z0-9_]+)", text))
        allowed_tasks = _MCP_GUIDE_TASKS.get(path.stem)
        if allowed_tasks is not None:
            assert (
                referenced
            ), f"Expected at least one settings.<id> reference in {path.name}"
        for setting_id in sorted(referenced):
            entry = names.entries.get(("setting", setting_id))
            assert entry is not None, f"Unknown setting {setting_id!r} in {path.name}"
            assert (
                entry.mcp is not None
            ), f"SDK-only setting {setting_id!r} in {path.name}"
            if allowed_tasks is not None:
                assert set(entry.tasks) & allowed_tasks, (
                    f"{path.name} references settings.{setting_id}, "
                    f"which is only enabled for {entry.tasks}"
                )


def test_mcp_guides_list_every_setting_of_their_job_types():
    names = build_skill.load_names(build_skill.DEFAULT_SOURCE_DIR / "names.toml")
    assert set(names.guide_tasks) == {
        "classification",
        "comparison",
        "ranking",
        "locate",
        "draw",
        "select_words",
        "free_text",
    }
    for guide, tasks in names.guide_tasks.items():
        text = (build_skill.DEFAULT_MCP_DIR / f"{guide}.md").read_text(encoding="utf-8")
        table = text.split("## Every setting of this job type", 1)[1]
        listed = set(re.findall(r"^\| `settings\.([a-z0-9_]+)`", table, flags=re.M))
        expected = {
            entry.id
            for (kind, _), entry in names.entries.items()
            if kind == "setting"
            and entry.mcp is not None
            and set(entry.tasks) & set(tasks)
        }
        assert listed == expected, guide


def test_package_resources_expose_mcp_guides_and_names_table():
    pkg = resources.files("rapidata")
    assert pkg.joinpath("_skill_src/names.toml").is_file()
    for name in EXPECTED_MCP_GUIDES:
        assert pkg.joinpath(f"_skill_mcp/{name}").is_file(), name


def _write_sample_names(tmp_path: Path) -> build_skill.Names:
    table = tmp_path / "names.toml"
    table.write_text(
        """
[setting.no_shuffle]
sdk = "NoShuffleSetting()"
tasks = ["classification"]

[setting.play_video_percentage]
sdk = "PlayPercentageVideoSetting(percentage)"
value = "int"
tasks = ["classification", "comparison"]

[stopping.quorum]
sdk = "QuorumStopping(threshold, max_responses)"
mcp = false

[filter.language]
sdk = "LanguageFilter"
mcp = "filters.languages"

[call.create_classification]
sdk = "client.job.create_classification_job_definition"
mcp = "create_classification_job_definition"

[concept.flow]
sdk = "Flow"
mcp = false

[group.creates-job-definition]
guides = ["classification", "comparison"]
""".lstrip(),
        encoding="utf-8",
    )
    return build_skill.load_names(table)


def test_render_guide_filters_audiences_and_resolves_placeholders(tmp_path: Path):
    names = _write_sample_names(tmp_path)
    source = (
        "# Classification\n"
        "\n"
        "Use `{{setting:no_shuffle}}` and `{{setting:play_video_percentage=95}}`.\n"
        "<!-- for: sdk -->\n"
        "SDK only: `{{call:create_classification}}`.\n"
        "<!-- for: mcp -->\n"
        "MCP only: `{{call:create_classification}}`.\n"
        "<!-- for: none -->\n"
        "Unreleased draft note.\n"
        "<!-- for: all -->\n"
        "Filter with `{{filter:language}}`.\n"
    )
    sdk = build_skill.render_guide(source, "sdk", names)
    assert sdk == (
        "# Classification\n"
        "\n"
        "Use `NoShuffleSetting()` and `PlayPercentageVideoSetting(95)`.\n"
        "SDK only: `client.job.create_classification_job_definition`.\n"
        "Filter with `LanguageFilter`.\n"
    )
    mcp = build_skill.render_guide(source, "mcp", names)
    assert mcp == (
        "# Classification\n"
        "\n"
        "Use `settings.no_shuffle: true` and `settings.play_video_percentage: 95`.\n"
        "MCP only: `create_classification_job_definition`.\n"
        "Filter with `filters.languages`.\n"
    )
    assert "Unreleased" not in sdk
    assert "Unreleased" not in mcp


def test_render_guide_leaves_code_blocks_and_capability_comments_untouched(
    tmp_path: Path,
):
    names = _write_sample_names(tmp_path)
    source = (
        "<!-- capability: PreheatBoost -->\n"
        "## Preheat\n"
        "<!-- when enabled -->\n"
        "```json\n"
        '{"literal": "{{setting:no_shuffle}}", "marker": "<!-- for: sdk -->"}\n'
        "```\n"
        "<!-- end capability -->\n"
    )
    for audience in ("sdk", "mcp"):
        out = build_skill.render_guide(source, audience, names)
        assert out == source


def test_mcp_false_drops_table_rows_and_list_items_but_fails_running_text(
    tmp_path: Path,
):
    names = _write_sample_names(tmp_path)
    source = (
        "| Option | Value |\n"
        "|---|---|\n"
        "| Keep order | `{{setting:no_shuffle}}` |\n"
        "| Stop early | `{{stopping:quorum}}` |\n"
        "\n"
        "- **Job**: runs on an audience.\n"
        "- **{{concept:flow}}**: continuous batches.\n"
        "  - Sub-bullet belonging to flow.\n"
        "- **Audience**: annotators.\n"
    )
    sdk = build_skill.render_guide(source, "sdk", names)
    assert "QuorumStopping(threshold, max_responses)" in sdk
    assert "**Flow**: continuous batches." in sdk
    assert "Sub-bullet belonging to flow." in sdk

    mcp = build_skill.render_guide(source, "mcp", names)
    assert "settings.no_shuffle: true" in mcp
    assert "Stop early" not in mcp
    assert "continuous batches" not in mcp
    assert "Sub-bullet belonging to flow" not in mcp
    assert "**Job**: runs on an audience." in mcp
    assert "**Audience**: annotators." in mcp

    bad_prose = "Use `{{stopping:quorum}}` in running text.\n"
    assert "QuorumStopping" in build_skill.render_guide(bad_prose, "sdk", names)
    with pytest.raises(ValueError, match="mcp = false"):
        build_skill.render_guide(bad_prose, "mcp", names)


def test_render_guide_rejects_unknown_placeholders_and_markers(tmp_path: Path):
    names = _write_sample_names(tmp_path)
    with pytest.raises(ValueError, match="Unknown placeholder"):
        build_skill.render_guide("Use {{setting:missing}}.\n", "sdk", names)
    with pytest.raises(ValueError, match="invalid placeholder"):
        build_skill.render_guide("Use {{broken}}.\n", "sdk", names)
    with pytest.raises(ValueError, match="unknown audience"):
        build_skill.render_guide("<!-- for: both -->\nhi\n", "sdk", names)
    with pytest.raises(ValueError, match="only valid on int settings"):
        build_skill.render_guide("{{setting:no_shuffle=1}}\n", "sdk", names)


def test_build_all_guides_injects_shared_blocks_and_cleans_stale_mcp_files(
    tmp_path: Path,
):
    src_dir = tmp_path / "_skill_src"
    sdk_dir = tmp_path / "_skill"
    mcp_dir = tmp_path / "_skill_mcp"
    src_dir.mkdir()
    mcp_dir.mkdir()
    (mcp_dir / "stale.md").write_text("# Old\n", encoding="utf-8")

    _write_sample_names(src_dir)
    (src_dir / "SKILL.md").write_text(
        "<!-- for: sdk -->\n"
        "# Main SDK\n"
        "\n"
        "<!-- for: all; mcp-guides: creates-job-definition -->\n"
        "## Rules\n"
        "\n"
        "Keep it short.\n"
        "\n"
        "<!-- for: all; mcp-guides: all -->\n"
        "## Concepts\n"
        "\n"
        "- **Job**: a run.\n"
        "- **{{concept:flow}}**: SDK only.\n",
        encoding="utf-8",
    )
    (src_dir / "classification.md").write_text(
        "# Classification\n" "\n" "Use `{{setting:no_shuffle}}`.\n",
        encoding="utf-8",
    )
    (src_dir / "flows.md").write_text(
        "<!-- for: sdk -->\n" "# Flows\n" "\n" "SDK only guide.\n",
        encoding="utf-8",
    )

    build_skill.build_all_guides(src_dir, sdk_dir, mcp_dir)

    assert not (mcp_dir / "stale.md").exists()
    assert not (mcp_dir / "SKILL.md").exists()
    assert not (mcp_dir / "flows.md").exists()
    assert (sdk_dir / "flows.md").read_text(
        encoding="utf-8"
    ) == "# Flows\n\nSDK only guide.\n"

    mcp_cls = (mcp_dir / "classification.md").read_text(encoding="utf-8")
    assert mcp_cls == (
        "# Classification\n"
        "\n"
        "## Rules\n"
        "\n"
        "Keep it short.\n"
        "\n"
        "## Concepts\n"
        "\n"
        "- **Job**: a run.\n"
        "\n"
        "Use `settings.no_shuffle: true`.\n"
    )
    assert build_skill.check_guides_fresh(src_dir, sdk_dir, mcp_dir) == []

    (mcp_dir / "classification.md").write_text("# Drifted\n", encoding="utf-8")
    diffs = build_skill.check_guides_fresh(src_dir, sdk_dir, mcp_dir)
    assert len(diffs) == 1
    assert (
        build_skill.main(
            [
                "--check",
                "--source-dir",
                str(src_dir),
                "--sdk-dir",
                str(sdk_dir),
                "--mcp-dir",
                str(mcp_dir),
            ]
        )
        == 1
    )


def test_build_all_guides_rejects_python_block_in_mcp_guide(tmp_path: Path):
    src_dir = tmp_path / "_skill_src"
    src_dir.mkdir()
    _write_sample_names(src_dir)
    (src_dir / "classification.md").write_text(
        "# Classification\n" "\n" "```python\n" "x = 1\n" "```\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Python code block"):
        build_skill.build_all_guides(
            src_dir, tmp_path / "_skill", tmp_path / "_skill_mcp"
        )


def test_validate_skill_markers_requires_mcp_guides_on_shared_blocks(tmp_path: Path):
    names = _write_sample_names(tmp_path)
    with pytest.raises(ValueError, match="mcp-guides"):
        build_skill.validate_skill_markers(
            "<!-- for: all -->\nForgot mcp-guides.\n",
            names,
            {"classification", "comparison"},
        )
    with pytest.raises(ValueError, match="Unknown mcp-guides target"):
        build_skill.validate_skill_markers(
            "<!-- for: all; mcp-guides: nonexistent -->\nBad target.\n",
            names,
            {"classification", "comparison"},
        )
