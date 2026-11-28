"""Build an ``agent_framework.SkillsProvider`` from the bundled ``skills/`` tree.

This module is the single integration point between the repository's
filesystem skill bundle (``skills/<name>/SKILL.md``) and the agent-framework
Skills subsystem. See ``skills/PROVENANCE.json`` for the upstream source and
license/permission basis of the bundled skill content.

Design notes
------------
* Skill selection is explicit: callers pass the exact ``enabled_names`` they
  want, rather than the provider silently loading "whatever is on disk".
  Missing names, unknown names, and name collisions all raise immediately
  instead of being skipped with a log warning (which is what
  ``agent_framework.FileSkillsSource`` does on its own).
* Only the directories matching ``enabled_names`` are ever handed to
  ``FileSkillsSource``, so skills that exist on disk but were not requested
  are never discovered, loaded, or advertised to the agent.
* Bundled Python files are read-only resources. Script discovery is disabled
  and ``ReadOnlySkillsProvider`` removes the SDK's generic script tool.
* ``load_skill`` and ``read_skill_resource`` approval is disabled because the
  bundle is a trusted, first-party-reviewed source (see PROVENANCE.json).
  ``run_skill_script`` approval is left at its default (required) since it is
  moot here -- no scripts are ever exposed to run.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import yaml
from agent_framework import (
    FileSkillsSource,
    FunctionTool,
    Skill,
    SkillsProvider,
    SkillsSourceContext,
)

#: Default set of skill names this deployment enables when the parent
#: application does not override the selection. Matches the parent settings
#: default (vc-diligence, architecture-auditor, tech-brief-orchestrator).
DEFAULT_SKILL_NAMES: tuple[str, ...] = (
    "vc-diligence",
    "architecture-auditor",
    "tech-brief-orchestrator",
)

#: File extensions treated as readable skill resources. ``.py`` is included
#: (in addition to agent-framework's own defaults) so that any bundled Python
#: file -- such as the vc-diligence validator -- is discoverable as a
#: read-only resource even though script execution is disabled below.
_RESOURCE_EXTENSIONS: tuple[str, ...] = (
    ".md",
    ".json",
    ".yaml",
    ".yml",
    ".csv",
    ".xml",
    ".txt",
    ".py",
)

#: No script extensions are recognized; the provider separately removes the script tool.
_SCRIPT_EXTENSIONS: tuple[str, ...] = ()

_SKILL_MD_FILENAME = "SKILL.md"


class SkillValidationError(ValueError):
    """Raised when ``enabled_names`` cannot be satisfied by ``skill_path``.

    Covers: an empty/invalid request, a requested name that duplicates
    another requested name, and a requested name that does not match any
    discovered skill directory.
    """


class SkillCollisionError(ValueError):
    """Raised when two or more skill directories declare the same skill name.

    This is a stronger guarantee than ``agent_framework.FileSkillsSource``
    provides on its own: that source silently keeps the first match and logs
    a warning for the rest. Here, a collision among the *requested* skills is
    treated as a hard configuration error.
    """


@dataclass(frozen=True)
class _DiscoveredSkill:
    name: str
    directory: Path
    description: str


def _parse_skill_frontmatter(skill_md_path: Path) -> tuple[str, str]:
    """Extract the ``name`` and ``description`` fields from a SKILL.md file.

    Returns an empty-string pair (which will never match a real request) if
    the file is missing, unreadable, or does not have well-formed YAML
    frontmatter -- discovery simply skips such a directory, matching
    ``FileSkillsSource``'s own tolerant behavior for malformed files.
    """
    try:
        text = skill_md_path.read_text(encoding="utf-8")
    except OSError:
        return "", ""

    if not text.startswith("---"):
        return "", ""
    end = text.find("\n---", 3)
    if end == -1:
        return "", ""
    frontmatter_block = text[3:end]

    try:
        frontmatter = yaml.safe_load(frontmatter_block)
    except yaml.YAMLError:
        return "", ""

    if not isinstance(frontmatter, dict):
        return "", ""

    name = frontmatter.get("name")
    description = frontmatter.get("description")
    if not isinstance(name, str) or not isinstance(description, str):
        return "", ""
    return name, description


def _discover_skill_directories(skill_path: Path) -> dict[str, list[_DiscoveredSkill]]:
    """Scan immediate subdirectories of *skill_path* for ``SKILL.md`` files.

    Returns a mapping of frontmatter ``name`` -> list of directories that
    declare that name (normally a list of one; more than one means a
    collision).
    """
    by_name: dict[str, list[_DiscoveredSkill]] = {}
    for entry in sorted(skill_path.iterdir()):
        if not entry.is_dir():
            continue
        skill_md = entry / _SKILL_MD_FILENAME
        if not skill_md.is_file():
            continue
        name, description = _parse_skill_frontmatter(skill_md)
        if not name:
            continue
        by_name.setdefault(name, []).append(
            _DiscoveredSkill(name=name, directory=entry, description=description)
        )
    return by_name


class ReadOnlySkillsProvider(SkillsProvider):
    def _create_tools(self, skills: list[Skill]) -> list[FunctionTool]:
        # The pinned SDK advertises run_skill_script even with no scripts discovered.
        return [
            tool
            for tool in super()._create_tools(skills)
            if tool.name in {self.LOAD_SKILL_TOOL_NAME, self.READ_SKILL_RESOURCE_TOOL_NAME}
        ]


def create_skills_provider(
    path: Path,
    names: tuple[str, ...],
) -> tuple[SkillsProvider, list[dict[str, str]]]:
    """Build a :class:`SkillsProvider` restricted to the requested skill names.

    Args:
        path: Directory containing one subdirectory per skill, each holding a
            ``SKILL.md`` (e.g. the repository's ``skills/`` tree).
        names: The exact skill names to load, in the order they should be
            advertised. Must be non-empty and free of duplicates.

    Returns:
        A ``(provider, metadata)`` tuple. ``provider`` is a configured
        :class:`agent_framework.SkillsProvider` exposing only the requested
        skills: ``disable_load_skill_approval=True`` and
        ``disable_read_skill_resource_approval=True`` (this factory is only
        ever pointed at the first-party, pre-reviewed bundle under
        ``skills/`` -- a trusted source -- so disabling approval for those
        two read-only tools is safe here; do not reuse this factory for an
        untrusted skill source without reconsidering those flags). The
        source disables script discovery. ``ReadOnlySkillsProvider`` also
        removes the SDK's generic ``run_skill_script`` tool, which would
        otherwise remain advertised even without discovered scripts.
        ``metadata`` is ``[{"name": ..., "description": ...}, ...]`` for
        *only* the enabled skills, in the same order as ``names``, suitable
        for advertising over A2A agent cards or other discovery surfaces.

    Raises:
        SkillValidationError: If ``path`` does not exist or is not a
            directory, if ``names`` is empty or contains a duplicate, or if
            a requested name is not found among the discovered skills.
        SkillCollisionError: If two or more directories under ``path``
            declare the same requested skill name.
    """
    if not isinstance(path, Path):
        path = Path(path)
    if not path.is_dir():
        raise SkillValidationError(f"path '{path}' does not exist or is not a directory.")

    if not names:
        raise SkillValidationError("names must contain at least one skill name.")

    seen: set[str] = set()
    duplicates: list[str] = []
    for name in names:
        if not isinstance(name, str) or not name.strip():
            raise SkillValidationError(f"Invalid skill name in names: {name!r}")
        if name in seen:
            duplicates.append(name)
        seen.add(name)
    if duplicates:
        raise SkillValidationError(f"names contains duplicate name(s): {sorted(set(duplicates))}")

    discovered = _discover_skill_directories(path)

    missing = [name for name in names if name not in discovered]
    if missing:
        available = sorted(discovered)
        raise SkillValidationError(
            f"Requested skill name(s) not found under '{path}': {missing}. "
            f"Available skill names: {available}"
        )

    collisions = {name: discovered[name] for name in names if len(discovered[name]) > 1}
    if collisions:
        detail = {
            name: [str(skill.directory) for skill in matches]
            for name, matches in collisions.items()
        }
        raise SkillCollisionError(
            f"Skill name collision(s) under '{path}': more than one directory declares the "
            f"same frontmatter name: {detail}"
        )

    selected_dirs = [discovered[name][0].directory for name in names]
    if path.is_symlink() or any(
        directory.is_symlink()
        or (directory / _SKILL_MD_FILENAME).is_symlink()
        or not directory.resolve().is_relative_to(path.resolve())
        for directory in selected_dirs
    ):
        raise SkillValidationError("Skills must be regular files within the configured root.")
    directories_by_name = dict(zip(names, selected_dirs, strict=True))

    def safe_resource(skill_name: str, relative_path: str) -> bool:
        directory = directories_by_name[skill_name]
        candidate = directory / relative_path
        return candidate.resolve().is_relative_to(directory.resolve()) and not any(
            part.is_symlink()
            for part in (candidate, *candidate.parents)
            if part != directory and part.is_relative_to(directory)
        )

    source = FileSkillsSource(
        skill_paths=[str(directory) for directory in selected_dirs],
        resource_extensions=_RESOURCE_EXTENSIONS,
        script_extensions=_SCRIPT_EXTENSIONS,
        # Belt-and-suspenders: even if a future edit ever re-enables
        # script_extensions, no file is ever classified as a runnable script.
        script_filter=lambda _skill_name, _relative_path: False,
        resource_filter=safe_resource,
    )

    # Run real discovery once here (synchronously) so that (a) the metadata
    # reflects what agent-framework itself actually parsed and discovered
    # (not just our own lightweight frontmatter scan above), and (b) any
    # problem with a bundled SKILL.md surfaces immediately at provider
    # construction time rather than on the agent's first turn.
    def discover() -> list[Skill]:
        return asyncio.run(source.get_skills(SkillsSourceContext(agent=None)))

    # Uvicorn loads its application factory while an event loop is already running.
    with ThreadPoolExecutor(max_workers=1) as executor:
        discovered_skills = executor.submit(discover).result()
    skills_by_name = {skill.frontmatter.name: skill for skill in discovered_skills}

    unloaded = [name for name in names if name not in skills_by_name]
    if unloaded:
        raise SkillValidationError(
            f"Skill(s) matched a directory but failed to load via FileSkillsSource: {unloaded}. "
            "Check the SKILL.md frontmatter for validation errors (name/description constraints)."
        )

    # Read approvals are disabled only for this trusted bundle, not arbitrary skill sources.
    provider = ReadOnlySkillsProvider(
        source,
        disable_load_skill_approval=True,
        disable_read_skill_resource_approval=True,
        source_id=f"bundled-skills:{path}",
    )

    metadata: list[dict[str, str]] = [
        {
            "name": skills_by_name[name].frontmatter.name,
            "description": skills_by_name[name].frontmatter.description,
        }
        for name in names
    ]

    return provider, metadata
