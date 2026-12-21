"""Agent skills that ship with storylog, and copying them into a project.

The skills follow the Agent Skills format (https://agentskills.io): a folder with a
``SKILL.md`` and reference files. Their code examples are generated from the usage
test suite, so they show code that runs.

Agents look for project skills in different folders: ``.agents/skills`` is read by
several (Codex, Gemini CLI, GitHub Copilot, OpenCode, goose, Amp), Claude Code reads
``.claude/skills``. ``python -m storylog skills install`` copies them to either.
"""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path

__all__ = [
    "DEFAULT_DESTINATION",
    "Skill",
    "bundled_skills",
    "install_skills",
    "installed_skills",
    "skill_differences",
    "skills_root",
]

DEFAULT_DESTINATION = Path(".agents/skills")


@dataclass(frozen=True, slots=True)
class Skill:
    """A bundled skill: its folder name and the description agents choose it by."""

    name: str
    description: str
    root: Traversable


def skills_root() -> Traversable:
    """The folder that holds the bundled skills inside the installed package."""
    return files("storylog") / "skills"


def bundled_skills() -> list[Skill]:
    """Every bundled skill, by name."""
    skills = [
        Skill(name=folder.name, description=_frontmatter(folder)["description"], root=folder)
        for folder in skills_root().iterdir()
        if folder.is_dir() and (folder / "SKILL.md").is_file()
    ]
    return sorted(skills, key=lambda skill: skill.name)


def install_skills(
    destination: Path = DEFAULT_DESTINATION,
    names: Sequence[str] = (),
    *,
    force: bool = False,
) -> list[Path]:
    """Copy bundled skills into ``destination``, one folder per skill.

    Args:
        destination: The skills folder of the project or the user, such as
            ``.agents/skills`` or ``.claude/skills``.
        names: The skills to copy; all of them when empty.
        force: Replace skill folders that already exist. Without it, an existing
            folder raises FileExistsError and nothing is copied.

    Returns:
        The folders written.
    """
    available = {skill.name: skill for skill in bundled_skills()}
    unknown = sorted(set(names) - available.keys())
    if unknown:
        msg = f"unknown skills: {', '.join(unknown)}; available: {', '.join(available)}"
        raise ValueError(msg)
    chosen = [available[name] for name in (names or available)]
    targets = [destination / skill.name for skill in chosen]
    existing = [target for target in targets if target.exists()]
    if existing and not force:
        msg = f"already installed: {', '.join(map(str, existing))}; use force to replace"
        raise FileExistsError(msg)
    for skill, target in zip(chosen, targets, strict=True):
        if target.exists():
            shutil.rmtree(target)
        _copy_tree(skill.root, target)
    return targets


def installed_skills(destination: Path = DEFAULT_DESTINATION) -> list[str]:
    """The bundled skills that have a folder in ``destination``, by name."""
    if not destination.is_dir():
        return []
    bundled = {skill.name for skill in bundled_skills()}
    return sorted(p.name for p in destination.iterdir() if p.is_dir() and p.name in bundled)


def skill_differences(destination: Path, name: str) -> list[str]:
    """Files that differ between an installed skill and the bundled one, as relative paths.

    A file missing on either side counts as different. Line endings are ignored, so a
    checkout that converts them does not look stale.
    """
    bundled = next((skill for skill in bundled_skills() if skill.name == name), None)
    if bundled is None:
        msg = f"unknown skill: {name}"
        raise ValueError(msg)
    expected = dict(_files(bundled.root))
    folder = destination / name
    actual = dict(_files(folder)) if folder.is_dir() else {}
    return sorted(
        relative
        for relative in expected.keys() | actual.keys()
        if expected.get(relative) != actual.get(relative)
    )


def _files(root: Traversable, prefix: str = "") -> list[tuple[str, bytes]]:
    found: list[tuple[str, bytes]] = []
    for item in root.iterdir():
        if item.name.startswith((".", "__")):
            continue
        relative = f"{prefix}{item.name}"
        if item.is_dir():
            found.extend(_files(item, f"{relative}/"))
        else:
            found.append((relative, item.read_bytes().replace(b"\r\n", b"\n")))
    return found


def _frontmatter(folder: Traversable) -> dict[str, str]:
    lines = (folder / "SKILL.md").read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---":
        msg = f"{folder.name}/SKILL.md has no frontmatter"
        raise ValueError(msg)
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line == "---":
            return fields
        key, sep, value = line.partition(":")
        if sep and not key.startswith(" "):
            fields[key.strip()] = value.strip()
    msg = f"{folder.name}/SKILL.md has an unterminated frontmatter"
    raise ValueError(msg)


def _copy_tree(source: Traversable, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        if item.name.startswith((".", "__")):
            continue
        if item.is_dir():
            _copy_tree(item, target / item.name)
        else:
            (target / item.name).write_bytes(item.read_bytes())
