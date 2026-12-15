"""Build SDK and MCP agent guides from ``src/rapidata/_skill_src/``.

Usage:
    uv run python scripts/build_skill.py          # Build _skill/ and _skill_mcp/
    uv run python scripts/build_skill.py --check  # Fail if any committed guide is stale
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
import tempfile
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    import tomli as tomllib  # type: ignore[no-redef]

Audience = Literal["sdk", "mcp"]
BlockAudience = Literal["all", "sdk", "mcp", "none"]

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE_DIR = REPO_ROOT / "src" / "rapidata" / "_skill_src"
DEFAULT_SDK_DIR = REPO_ROOT / "src" / "rapidata" / "_skill"
DEFAULT_MCP_DIR = REPO_ROOT / "src" / "rapidata" / "_skill_mcp"

MAX_GUIDE_BYTES = 20_000

_VALID_BLOCK_AUDIENCES: frozenset[str] = frozenset({"all", "sdk", "mcp", "none"})
_MARKER_COMMENT_RE = re.compile(r"^\s*<!--\s*(.*?)\s*-->\s*$")
_PLACEHOLDER_ANY_RE = re.compile(r"\{\{([^}]*)\}\}")
_PLACEHOLDER_SPEC_RE = re.compile(
    r"^([a-z][a-z0-9_-]*):([a-z][a-z0-9_-]*)(?:=([^{}=]+))?$"
)
_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$")
_PYTHON_FENCE_RE = re.compile(
    r"^[ ]{0,3}(?:`{3,}|~{3,})\s*(?:python|py)(?:\b|$)", re.IGNORECASE | re.MULTILINE
)
_TABLE_ROW_RE = re.compile(r"^\s*\|")
_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
_LIST_ITEM_RE = re.compile(r"^([ \t]*)(?:[-*+]|\d+\.)[ \t]+")
_SDK_CALL_PARAM_RE = re.compile(r"\([^)]*\)")
_SDK_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*")


@dataclass(frozen=True)
class Marker:
    audience: BlockAudience
    mcp_guides: tuple[str, ...] = ()


@dataclass(frozen=True)
class NameEntry:
    kind: str
    id: str
    sdk: str
    mcp: str | None
    value: Literal["bool", "int"] | None = None
    tasks: tuple[str, ...] = ()
    description: str = ""
    minimum: int | None = None
    maximum: int | None = None


@dataclass(frozen=True)
class Names:
    entries: dict[tuple[str, str], NameEntry]
    groups: dict[str, tuple[str, ...]]
    sdk_only_identifiers: tuple[str, ...]
    guide_tasks: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> Names:
        return load_names(path)

    def resolve(
        self,
        kind: str,
        name_id: str,
        audience: Audience,
        arg: str | None = None,
    ) -> str | None:
        key = (kind, name_id)
        entry = self.entries.get(key)
        if entry is None:
            raise ValueError(f"Unknown placeholder '{{{{{kind}:{name_id}}}}}'")

        if arg is not None:
            if entry.kind != "setting" or entry.value != "int":
                raise ValueError(
                    f"Value argument '={arg}' is only valid on int settings, "
                    f"not '{{{{{kind}:{name_id}}}}}'"
                )

        if audience == "sdk":
            if arg is None:
                return entry.sdk
            return _SDK_CALL_PARAM_RE.sub(f"({arg})", entry.sdk, count=1)

        if entry.mcp is None:
            return None
        if arg is not None:
            return f"settings.{entry.id}: {arg}"
        return entry.mcp

    def expand_guides(
        self, specs: Sequence[str], all_guides: Collection[str]
    ) -> set[str]:
        expanded: set[str] = set()
        for spec in specs:
            if spec == "all":
                expanded.update(all_guides)
            elif spec in self.groups:
                expanded.update(self.groups[spec])
            elif spec in all_guides:
                expanded.add(spec)
            else:
                raise ValueError(
                    f"Unknown mcp-guides target {spec!r}; expected 'all', a group "
                    f"in names.toml, or a known guide name"
                )
        return expanded


def extract_sdk_identifier(sdk_expr: str) -> str:
    match = _SDK_IDENTIFIER_RE.match(sdk_expr)
    if not match:
        raise ValueError(f"Cannot extract identifier from sdk name {sdk_expr!r}")
    return match.group(0)


def load_names(path: Path) -> Names:
    raw: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
    entries: dict[tuple[str, str], NameEntry] = {}
    groups: dict[str, tuple[str, ...]] = {}
    guide_tasks: dict[str, tuple[str, ...]] = {}
    sdk_only_ids: list[str] = []

    for section, table in raw.items():
        if not isinstance(table, dict):
            raise ValueError(f"Expected table for [{section}] in {path}")
        if section == "group":
            for group_name, spec in table.items():
                guides = spec.get("guides")
                if not isinstance(guides, list) or not all(
                    isinstance(g, str) for g in guides
                ):
                    raise ValueError(
                        f"[group.{group_name}] must define guides as a list of strings"
                    )
                groups[group_name] = tuple(guides)
            continue
        if section == "guide":
            for guide_name, spec in table.items():
                tasks_of_guide = spec.get("tasks")
                if not isinstance(tasks_of_guide, list) or not all(
                    isinstance(t, str) for t in tasks_of_guide
                ):
                    raise ValueError(
                        f"[guide.{guide_name}] must define tasks as a list of strings"
                    )
                guide_tasks[guide_name] = tuple(tasks_of_guide)
            continue

        for name_id, spec in table.items():
            if not isinstance(spec, dict):
                raise ValueError(f"Expected table for [{section}.{name_id}] in {path}")
            sdk = spec.get("sdk")
            if not isinstance(sdk, str) or not sdk:
                raise ValueError(f"[{section}.{name_id}] must define a non-empty 'sdk'")

            mcp_raw = spec.get("mcp")
            value: Literal["bool", "int"] | None = None
            tasks: tuple[str, ...] = ()

            if section == "setting":
                raw_value = spec.get("value", "bool")
                if raw_value not in ("bool", "int"):
                    raise ValueError(
                        f"[setting.{name_id}] has invalid value {raw_value!r}"
                    )
                value = raw_value
                raw_tasks = spec.get("tasks", [])
                if not isinstance(raw_tasks, list) or not all(
                    isinstance(t, str) for t in raw_tasks
                ):
                    raise ValueError(
                        f"[setting.{name_id}] 'tasks' must be a list of strings"
                    )
                tasks = tuple(raw_tasks)
                if mcp_raw is False:
                    mcp: str | None = None
                elif isinstance(mcp_raw, str):
                    mcp = mcp_raw
                elif mcp_raw is None:
                    mcp = (
                        f"settings.{name_id}: true"
                        if value == "bool"
                        else f"settings.{name_id}: <int>"
                    )
                else:
                    raise ValueError(
                        f"[setting.{name_id}] 'mcp' must be false or a string"
                    )
            else:
                if mcp_raw is False:
                    mcp = None
                elif isinstance(mcp_raw, str) and mcp_raw:
                    mcp = mcp_raw
                else:
                    raise ValueError(
                        f"[{section}.{name_id}] must define 'mcp' as false or a non-empty string"
                    )

            entry = NameEntry(
                kind=section,
                id=name_id,
                sdk=sdk,
                mcp=mcp,
                value=value,
                tasks=tasks,
                description=str(spec.get("description", "")),
                minimum=spec.get("min"),
                maximum=spec.get("max"),
            )
            entries[(section, name_id)] = entry
            if mcp is None:
                sdk_only_ids.append(extract_sdk_identifier(sdk))

    return Names(
        entries=entries,
        groups=groups,
        sdk_only_identifiers=tuple(sorted(set(sdk_only_ids))),
        guide_tasks=guide_tasks,
    )


def parse_marker(line: str, lineno: int) -> Marker | None:
    comment_match = _MARKER_COMMENT_RE.match(line.rstrip("\r\n"))
    if not comment_match:
        return None
    inner = comment_match.group(1)
    if not re.match(r"^for\b", inner):
        return None

    audience: str | None = None
    mcp_guides: tuple[str, ...] = ()
    for part in inner.split(";"):
        part = part.strip()
        if not part:
            continue
        if ":" not in part:
            raise ValueError(f"Line {lineno}: invalid directive {part!r} in marker")
        key, raw_val = (p.strip() for p in part.split(":", 1))
        if key == "for":
            if raw_val not in _VALID_BLOCK_AUDIENCES:
                raise ValueError(
                    f"Line {lineno}: unknown audience {raw_val!r}; "
                    f"expected one of {sorted(_VALID_BLOCK_AUDIENCES)}"
                )
            audience = raw_val
        elif key == "mcp-guides":
            targets = tuple(t.strip() for t in raw_val.split(",") if t.strip())
            if not targets:
                raise ValueError(f"Line {lineno}: empty 'mcp-guides' directive")
            mcp_guides = targets
        else:
            raise ValueError(f"Line {lineno}: unknown marker directive {key!r}")

    if audience is None:
        raise ValueError(f"Line {lineno}: marker missing 'for:' directive")
    return Marker(audience=audience, mcp_guides=mcp_guides)  # type: ignore[arg-type]


def detect_fence_open(line: str) -> tuple[str, int] | None:
    match = _FENCE_OPEN_RE.match(line.rstrip("\r\n"))
    if not match:
        return None
    fence, info = match.groups()
    if fence[0] == "`" and "`" in info:
        return None
    return fence[0], len(fence)


def is_fence_close(line: str, fence_char: str, fence_len: int) -> bool:
    stripped = line.rstrip("\r\n")
    match = re.match(r"^[ ]{0,3}(`{3,}|~{3,})[ \t]*$", stripped)
    return bool(
        match and match.group(1)[0] == fence_char and len(match.group(1)) >= fence_len
    )


def is_table_row(line: str) -> bool:
    stripped = line.rstrip("\r\n")
    return bool(
        _TABLE_ROW_RE.match(stripped) and not _TABLE_SEPARATOR_RE.match(stripped)
    )


def match_list_item_indent(line: str) -> int | None:
    match = _LIST_ITEM_RE.match(line)
    if not match:
        return None
    return len(match.group(1).expandtabs(4))


def measure_line_indent(line: str) -> int:
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip(" "))


def has_indented_continuation(
    lines: Sequence[str], start: int, base_indent: int
) -> bool:
    for raw in lines[start:]:
        if parse_marker(raw, 0) is not None:
            return False
        if raw.strip():
            return measure_line_indent(raw) > base_indent
    return False


def resolve_line_placeholders(
    line: str, audience: Audience, names: Names, lineno: int
) -> tuple[str, bool]:
    has_sdk_only = False

    def replace(match: re.Match[str]) -> str:
        nonlocal has_sdk_only
        raw_spec = match.group(1)
        spec_match = _PLACEHOLDER_SPEC_RE.match(raw_spec)
        if not spec_match:
            raise ValueError(f"Line {lineno}: invalid placeholder '{{{{{raw_spec}}}}}'")
        kind, name_id, arg = spec_match.groups()
        resolved = names.resolve(kind, name_id, audience, arg)
        if resolved is None:
            has_sdk_only = True
            return match.group(0)
        return resolved

    rendered = _PLACEHOLDER_ANY_RE.sub(replace, line)
    return rendered, has_sdk_only


def render_filtered_lines(
    source: str,
    audience: Audience,
    names: Names,
    *,
    is_block_active: Any,
) -> str:
    lines = source.splitlines(keepends=True)
    marker = Marker(audience="all")
    fence: tuple[str, int] | None = None
    dropping_list_indent: int | None = None
    out: list[str] = []

    for idx, line in enumerate(lines):
        lineno = idx + 1
        if fence is None:
            parsed = parse_marker(line, lineno)
            if parsed is not None:
                marker = parsed
                dropping_list_indent = None
                continue

        if not is_block_active(marker):
            if fence is None:
                fence = detect_fence_open(line)
            elif is_fence_close(line, fence[0], fence[1]):
                fence = None
            continue

        if fence is not None:
            if is_fence_close(line, fence[0], fence[1]):
                fence = None
            if dropping_list_indent is None:
                out.append(line)
            continue

        opened = detect_fence_open(line)
        if opened is not None:
            fence = opened
            if dropping_list_indent is not None:
                if measure_line_indent(line) <= dropping_list_indent:
                    dropping_list_indent = None
                    out.append(line)
            else:
                out.append(line)
            continue

        if dropping_list_indent is not None:
            if not line.strip():
                if has_indented_continuation(lines, idx + 1, dropping_list_indent):
                    continue
                dropping_list_indent = None
                out.append(line)
                continue
            if measure_line_indent(line) > dropping_list_indent:
                continue
            dropping_list_indent = None

        rendered, has_sdk_only = resolve_line_placeholders(
            line, audience, names, lineno
        )
        if has_sdk_only:
            if is_table_row(line):
                continue
            item_indent = match_list_item_indent(line)
            if item_indent is not None:
                dropping_list_indent = item_indent
                continue
            raise ValueError(
                f"Line {lineno}: SDK-only placeholder (mcp = false) cannot appear in "
                "running text of an MCP guide; move this sentence into a "
                "'<!-- for: sdk -->' section"
            )
        out.append(rendered)

    text = "".join(out)
    if audience == "mcp":
        return normalize_mcp_markdown(text)
    return text


def normalize_mcp_markdown(text: str) -> str:
    spaced: list[str] = []
    fence: tuple[str, int] | None = None
    for line in text.splitlines(keepends=True):
        if fence is None:
            opened = detect_fence_open(line)
            if opened is not None:
                fence = opened
            elif (
                re.match(r"^#{1,6} ", line)
                and spaced
                and spaced[-1].strip()
                and not _MARKER_COMMENT_RE.match(spaced[-1].rstrip("\r\n"))
            ):
                spaced.append("\n")
        elif is_fence_close(line, fence[0], fence[1]):
            fence = None
        spaced.append(line)
    collapsed = re.sub(r"\n{3,}", "\n\n", "".join(spaced))
    stripped = collapsed.strip("\n")
    return f"{stripped}\n" if stripped else ""


def render_guide(source: str, audience: Audience, names: Names) -> str:
    return render_filtered_lines(
        source,
        audience,
        names,
        is_block_active=lambda m: m.audience in ("all", audience),
    )


def validate_skill_markers(
    skill_source: str, names: Names, all_guides: Collection[str]
) -> None:
    marker = Marker(audience="all")
    fence: tuple[str, int] | None = None
    for lineno, line in enumerate(skill_source.splitlines(keepends=True), start=1):
        if fence is None:
            parsed = parse_marker(line, lineno)
            if parsed is not None:
                marker = parsed
                if parsed.mcp_guides:
                    names.expand_guides(parsed.mcp_guides, all_guides)
                continue
            fence = detect_fence_open(line)
        elif is_fence_close(line, fence[0], fence[1]):
            fence = None

        if line.strip() and marker.audience in ("all", "mcp") and not marker.mcp_guides:
            raise ValueError(
                f"SKILL.md line {lineno}: block marked 'for: {marker.audience}' "
                "must declare 'mcp-guides: ...' so shared blocks know where to go"
            )


def render_shared_blocks(
    skill_source: str,
    guide: str,
    names: Names,
    all_guides: Collection[str],
) -> str:
    def include_block(marker: Marker) -> bool:
        if marker.audience not in ("all", "mcp") or not marker.mcp_guides:
            return False
        return guide in names.expand_guides(marker.mcp_guides, all_guides)

    return render_filtered_lines(
        skill_source,
        "mcp",
        names,
        is_block_active=include_block,
    )


def combine_shared_and_guide(shared: str, guide_body: str) -> str:
    if not shared:
        return normalize_mcp_markdown(guide_body)
    lines = guide_body.splitlines(keepends=True)
    if lines and lines[0].startswith("# "):
        heading = lines[0].rstrip("\n")
        rest = "".join(lines[1:]).lstrip("\n")
        combined = f"{heading}\n\n{shared.strip()}\n\n{rest}"
    else:
        combined = f"{shared.strip()}\n\n{guide_body.lstrip()}"
    return normalize_mcp_markdown(combined)


def describe_setting_value(entry: NameEntry) -> str:
    if entry.value == "bool":
        return "`true`"
    if entry.minimum is not None and entry.maximum is not None:
        return f"integer, {entry.minimum} to {entry.maximum}"
    if entry.minimum is not None:
        return f"integer, {entry.minimum} or more"
    return "integer"


def render_settings_reference(names: Names, guide: str) -> str:
    """Every setting the MCP takes for the guide's job types, as one table."""
    guide_tasks = names.guide_tasks[guide]
    rows = []
    for (kind, _), entry in names.entries.items():
        if kind != "setting" or entry.mcp is None:
            continue
        fitting = [task for task in guide_tasks if task in entry.tasks]
        if not fitting:
            continue
        if not entry.description:
            raise ValueError(f"[setting.{entry.id}] needs a description")
        only = (
            ""
            if len(fitting) == len(guide_tasks)
            else f" Only for {', '.join(task.replace('_', ' ') for task in fitting)}."
        )
        rows.append(
            f"| `settings.{entry.id}` | {describe_setting_value(entry)} "
            f"| {entry.description}{only} |"
        )
    return "\n".join(
        [
            "## Every setting of this job type",
            "",
            "Pass the ones you need in `settings` and leave out the rest.",
            "",
            "| Setting | Value | What it does |",
            "|---|---|---|",
            *rows,
            "",
        ]
    )


