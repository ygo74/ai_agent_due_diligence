"""Provider construction for the bundled filesystem skills (``/skills``).

This package owns the integration between the agent-framework ``Skills``
subsystem (``agent_framework.SkillsProvider`` / ``agent_framework.FileSkillsSource``)
and the skill bundle checked into the repository root under ``skills/``.

Public surface:

* :func:`create_skills_provider` -- validate a requested set of skill names
  against what is actually available on disk and build a ready-to-use
  :class:`agent_framework.SkillsProvider` plus a JSON-serializable catalog of
  metadata describing what was loaded (useful for advertising skills over
  A2A agent cards or other out-of-band discovery mechanisms).
* :data:`DEFAULT_SKILL_NAMES` -- the default set of skill names this
  deployment enables when the parent application does not override them.
* :class:`SkillValidationError` / :class:`SkillCollisionError` -- explicit,
  typed failures raised instead of silently skipping bad input.
"""

from .provider import (
    DEFAULT_SKILL_NAMES,
    SkillCollisionError,
    SkillValidationError,
    create_skills_provider,
)

__all__ = [
    "DEFAULT_SKILL_NAMES",
    "SkillCollisionError",
    "SkillValidationError",
    "create_skills_provider",
]
