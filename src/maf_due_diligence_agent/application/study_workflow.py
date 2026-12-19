"""Framework-free new/resume study guard.

Explicit user choices authorize dossier creation or resumption. This module
has no dependency on an agent framework or transport.

Design constraints this module exists to satisfy:

* Only an explicit, conservative choice in the caller's *latest* user message
  is ever accepted as consent. Tool outputs, replayed history, and the
  model's own assistant turns are never treated as a choice (callers must
  pass only the newest user message text to :meth:`StudyWorkflowGuard.resolve`).
* Negated or ambiguous phrasing ("pas une nouvelle étude", "not new") fails
  closed: no decision is recorded and the deterministic bilingual question is
  re-asked.
* Once a dossier has been initialized for a session, a second
  ``initialize_dossier`` call is refused (once-only initialization).
* Resuming requires, in order: an authorized dossier id, a successful
  ``list_reports`` call, and a successful ``read_report`` for *every* path
  that listing returned, before any write is authorized.
* State is isolated per authenticated execution identity and per session; a
  caller with no session id gets no cross-call persistence at all (the
  "no-session no persistence assumed" requirement).
* An explicit "repeat due diligence" / "nouvelle due diligence" phrase resets
  the recorded decision for that session so the question is asked again,
  even mid-session.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from threading import Lock
from typing import Literal

StudyMode = Literal["new", "resume"]

#: Bilingual, deterministic question asked whenever the mode is unresolved.
#: Deterministic: produced by code, never the model, so it cannot be skipped,
#: reworded away, or answered by assuming consent.
PENDING_STUDY_QUESTION = (
    "Nouvelle étude ou étude existante ?\n"
    "- `/new` : démarrer une nouvelle étude.\n"
    "- `/list` ou `/resume` sans identifiant : afficher mes dossiers.\n"
    "- `/resume <dossier-id>` : reprendre un dossier connu.\n\n"
    "New study or existing study?\n"
    "- `/new`: start a new study.\n"
    "- `/list` or `/resume` without an ID: show my dossiers.\n"
    "- `/resume <dossier-id>`: resume a known dossier."
)

_LIST_REQUEST = re.compile(
    r"/list|(?:.*\b(?:list(?:e|er|ez)?|affich(?:e|er|ez)|montr(?:e|er|ez)|voir|"
    r"donn(?:e|er|ez)|quels\s+sont|quelles\s+sont|show)\b"
    r"(?:[-\s]+(?:moi|me|la|liste|de|des|les|mes|tous|toutes|my|all|the))*|mes|my)"
    r"\s+(?:dossiers|[ée]tudes|studies)"
    r"(?:\s+(?:existants?|existantes?|disponibles|autorisés|en cours|svp|please))*[?.!\s]*",
    re.IGNORECASE,
)

_DOSSIER_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{16,64}(?![A-Za-z0-9_-])")

_NEW_PHRASES = (
    r"/new",
    r"nouvelle\s+(?:é|e)tude",
    r"new\s+study",
)
_RESUME_PHRASES = (
    r"/resume",
    r"(?:é|e)tude\s+existante",
    r"existing\s+study",
    r"resume\s+study",
    r"reprendre\s+(?:le\s+)?(?:dossier|(?:é|e)tude)",
)
_REPEAT_PHRASES = (
    r"nouvelle\s+due\s+diligence",
    r"new\s+due\s+diligence",
    r"recommencer",
    r"restart\s+study",
    r"nouvelle\s+(?:é|e)valuation",
    r"new\s+evaluation",
)
_NEGATION_WORDS = (
    r"\bpas\b",
    r"\bni\b",
    r"\bnon\b",
    r"\bne\s+pas\b",
    r"\bno\b",
    r"\bnot\b",
    r"\bdon't\b",
    r"\bdo\s+not\b",
)

_new_re = re.compile("|".join(_NEW_PHRASES), re.IGNORECASE)
_resume_re = re.compile("|".join(_RESUME_PHRASES), re.IGNORECASE)
_repeat_re = re.compile("|".join(_REPEAT_PHRASES), re.IGNORECASE)
_negation_re = re.compile("|".join(_NEGATION_WORDS), re.IGNORECASE)
_REPEATED_DD_REQUEST_RE = re.compile(
    r"(?:\b(?:fais|faire|réalise|effectue|lance|souhaite|voudrais|veux|create|do|perform|"
    r"please|want|run|start)\b.{0,80}|^\s*(?:une\s+)?)"
    r"due\s+diligence.{0,80}\b(?:pour|for)\b",
    re.IGNORECASE | re.DOTALL,
)


class StudyWorkflowError(Exception):
    """Raised when a tool is invoked outside the authorized study workflow scope.

    Fail-closed: adapters must treat this as blocking the call, not as a
    recoverable warning.
    """


@dataclass
class StudyDecision:
    """The outcome of resolving the latest user message for this session."""

    mode: StudyMode | None
    dossier_id: str | None
    pending_question: str | None
    reset: bool = False

    @property
    def resolved(self) -> bool:
        return self.pending_question is None


@dataclass
class _SessionState:
    mode: StudyMode | None = None
    requested_dossier_id: str | None = None
    authorized_dossier_id: str | None = None
    initialized: bool = False
    initialize_reserved: bool = False
    listed_paths: frozenset[str] | None = None
    read_paths: set[str] = field(default_factory=set)

    @property
    def reread_complete(self) -> bool:
        return self.listed_paths is not None and self.listed_paths <= self.read_paths


def _parse(text: str) -> tuple[StudyMode | None, str | None, bool, bool]:
    """Parse ``text`` for an explicit, non-negated new/resume/repeat choice.

    Returns ``(mode, dossier_id, is_repeat, explicit_invalid)``. ``mode`` is ``None`` when no
    conservative, unambiguous choice is present (including when the phrase is
    negated), in which case callers must fail closed and re-ask.
    """
    if not isinstance(text, str) or not text.strip():
        return None, None, False, False
    if _repeat_re.search(text):
        return None, None, True, False
    has_new = bool(_new_re.search(text))
    has_resume = bool(_resume_re.search(text))
    if not has_new and not has_resume and _LIST_REQUEST.fullmatch(text.strip()):
        if _negation_re.search(text):
            return None, None, False, True
        return "resume", None, False, False
    if (has_new and has_resume) or ((has_new or has_resume) and "?" in text):
        return None, None, False, True
    if not has_new and not has_resume:
        if _REPEATED_DD_REQUEST_RE.search(text):
            return None, None, True, False
        return None, None, False, False
    if _negation_re.search(text):
        # Explicit choice phrase present alongside a negation word anywhere in
        # the message is treated conservatively as ambiguous/negated.
        return None, None, False, True
    if has_new:
        return "new", None, False, False
    dossier_match = (
        _DOSSIER_TOKEN.search(text.split("/resume", 1)[-1]) if "/resume" in text else None
    )
    if dossier_match is None:
        dossier_match = _DOSSIER_TOKEN.search(text)
    dossier_id = dossier_match.group(0) if dossier_match else None
    return "resume", dossier_id, False, False


class StudyWorkflowGuard:
    """Hard, stateful enforcement of the new/resume study workflow.

    Thread-safe (a single process-wide guard may back concurrent sessions).
    Framework-free: callers (infrastructure adapters) own authenticating the
    caller, deriving the ``session_key``, and invoking the methods below at
    the right points.
    """

    def __init__(self) -> None:
        self._states: dict[str, _SessionState] = {}
        self._lock = Lock()

    def _state(self, session_key: str) -> _SessionState:
        state = self._states.get(session_key)
        if state is None:
            state = _SessionState()
            self._states[session_key] = state
        return state

    def forget(self, session_key: str) -> None:
        """Drop all state for ``session_key`` (e.g. when no session persists)."""
        with self._lock:
            self._states.pop(session_key, None)

    def resolve(self, session_key: str, last_user_text: str) -> StudyDecision:
        """Resolve this turn's mode from only the latest user message.

        Never pass assistant text, tool results, or older history: those are
        untrusted as consent. If the session already has a resolved mode and
        this message carries no new explicit choice or repeat trigger, the
        existing mode is returned unchanged so follow-up turns ("the selected
        dossier is X") keep working without re-asking.
        """
        with self._lock:
            state = self._state(session_key)
            if state.initialize_reserved:
                raise StudyWorkflowError("Dossier initialization is still in progress.")
            mode, dossier_id, is_repeat, explicit_invalid = _parse(last_user_text)
            if _DOSSIER_TOKEN.fullmatch(last_user_text.strip()):
                mode, dossier_id = "resume", last_user_text.strip()
            if explicit_invalid:
                self._states[session_key] = _SessionState()
                return StudyDecision(None, None, PENDING_STUDY_QUESTION)
            if is_repeat:
                self._states[session_key] = _SessionState()
                return StudyDecision(None, None, PENDING_STUDY_QUESTION, reset=True)
            if mode == "new":
                state = _SessionState(mode="new")
                self._states[session_key] = state
                return StudyDecision("new", None, None)
            if mode == "resume":
                if dossier_id:
                    state = _SessionState(
                        mode="resume",
                        requested_dossier_id=dossier_id,
                        authorized_dossier_id=dossier_id,
                    )
                    self._states[session_key] = state
                    return StudyDecision("resume", dossier_id, None)
                self._states[session_key] = _SessionState(mode="resume")
                return StudyDecision("resume", None, None)
            if state.mode is not None:
                return StudyDecision(state.mode, state.requested_dossier_id, None)
            return StudyDecision(None, None, PENDING_STUDY_QUESTION)

    def authorize_dossier_selection(self, session_key: str, dossier_id: str) -> None:
        """Authorize an existing ``dossier_id`` surfaced via ``list_dossiers``.

        Must be called before any ``read_report``/``write_report`` against
        that dossier is allowed in resume mode.
        """
        with self._lock:
            state = self._state(session_key)
            if state.mode != "resume":
                raise StudyWorkflowError(
                    "Dossier selection is only authorized once the session has resolved "
                    "to an existing-study resumption."
                )
            state.requested_dossier_id = dossier_id
            state.authorized_dossier_id = dossier_id
            state.listed_paths = None
            state.read_paths.clear()

    def active_dossier(self, session_key: str) -> str | None:
        with self._lock:
            return self._state(session_key).authorized_dossier_id

    def authorize_read(self, session_key: str, dossier_id: str) -> None:
        with self._lock:
            state = self._state(session_key)
            if state.mode is None or state.authorized_dossier_id != dossier_id:
                raise StudyWorkflowError("Select the study dossier before accessing its reports.")

    def authorize_initialize(self, session_key: str) -> None:
        """Authorize a single ``initialize_dossier`` call for this session.

        Raises :class:`StudyWorkflowError` if the mode is not ``new``, or if a
        dossier was already initialized for this session (once-only).
        """
        with self._lock:
            state = self._state(session_key)
            if state.mode != "new":
                raise StudyWorkflowError(
                    "initialize_dossier is not authorized before the session resolves "
                    "to an explicit new-study choice."
                )
            if state.initialized:
                raise StudyWorkflowError(
                    "initialize_dossier was already called once for this session; "
                    "reinitialization is not authorized."
                )
            if state.initialize_reserved:
                raise StudyWorkflowError(
                    "initialize_dossier is already in progress for this session."
                )
            state.initialize_reserved = True

    def release_initialize(self, session_key: str) -> None:
        """Release an in-flight ``initialize_dossier`` reservation after failure."""
        with self._lock:
            state = self._state(session_key)
            state.initialize_reserved = False

    def record_initialize(self, session_key: str, dossier_id: str) -> None:
        """Record that ``initialize_dossier`` succeeded for this session."""
        with self._lock:
            state = self._state(session_key)
            state.initialized = True
            state.initialize_reserved = False
            state.authorized_dossier_id = dossier_id

    def record_list_reports(self, session_key: str, dossier_id: str, relative_paths) -> None:
        """Record a successful ``list_reports`` call and the paths it returned."""
        with self._lock:
            state = self._state(session_key)
            if state.mode == "resume":
                if not state.requested_dossier_id:
                    raise StudyWorkflowError(
                        "list_reports requires an explicit user-selected dossier id in resume mode."
                    )
                if state.requested_dossier_id != dossier_id:
                    raise StudyWorkflowError("list_reports targeted an unauthorized dossier.")
            elif state.authorized_dossier_id not in (None, dossier_id):
                raise StudyWorkflowError("list_reports targeted an unauthorized dossier.")
            state.authorized_dossier_id = dossier_id
            state.listed_paths = frozenset(relative_paths)
            state.read_paths &= state.listed_paths

    def record_read_report(self, session_key: str, dossier_id: str, relative_path: str) -> None:
        """Record a successful ``read_report`` call toward the reread requirement."""
        with self._lock:
            state = self._state(session_key)
            if state.mode == "resume":
                if not state.requested_dossier_id:
                    raise StudyWorkflowError(
                        "read_report requires an explicit user-selected dossier id in resume mode."
                    )
                if state.requested_dossier_id != dossier_id:
                    raise StudyWorkflowError("read_report targeted an unauthorized dossier.")
            elif state.authorized_dossier_id not in (None, dossier_id):
                raise StudyWorkflowError("read_report targeted an unauthorized dossier.")
            state.authorized_dossier_id = dossier_id
            state.read_paths.add(relative_path)

    def authorize_write(self, session_key: str, dossier_id: str) -> None:
        """Authorize a ``write_report`` call against ``dossier_id``.

        For a new study: the dossier must be the one this session initialized.
        For a resumed study: the dossier must be authorized, ``list_reports``
        must have run, and every listed path must have been reread.
        """
        with self._lock:
            state = self._state(session_key)
            if state.authorized_dossier_id != dossier_id:
                raise StudyWorkflowError(
                    "write_report targeted a dossier that was never authorized in this session."
                )
            if state.mode == "new":
                if not state.initialized:
                    raise StudyWorkflowError(
                        "write_report is not authorized before initialize_dossier succeeds."
                    )
                return
            if state.mode == "resume":
                if not state.reread_complete:
                    raise StudyWorkflowError(
                        "write_report is not authorized until list_reports and a read_report "
                        "for every listed report have both succeeded."
                    )
                return
            raise StudyWorkflowError(
                "write_report is not authorized before a study mode is resolved."
            )