def strip_code_fences(text: str) -> str:
    out: list[str] = []
    fence: tuple[str, int] | None = None
    for line in text.splitlines(keepends=True):
        if fence is None:
            opened = detect_fence_open(line)
            if opened is not None:
                fence = opened
                continue
            out.append(line)
        elif is_fence_close(line, fence[0], fence[1]):
            fence = None
    return "".join(out)


def validate_mcp_guide(text: str, names: Names, name: str) -> None:
    if _PYTHON_FENCE_RE.search(text):
        raise ValueError(f"MCP guide {name} contains a Python code block")
    unframed = strip_code_fences(text)
    leftover = _PLACEHOLDER_ANY_RE.findall(unframed)
    if leftover:
        raise ValueError(f"MCP guide {name} has unresolved placeholders: {leftover}")
    if re.search(r"<!--\s*for\b", unframed):
        raise ValueError(f"MCP guide {name} has leftover audience marker")
    for identifier in names.sdk_only_identifiers:
        if re.search(rf"\b{re.escape(identifier)}\b", text):
            raise ValueError(
                f"MCP guide {name} contains SDK-only identifier {identifier!r}"
            )
    size = len(text.encode("utf-8"))
    if size >= MAX_GUIDE_BYTES:
        raise ValueError(
            f"MCP guide {name} is {size} bytes (limit is {MAX_GUIDE_BYTES})"
        )


