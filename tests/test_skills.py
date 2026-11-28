"""Tests for :mod:`infrastructure.skills` -- the bundled vc-diligence skill set.

These tests exercise the real ``create_skills_provider`` factory against the
actual ``skills/`` tree checked into the repository (no mocking of
agent-framework internals, no subprocess), verifying that:

* the default/parent-settings skill names load successfully end to end,
* resource discovery (e.g. the vc-diligence validator) actually works,
* the provider is wired with no script-execution surface and read-only
  approvals disabled,
* missing names, unknown names, and duplicate names fail explicitly, and
* a genuine directory collision fails explicitly rather than being silently
  resolved.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from agent_framework import FileSkillsSource, SkillsProvider, SkillsSourceContext

from maf_due_diligence_agent.infrastructure.skills import (
    DEFAULT_SKILL_NAMES,
    SkillCollisionError,
    SkillValidationError,
    create_skills_provider,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = REPO_ROOT / "skills"

ALL_EIGHT_SKILL_NAMES = (
    "vc-diligence",
    "architecture-auditor",
    "tech-brief-orchestrator",
    "causal-probe-specialist",
    "lookout-trajectory-analyst",
    "mecha-infrastructure-expert",
    "sae-rad-factory",
    "superposition-auditor",
)


def test_skills_root_exists_with_expected_bundle() -> None:
    assert SKILLS_ROOT.is_dir()
    on_disk = {p.name for p in SKILLS_ROOT.iterdir() if p.is_dir()}
    assert on_disk == set(ALL_EIGHT_SKILL_NAMES)
    for name in ALL_EIGHT_SKILL_NAMES:
        assert (SKILLS_ROOT / name / "SKILL.md").is_file()


def test_provenance_json_is_valid_and_covers_every_bundled_file() -> None:
    provenance = json.loads((SKILLS_ROOT / "PROVENANCE.json").read_text(encoding="utf-8"))
    assert provenance["upstream_repository"]["owner"] == "harryl6798"
    assert provenance["upstream_repository"]["name"] == "vc-diligence-skill"
    assert (
        provenance["upstream_repository"]["revision"] == "9978984d26051a1f2fd64f4272a201ba14f80c39"
    )
    recorded_names = {entry["name"] for entry in provenance["skills"]}
    for name in ALL_EIGHT_SKILL_NAMES:
        assert name in recorded_names
    for entry in provenance["skills"]:
        assert entry["upstream_git_blob_sha"]
        assert (REPO_ROOT / entry["local_path"]).is_file()


def test_default_skill_names_match_parent_settings_defaults() -> None:
    assert DEFAULT_SKILL_NAMES == (
        "vc-diligence",
        "architecture-auditor",
        "tech-brief-orchestrator",
    )


def test_create_skills_provider_loads_default_names() -> None:
    provider, metadata = create_skills_provider(SKILLS_ROOT, DEFAULT_SKILL_NAMES)

    assert isinstance(provider, SkillsProvider)

    metadata_names = [entry["name"] for entry in metadata]
    assert metadata_names == list(DEFAULT_SKILL_NAMES)

    for entry in metadata:
        assert set(entry) == {"name", "description"}
        assert entry["description"]


def test_create_skills_provider_metadata_only_covers_enabled_skills() -> None:
    _provider, metadata = create_skills_provider(SKILLS_ROOT, ("vc-diligence",))

    assert [entry["name"] for entry in metadata] == ["vc-diligence"]


def test_create_skills_provider_discovers_vc_diligence_validator_resource() -> None:
    source = FileSkillsSource(
        skill_paths=str(SKILLS_ROOT / "vc-diligence"),
        resource_extensions=(".md", ".json", ".yaml", ".yml", ".csv", ".xml", ".txt", ".py"),
    )
    skills = asyncio.run(source.get_skills(SkillsSourceContext(agent=None)))  # type: ignore[arg-type]
    vc_skill = next(skill for skill in skills if skill.frontmatter.name == "vc-diligence")

    resource = asyncio.run(vc_skill.get_resource("validate_excalidraw.py"))
    assert resource is not None


def test_create_skills_provider_can_load_all_eight_bundled_skills() -> None:
    provider, metadata = create_skills_provider(SKILLS_ROOT, ALL_EIGHT_SKILL_NAMES)

    assert isinstance(provider, SkillsProvider)
    metadata_names = {entry["name"] for entry in metadata}
    assert metadata_names == set(ALL_EIGHT_SKILL_NAMES)


def test_underlying_file_skills_source_actually_discovers_skill_content() -> None:
    """Exercise real `FileSkillsSource` discovery/resource-reading end to end.

    This directly validates "actual provider load/resource discovery" against
    the live agent-framework `FileSkillsSource`/`Skill` APIs, independent of
    our own catalog-building code above.
    """
    source = FileSkillsSource(
        skill_paths=str(SKILLS_ROOT / "vc-diligence"),
        resource_extensions=(".md", ".json", ".yaml", ".yml", ".csv", ".xml", ".txt", ".py"),
        script_extensions=(),
    )

    async def _run() -> None:
        skills = await source.get_skills(SkillsSourceContext(agent=None))  # type: ignore[arg-type]
        assert len(skills) == 1
        skill = skills[0]
        assert skill.frontmatter.name == "vc-diligence"

        content = await skill.get_content()
        assert "load_skill" in content
        assert "activate_skill" not in content
        assert "initialize_dossier" in content
        # The original absolute macOS renderer path may be *mentioned* only to
        # explain it is unavailable and must not be used; it must never appear
        # as an instruction to actually invoke it.
        assert "python3 ~/.agents" not in content
        assert "render_excalidraw.py diligence_" not in content

        resource = await skill.get_resource("validate_excalidraw.py")
        assert resource is not None
        resource_content = await resource.read()
        assert "def validate(file_path):" in resource_content

        assert await skill.get_script("validate_excalidraw.py") is None

    asyncio.run(_run())


def test_no_dot_ds_store_files_were_bundled() -> None:
    ds_store_files = list(SKILLS_ROOT.rglob(".DS_Store"))
    assert ds_store_files == []


@pytest.mark.parametrize(
    "enabled_names",
    [
        (),
        ("not-a-real-skill",),
        ("vc-diligence", "not-a-real-skill"),
    ],
)
def test_create_skills_provider_rejects_missing_or_unknown_names(enabled_names) -> None:
    with pytest.raises(SkillValidationError):
        create_skills_provider(SKILLS_ROOT, enabled_names)


def test_create_skills_provider_rejects_duplicate_requested_names() -> None:
    with pytest.raises(SkillValidationError):
        create_skills_provider(SKILLS_ROOT, ("vc-diligence", "vc-diligence"))


def test_create_skills_provider_rejects_nonexistent_skill_path(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(SkillValidationError):
        create_skills_provider(missing, DEFAULT_SKILL_NAMES)


def test_create_skills_provider_raises_explicit_collision_error(tmp_path: Path) -> None:
    """Two directories declaring the same frontmatter `name` must fail loudly."""
    root = tmp_path / "skills"
    for dirname in ("vc-diligence", "vc-diligence-duplicate"):
        skill_dir = root / dirname
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\n"
            "name: vc-diligence\n"
            "description: Duplicate frontmatter name for collision testing.\n"
            "---\n\n"
            "# Duplicate\n",
            encoding="utf-8",
        )

    with pytest.raises(SkillCollisionError):
        create_skills_provider(root, ("vc-diligence",))


@pytest.mark.asyncio
async def test_provider_can_be_created_inside_server_event_loop():
    provider, metadata = create_skills_provider(SKILLS_ROOT, DEFAULT_SKILL_NAMES)
    assert len(metadata) == 3
    skills = await provider._source.get_skills(SkillsSourceContext(agent=None))
    assert {tool.name for tool in provider._create_tools(skills)} == {
        "load_skill",
        "read_skill_resource",
    }
