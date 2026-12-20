"""Observe actual server reporting operations in the current authenticated run."""

from collections.abc import Awaitable, Callable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from uuid import uuid4


@dataclass(frozen=True)
class ReportProgress:
    call_id: str
    name: str
    arguments: Mapping[str, object]
    result: Mapping[str, object] | None = None


Observer = Callable[[ReportProgress], Awaitable[None]]
_OBSERVER: ContextVar[Observer | None] = ContextVar("report_progress", default=None)


@contextmanager
def observe_reports(observer: Observer):
    token = _OBSERVER.set(observer)
    try:
        yield
    finally:
        _OBSERVER.reset(token)


async def report_operation[Result](
    name: str,
    arguments: Mapping[str, object],
    operation: Callable[[], Awaitable[Result]],
    serialize: Callable[[Result], Mapping[str, object]],
) -> Result:
    observer = _OBSERVER.get()
    if observer is None:
        return await operation()
    call_id = f"study_read_{uuid4()}"
    await observer(ReportProgress(call_id, name, arguments))
    try:
        result = await operation()
    except Exception:
        await observer(
            ReportProgress(
                call_id, name, arguments, {"status": "error", "code": "REPORT_OPERATION_FAILED"}
            )
        )
        raise
    await observer(ReportProgress(call_id, name, arguments, serialize(result)))
    return result