def collect_known_guides(source_dir: Path, sdk_dir: Path, names: Names) -> set[str]:
    guides: set[str] = set()
    for directory in (source_dir, sdk_dir):
        if directory.is_dir():
            for path in directory.glob("*.md"):
                if path.name != "SKILL.md":
                    guides.add(path.stem)
    for group_guides in names.groups.values():
        guides.update(group_guides)
    return guides


def build_all_guides(source_dir: Path, sdk_dir: Path, mcp_dir: Path) -> None:
    names = load_names(source_dir / "names.toml")
    all_guides = collect_known_guides(source_dir, sdk_dir, names)

    sdk_dir.mkdir(parents=True, exist_ok=True)
    mcp_dir.mkdir(parents=True, exist_ok=True)

    skill_path = source_dir / "SKILL.md"
    skill_source = (
        skill_path.read_text(encoding="utf-8") if skill_path.is_file() else None
    )
    if skill_source is not None:
        validate_skill_markers(skill_source, names, all_guides)

    written_mcp: set[str] = set()
    for src_path in sorted(source_dir.glob("*.md")):
        source = src_path.read_text(encoding="utf-8")
        sdk_text = render_guide(source, "sdk", names)
        (sdk_dir / src_path.name).write_text(sdk_text, encoding="utf-8")

        if src_path.name == "SKILL.md":
            continue

        mcp_body = render_guide(source, "mcp", names)
        if not mcp_body:
            continue

        shared = (
            render_shared_blocks(skill_source, src_path.stem, names, all_guides)
            if skill_source is not None
            else ""
        )
        mcp_text = combine_shared_and_guide(shared, mcp_body)
        if src_path.stem in names.guide_tasks:
            mcp_text = (
                f"{mcp_text.rstrip()}\n\n"
                f"{render_settings_reference(names, src_path.stem)}"
            )
        validate_mcp_guide(mcp_text, names, src_path.name)
        (mcp_dir / src_path.name).write_text(mcp_text, encoding="utf-8")
        written_mcp.add(src_path.name)

    for existing in sorted(mcp_dir.glob("*.md")):
        if existing.name not in written_mcp:
            existing.unlink()


