"""
Все Pydantic-модели проекта.
  - API-сущности: Product, Persona, Hypothesis, Session + вложенные структуры
  - Create-модели (входные тела запросов, без id/created_at)
  - Внутренние LLM-схемы для structured output
"""
from __future__ import annotations

import uuid
import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


# ─── Enum-типы ──────────────────────────────────────────────────────────────

class Psychotype(str, Enum):
    skeptic    = "skeptic"
    optimist   = "optimist"
    pragmatist = "pragmatist"
    enthusiast = "enthusiast"


class DigitalExperience(str, Enum):
    low    = "low"
    medium = "medium"
    high   = "high"


class AiAttitude(str, Enum):
    enthusiast = "enthusiast"
    pragmatist = "pragmatist"
    skeptic    = "skeptic"
    novice     = "novice"


class HypothesisType(str, Enum):
    utm_copy      = "utm_copy"
    feature       = "feature"
    pricing       = "pricing"
    onboarding    = "onboarding"
    ux_text       = "ux_text"
    communication = "communication"


class SessionStatus(str, Enum):
    pending   = "pending"
    running   = "running"
    completed = "completed"
    failed    = "failed"


class EmotionalReaction(str, Enum):
    positive = "positive"
    neutral  = "neutral"
    negative = "negative"
    mixed    = "mixed"



# ─── Product ────────────────────────────────────────────────────────────────

class ProductCreate(BaseModel):
    name: str
    description: str
    audience_summary: Optional[str] = None
    sector: Optional[str] = None   # "B2C" | "B2B" | "B2E" | "Mixed"


class Product(ProductCreate):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)


# ─── Persona ────────────────────────────────────────────────────────────────

class PersonaCreate(BaseModel):
    product_id: str
    segment_id: str                      # "S1" … "S6"
    segment_label: str                   # человекочитаемое
    name: str
    age: Optional[int] = None
    gender: Optional[str] = None         # "Мужской" / "Женский" / "Не указан"
    role: str                            # развёрнутое описание роли
    psychotype: Psychotype
    digital_experience: DigitalExperience
    ai_attitude: AiAttitude
    fears: list[str] = Field(default_factory=list)
    decision_triggers: list[str] = Field(default_factory=list)
    background_notes: Optional[str] = None


class Persona(PersonaCreate):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))


# ─── HypothesisVariant ──────────────────────────────────────────────────────

class HypothesisVariant(BaseModel):
    label: str       # "A", "B", "C" …
    content: str     # текст варианта


# ─── Hypothesis ─────────────────────────────────────────────────────────────

class HypothesisCreate(BaseModel):
    product_id: str
    title: str
    type: HypothesisType
    context: Optional[str] = None
    variants: dict[str, HypothesisVariant]   # {"A": {...}, "B": {...}}


class Hypothesis(HypothesisCreate):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)


# ─── Реплика персоны ────────────────────────────────────────────────────────

class PersonaUtterance(BaseModel):
    speaker: str
    persona_id: str
    text: str
    emotional_reaction: EmotionalReaction
    key_objections: list[str] = Field(default_factory=list)
    conditions_to_adopt: list[str] = Field(default_factory=list)


# ─── Раунд транскрипта ──────────────────────────────────────────────────────

class TranscriptRound(BaseModel):
    round_number: int
    moderator_opening: str = ""
    utterances: list[PersonaUtterance] = Field(default_factory=list)
    moderator_closing: str = ""


# ─── Summary ────────────────────────────────────────────────────────────────

class SegmentSignals(BaseModel):
    segment_id: str
    segment_label: str
    signals: list[str] = Field(default_factory=list)   # что всплыло у сегмента
    concerns: list[str] = Field(default_factory=list)  # опасения и возражения
    leaning: str = ""   # для A/B: к чему склоняются (наблюдение, не решение)


class SessionSummary(BaseModel):
    research_question: str = ""                               # переформулировка в вопрос
    per_segment: list[SegmentSignals] = Field(default_factory=list)
    themes: list[str] = Field(default_factory=list)           # кросс-сегментные темы
    tensions: list[str] = Field(default_factory=list)         # противоречия между сегментами
    what_this_shows: list[str] = Field(default_factory=list)  # что можно утверждать
    what_this_cannot_show: list[str] = Field(default_factory=list)  # эпистемические пределы
    next_steps: list[str] = Field(default_factory=list)       # шаги с разделением кач/кол


# ─── Session ────────────────────────────────────────────────────────────────

class SessionCreate(BaseModel):
    hypothesis_id: str
    persona_ids: list[str]
    rounds: int = Field(default=3, ge=1, le=5)


class Session(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    hypothesis_id: str
    persona_ids: list[str]
    rounds_config: int
    status: SessionStatus = SessionStatus.pending
    transcript: list[TranscriptRound] = Field(default_factory=list)
    summary: Optional[SessionSummary] = None
    error: Optional[str] = None
    model_used: Optional[str] = None
    duration_ms: Optional[int] = None
    created_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)


# ─── Внутренние LLM-схемы (structured output) ───────────────────────────────

class LLMPersonaTurn(BaseModel):
    """Одна реплика персоны, как ждёт от LLM."""
    persona_label: str           # имя персоны
    emotional_reaction: EmotionalReaction
    text: str
    key_objections: list[str] = Field(default_factory=list)
    conditions_to_adopt: list[str] = Field(default_factory=list)


class LLMRound(BaseModel):
    """Полный ответ LLM на один раунд."""
    moderator_opening: str
    persona_turns: list[LLMPersonaTurn]
    moderator_closing: str


class LLMSegmentSignals(BaseModel):
    segment_id: str
    segment_label: str
    signals: list[str]    # что всплыло у сегмента
    concerns: list[str]   # опасения и возражения
    leaning: str          # для A/B: к чему склоняются; для одного варианта — пустая строка


class LLMSummary(BaseModel):
    """Исследовательский отчёт — находки и инсайты, не вердикт."""
    research_question: str              # как переформулировать гипотезу в вопрос
    per_segment: list[LLMSegmentSignals]
    themes: list[str]                   # кросс-сегментные темы
    tensions: list[str]                 # противоречия между сегментами
    what_this_shows: list[str]          # что можно утверждать по итогам
    what_this_cannot_show: list[str]    # что нельзя утверждать (эпистемические пределы)
    next_steps: list[str]               # следующие шаги (с пометкой: качественно / A/B / аналитика)
