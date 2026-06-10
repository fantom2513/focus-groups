"""
RED-phase tests for Task 2.2 — production foundation.
  2.2a: enqueue_session wrapper
  2.2b: fail_stale_running + startup event
  2.2c: prompt render error wrapping
"""
from __future__ import annotations

import asyncio
import pytest
from unittest.mock import patch, MagicMock

from src import storage
from src.schemas import SessionStatus


# ─── fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clear_storage():
    storage.products.clear()
    storage.personas.clear()
    storage.hypotheses.clear()
    storage.sessions.clear()
    yield
    storage.products.clear()
    storage.personas.clear()
    storage.hypotheses.clear()
    storage.sessions.clear()


def _make_session(status: SessionStatus):
    """Create a minimal Session object in storage with the given status."""
    from src.schemas import Session
    s = Session(
        hypothesis_id="hyp-x",
        persona_ids=["p1"],
        rounds_config=1,
    )
    s.status = status
    storage.sessions[s.id] = s
    return s


# ─── 2.2a: enqueue_session wrapper ───────────────────────────────────────────


def test_enqueue_session_exists():
    """enqueue_session must be importable from session_service."""
    from src.services import session_service
    assert callable(session_service.enqueue_session)


def test_enqueue_session_is_async():
    """enqueue_session must be a coroutine function."""
    import inspect
    from src.services import session_service
    assert inspect.iscoroutinefunction(session_service.enqueue_session)


def test_enqueue_session_schedules_run(monkeypatch):
    """enqueue_session must schedule run_session via asyncio.create_task."""
    from src.services import session_service

    created_coros = []

    def fake_create_task(coro):
        created_coros.append(coro)
        # close the coroutine to avoid ResourceWarning
        coro.close()
        return MagicMock()

    monkeypatch.setattr(asyncio, "create_task", fake_create_task)

    async def _run():
        await session_service.enqueue_session("test-id")

    asyncio.get_event_loop().run_until_complete(_run())
    assert len(created_coros) == 1


# ─── 2.2b: fail_stale_running ────────────────────────────────────────────────


def test_fail_stale_running_returns_zero_when_no_running():
    """fail_stale_running returns 0 when no sessions are running."""
    _make_session(SessionStatus.completed)
    _make_session(SessionStatus.failed)
    _make_session(SessionStatus.pending)

    count = storage.fail_stale_running()
    assert count == 0


def test_fail_stale_running_marks_running_as_failed():
    """fail_stale_running must mark running sessions as failed and return count."""
    s1 = _make_session(SessionStatus.running)
    s2 = _make_session(SessionStatus.running)
    _make_session(SessionStatus.completed)

    count = storage.fail_stale_running()
    assert count == 2

    assert storage.sessions[s1.id].status == SessionStatus.failed
    assert storage.sessions[s2.id].status == SessionStatus.failed


def test_fail_stale_running_sets_error_message():
    """fail_stale_running must set the error field on affected sessions."""
    s = _make_session(SessionStatus.running)

    storage.fail_stale_running("прервано рестартом сервиса")
    assert storage.sessions[s.id].error == "прервано рестартом сервиса"


def test_fail_stale_running_custom_message():
    """fail_stale_running must use the provided error_message."""
    s = _make_session(SessionStatus.running)

    storage.fail_stale_running("custom error")
    assert storage.sessions[s.id].error == "custom error"


def test_fail_stale_running_does_not_affect_non_running():
    """fail_stale_running must not change non-running sessions."""
    s_completed = _make_session(SessionStatus.completed)
    s_pending = _make_session(SessionStatus.pending)

    storage.fail_stale_running()

    assert storage.sessions[s_completed.id].status == SessionStatus.completed
    assert storage.sessions[s_pending.id].status == SessionStatus.pending


# ─── 2.2b: startup event ─────────────────────────────────────────────────────


def test_startup_resets_stale_sessions():
    """Startup event must call fail_stale_running and reset running → failed."""
    from fastapi.testclient import TestClient
    from src.main import app

    s = _make_session(SessionStatus.running)

    # Use lifespan — TestClient triggers startup/shutdown when used as context manager
    with TestClient(app) as client:
        # After startup, the running session should be failed
        assert storage.sessions[s.id].status == SessionStatus.failed


# ─── 2.2c: prompt render error wrapping ──────────────────────────────────────


def test_prompt_builder_raises_on_broken_template():
    """If a template raises UndefinedError, build_*_prompt must raise RuntimeError with template name."""
    from jinja2 import UndefinedError
    from src import prompt_builder

    with patch.object(prompt_builder, "_env") as mock_env:
        mock_tmpl = MagicMock()
        mock_tmpl.render.side_effect = UndefinedError("'missing_var' is undefined")
        mock_env.return_value.get_template.return_value = mock_tmpl

        with pytest.raises(RuntimeError) as exc_info:
            prompt_builder.build_system_prompt(
                MagicMock(),  # product
                [],           # personas
            )

    assert "system.j2" in str(exc_info.value)
    assert "Failed to render prompt template" in str(exc_info.value)


def test_prompt_builder_round_raises_on_broken_template():
    """build_round_prompt must wrap template errors in RuntimeError with template name."""
    from jinja2 import UndefinedError
    from src import prompt_builder

    with patch.object(prompt_builder, "_env") as mock_env:
        mock_tmpl = MagicMock()
        mock_tmpl.render.side_effect = UndefinedError("'x' is undefined")
        mock_env.return_value.get_template.return_value = mock_tmpl

        with pytest.raises(RuntimeError) as exc_info:
            prompt_builder.build_round_prompt(
                round_number=1,
                hypothesis=MagicMock(),
                transcript=[],
            )

    assert "round_1.j2" in str(exc_info.value)


def test_prompt_builder_summary_raises_on_broken_template():
    """build_summary_prompt must wrap template errors in RuntimeError with template name."""
    from jinja2 import UndefinedError
    from src import prompt_builder

    with patch.object(prompt_builder, "_env") as mock_env:
        mock_tmpl = MagicMock()
        mock_tmpl.render.side_effect = UndefinedError("'x' is undefined")
        mock_env.return_value.get_template.return_value = mock_tmpl

        with pytest.raises(RuntimeError) as exc_info:
            prompt_builder.build_summary_prompt(
                hypothesis=MagicMock(),
                personas=[],
                transcript=[],
            )

    assert "summary.j2" in str(exc_info.value)


def test_prompt_builder_raises_on_empty_render():
    """If template renders to empty string, build_*_prompt must raise RuntimeError."""
    from src import prompt_builder

    with patch.object(prompt_builder, "_env") as mock_env:
        mock_tmpl = MagicMock()
        mock_tmpl.render.return_value = "   "  # whitespace-only = effectively empty
        mock_env.return_value.get_template.return_value = mock_tmpl

        with pytest.raises(RuntimeError) as exc_info:
            prompt_builder.build_system_prompt(MagicMock(), [])

    assert "empty prompt" in str(exc_info.value).lower() or "rendered empty" in str(exc_info.value)
