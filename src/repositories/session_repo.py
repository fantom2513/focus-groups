"""Session repository."""
from __future__ import annotations
from typing import Optional

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.session import FgSession
from ..schemas import Session, SessionStatus, TranscriptRound, SessionSummary


def _transcript_to_list(transcript: list) -> list:
    """Pydantic TranscriptRound objects → plain dicts для JSONB."""
    result = []
    for r in transcript:
        if isinstance(r, TranscriptRound):
            result.append(r.model_dump(mode="json"))
        else:
            result.append(r)
    return result


def _summary_to_dict(summary: Optional[SessionSummary]) -> Optional[dict]:
    if summary is None:
        return None
    if isinstance(summary, SessionSummary):
        return summary.model_dump(mode="json")
    return summary


def _to_schema(obj: FgSession) -> Session:
    transcript = []
    for r in (obj.transcript or []):
        if isinstance(r, dict):
            try:
                transcript.append(TranscriptRound(**r))
            except Exception:
                pass
        else:
            transcript.append(r)

    summary = None
    if obj.summary:
        try:
            summary = SessionSummary(**obj.summary) if isinstance(obj.summary, dict) else obj.summary
        except Exception:
            pass

    return Session(
        id=obj.id,
        hypothesis_id=obj.hypothesis_id,
        persona_ids=obj.persona_ids or [],
        rounds_config=obj.rounds_config,
        status=SessionStatus(obj.status),
        transcript=transcript,
        summary=summary,
        error=obj.error,
        model_used=obj.model_used,
        duration_ms=obj.duration_ms,
        input_hash=obj.input_hash,
        created_at=obj.created_at,
    )


async def create_session(db: AsyncSession, session: Session) -> Session:
    obj = FgSession(
        id=session.id,
        hypothesis_id=session.hypothesis_id,
        persona_ids=session.persona_ids,
        rounds_config=session.rounds_config,
        status=session.status.value if hasattr(session.status, "value") else session.status,
        transcript=_transcript_to_list(session.transcript),
        summary=_summary_to_dict(session.summary),
        error=session.error,
        model_used=session.model_used,
        duration_ms=session.duration_ms,
        input_hash=session.input_hash,
        created_at=session.created_at,
    )
    db.add(obj)
    await db.flush()
    return _to_schema(obj)


async def get_session(db: AsyncSession, session_id: str) -> Optional[Session]:
    result = await db.execute(select(FgSession).where(FgSession.id == session_id))
    obj = result.scalar_one_or_none()
    return _to_schema(obj) if obj else None


async def list_sessions(
    db: AsyncSession, hypothesis_id: Optional[str] = None
) -> list[Session]:
    stmt = select(FgSession)
    if hypothesis_id is not None:
        stmt = stmt.where(FgSession.hypothesis_id == hypothesis_id)
    result = await db.execute(stmt)
    return [_to_schema(obj) for obj in result.scalars().all()]


async def update_session(db: AsyncSession, session: Session) -> Session:
    result = await db.execute(select(FgSession).where(FgSession.id == session.id))
    obj = result.scalar_one_or_none()
    if obj is None:
        raise ValueError(f"Session {session.id} not found")
    obj.status = session.status.value if hasattr(session.status, "value") else session.status
    obj.transcript = _transcript_to_list(session.transcript)
    obj.summary = _summary_to_dict(session.summary)
    obj.error = session.error
    obj.model_used = session.model_used
    obj.duration_ms = session.duration_ms
    obj.input_hash = session.input_hash
    await db.flush()
    return _to_schema(obj)


async def delete_session(db: AsyncSession, session_id: str) -> bool:
    result = await db.execute(select(FgSession).where(FgSession.id == session_id))
    obj = result.scalar_one_or_none()
    if obj is None:
        return False
    await db.delete(obj)
    await db.flush()
    return True


async def find_completed_session_by_hash(
    db: AsyncSession, input_hash: str, exclude_id: str
) -> Optional[Session]:
    result = await db.execute(
        select(FgSession).where(
            and_(
                FgSession.input_hash == input_hash,
                FgSession.status == SessionStatus.completed.value,
                FgSession.id != exclude_id,
            )
        ).limit(1)
    )
    obj = result.scalar_one_or_none()
    return _to_schema(obj) if obj else None


async def fail_stale_running(
    db: AsyncSession, error_message: str = "прервано рестартом сервиса"
) -> int:
    result = await db.execute(
        select(FgSession).where(FgSession.status == SessionStatus.running.value)
    )
    objs = result.scalars().all()
    for obj in objs:
        obj.status = SessionStatus.failed.value
        obj.error = error_message
    await db.flush()
    return len(objs)