def check_guides_fresh(source_dir: Path, sdk_dir: Path, mcp_dir: Path) -> list[str]:
    differences: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        tmp_sdk = tmp_root / "_skill"
        tmp_mcp = tmp_root / "_skill_mcp"
        # Copy unmigrated guide filenames so SKILL.md mcp-guides validation matches the real repo.
        tmp_sdk.mkdir()
        if sdk_dir.is_dir():
            for existing in sdk_dir.glob("*.md"):
                (tmp_sdk / existing.name).write_text("", encoding="utf-8")

        build_all_guides(source_dir, tmp_sdk, tmp_mcp)

        for src_path in sorted(source_dir.glob("*.md")):
            expected = (tmp_sdk / src_path.name).read_text(encoding="utf-8")
            actual_path = sdk_dir / src_path.name
            actual = (
                actual_path.read_text(encoding="utf-8") if actual_path.is_file() else ""
            )
            if actual != expected:
                diff = "".join(
                    difflib.unified_diff(
                        actual.splitlines(keepends=True),
                        expected.splitlines(keepends=True),
                        fromfile=f"_skill/{src_path.name} (committed)",
                        tofile=f"_skill/{src_path.name} (built)",
                    )
                )
                differences.append(diff)

        expected_mcp = {p.name for p in tmp_mcp.glob("*.md")}
        actual_mcp = (
            {p.name for p in mcp_dir.glob("*.md")} if mcp_dir.is_dir() else set()
        )
        for name in sorted(expected_mcp | actual_mcp):
            exp_path = tmp_mcp / name
            act_path = mcp_dir / name
            expected = (
                exp_path.read_text(encoding="utf-8") if exp_path.is_file() else ""
            )
            actual = act_path.read_text(encoding="utf-8") if act_path.is_file() else ""
            if actual != expected:
                diff = "".join(
                    difflib.unified_diff(
                        actual.splitlines(keepends=True),
                        expected.splitlines(keepends=True),
                        fromfile=f"_skill_mcp/{name} (committed)",
                        tofile=f"_skill_mcp/{name} (built)",
                    )
                )
                differences.append(diff)
    return differences


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build SDK and MCP guides from _skill_src/."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify committed _skill/ and _skill_mcp/ match the built output.",
    )
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    parser.add_argument("--sdk-dir", type=Path, default=DEFAULT_SDK_DIR)
    parser.add_argument("--mcp-dir", type=Path, default=DEFAULT_MCP_DIR)
    args = parser.parse_args(argv)

    if args.check:
        diffs = check_guides_fresh(args.source_dir, args.sdk_dir, args.mcp_dir)
        if diffs:
            print(
                "Built guides are out of date. Run: uv run python scripts/build_skill.py\n",
                file=sys.stderr,
            )
            for diff in diffs:
                print(diff, file=sys.stderr)
            return 1
        return 0

    build_all_guides(args.source_dir, args.sdk_dir, args.mcp_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
