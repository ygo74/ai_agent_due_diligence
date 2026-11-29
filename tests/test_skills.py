"""Native banking skill discovery, resource loading, and selection rules."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from agent_framework import FileSkillsSource, SkillsProvider, SkillsSourceContext

from maf_due_diligence_agent.config import Settings
from maf_due_diligence_agent.infrastructure.skills import (
    DEFAULT_SKILL_NAMES,
    SkillCollisionError,
    SkillValidationError,
    create_skills_provider,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = REPO_ROOT / "skills"

ALL_EIGHT_SKILL_NAMES = (
    "bank-diligence",
    "architecture-auditor",
    "bank-diligence-orchestrator",
    "cybersecurity-auditor",
    "financial-viability-assessor",
    "operational-resilience-assessor",
    "data-protection-assessor",
    "compliance-contract-assessor",
)


def test_skills_root_exists_with_expected_bundle() -> None:
    assert SKILLS_ROOT.is_dir()
    on_disk = {p.name for p in SKILLS_ROOT.iterdir() if p.is_dir()}
    assert on_disk == set(ALL_EIGHT_SKILL_NAMES)
    for name in ALL_EIGHT_SKILL_NAMES:
        assert (SKILLS_ROOT / name / "SKILL.md").is_file()


def test_default_skill_names_match_parent_settings_defaults() -> None:
    assert DEFAULT_SKILL_NAMES == (
        "bank-diligence",
        "architecture-auditor",
        "bank-diligence-orchestrator",
    )
    assert Settings(_env_file=None).skill_names == DEFAULT_SKILL_NAMES


def test_create_skills_provider_loads_default_names() -> None:
    provider, metadata = create_skills_provider(SKILLS_ROOT, DEFAULT_SKILL_NAMES)

    assert isinstance(provider, SkillsProvider)

    metadata_names = [entry["name"] for entry in metadata]
    assert metadata_names == list(DEFAULT_SKILL_NAMES)

    for entry in metadata:
        assert set(entry) == {"name", "description"}
        assert entry["description"]


def test_create_skills_provider_metadata_only_covers_enabled_skills() -> None:
    _provider, metadata = create_skills_provider(SKILLS_ROOT, ("bank-diligence",))

    assert [entry["name"] for entry in metadata] == ["bank-diligence"]


@pytest.mark.parametrize("resource_name", ["methodology.md", "report-templates.md"])
def test_provider_discovers_banking_methodology_and_templates(resource_name) -> None:
    provider, _ = create_skills_provider(SKILLS_ROOT, DEFAULT_SKILL_NAMES)
    skills = asyncio.run(provider._source.get_skills(SkillsSourceContext(agent=None)))
    bank_skill = next(skill for skill in skills if skill.frontmatter.name == "bank-diligence")
    resource = asyncio.run(bank_skill.get_resource(f"references/{resource_name}"))
    assert resource is not None
    content = asyncio.run(resource.read())
    assert content.strip()
    if resource_name == "methodology.md":
        assert "Baseline domain questionnaire" in content
        for domain in (
            "Technology",
            "Cybersecurity",
            "Resilience",
            "Data protection",
            "Compliance/contract",
            "Financial viability",
        ):
            assert f"| {domain} |" in content
        assert "unknown — insufficient evidence" in content
        assert "blocks a favorable recommendation" in content
    else:
        assert "responsible human reviewer" in content
        assert "not an approval" in content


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
        skill_paths=str(SKILLS_ROOT / "bank-diligence"),
        resource_extensions=(".md", ".json", ".yaml", ".yml", ".csv", ".xml", ".txt", ".py"),
        script_extensions=(),
    )

    async def _run() -> None:
        skills = await source.get_skills(SkillsSourceContext(agent=None))  # type: ignore[arg-type]
        assert len(skills) == 1
        skill = skills[0]
        assert skill.frontmatter.name == "bank-diligence"

        content = await skill.get_content()
        assert "load_skill" in content
        assert "activate_skill" not in content
        assert "initialize_dossier" in content
        assert "Banking Supplier Due Diligence Skill" in content
        assert "read_skill_resource" in content
        assert "references/methodology.md" in content
        assert "references/report-templates.md" in content
        assert "python3 ~/.agents" not in content
        assert "render_excalidraw.py" not in content

        resource = await skill.get_resource("references/report-templates.md")
        assert resource is not None
        resource_content = await resource.read()
        assert "deliverables/diligence-report.md" in resource_content
        assert "deliverables/risk-register.md" in resource_content
        assert await skill.get_script("references/report-templates.md") is None

    asyncio.run(_run())


def test_no_obsolete_or_executable_resources_were_bundled() -> None:
    assert list(SKILLS_ROOT.rglob(".DS_Store")) == []
    assert list(SKILLS_ROOT.rglob("*.py")) == []


@pytest.mark.parametrize(
    "legacy_name",
    [
        "vc-diligence",
        "tech-brief-orchestrator",
        "causal-probe-specialist",
        "lookout-trajectory-analyst",
        "mecha-infrastructure-expert",
        "sae-rad-factory",
        "superposition-auditor",
    ],
)
def test_removed_vc_skill_names_fail_explicitly(legacy_name):
    with pytest.raises(SkillValidationError):
        create_skills_provider(SKILLS_ROOT, (legacy_name,))


@pytest.mark.parametrize(
    "enabled_names",
    [
        (),
        ("not-a-real-skill",),
        ("bank-diligence", "not-a-real-skill"),
    ],
)
def test_create_skills_provider_rejects_missing_or_unknown_names(enabled_names) -> None:
    with pytest.raises(SkillValidationError):
        create_skills_provider(SKILLS_ROOT, enabled_names)


def test_create_skills_provider_rejects_duplicate_requested_names() -> None:
    with pytest.raises(SkillValidationError):
        create_skills_provider(SKILLS_ROOT, ("bank-diligence", "bank-diligence"))


def test_create_skills_provider_rejects_nonexistent_skill_path(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(SkillValidationError):
        create_skills_provider(missing, DEFAULT_SKILL_NAMES)


def test_create_skills_provider_raises_explicit_collision_error(tmp_path: Path) -> None:
    """Two directories declaring the same frontmatter `name` must fail loudly."""
    root = tmp_path / "skills"
    for dirname in ("bank-diligence", "bank-diligence-duplicate"):
        skill_dir = root / dirname
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\n"
            "name: bank-diligence\n"
            "description: Duplicate frontmatter name for collision testing.\n"
            "---\n\n"
            "# Duplicate\n",
            encoding="utf-8",
        )

    with pytest.raises(SkillCollisionError):
        create_skills_provider(root, ("bank-diligence",))


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled_names", [DEFAULT_SKILL_NAMES, ALL_EIGHT_SKILL_NAMES])
async def test_provider_can_be_created_inside_server_event_loop(enabled_names):
    provider, metadata = create_skills_provider(SKILLS_ROOT, enabled_names)
    assert len(metadata) == len(enabled_names)
    skills = await provider._source.get_skills(SkillsSourceContext(agent=None))
    assert {tool.name for tool in provider._create_tools(skills)} == {
        "load_skill",
        "read_skill_resource",
    }
