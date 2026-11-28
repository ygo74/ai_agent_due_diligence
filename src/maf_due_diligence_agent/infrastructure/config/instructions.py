from pathlib import Path

from .settings import Settings


def load_instructions(settings: Settings) -> str:
    sections = [_read_markdown(settings.agents_file, "AGENTS.md")]
    if settings.workflow_file.exists():
        sections.append(_read_markdown(settings.workflow_file, "WORKFLOW.md"))
    return "\n\n---\n\n".join(section for section in sections if section.strip())


def _read_markdown(path: Path, label: str) -> str:
    try:
        content = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError as exc:
        raise RuntimeError(f"Missing required instruction file {label}: {path}") from exc
    if not content:
        raise RuntimeError(f"Instruction file {label} is empty: {path}")
    return f"# {label}\n\n{content}"
