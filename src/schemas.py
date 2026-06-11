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
import re as _re
from pydantic import BaseModel, Field, field_validator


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
    signals: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)
    leaning: str = ""


def _normalize_winner(v: object) -> str:
    """Извлекает букву варианта из любого формата: 'Вариант A', 'a', 'А' (кирилл.) → 'A'."""
    s = str(v).strip()
    # Кириллица → латиница (оба регистра)
    _CYR_TO_LAT = {
        "А": "A", "а": "A", "В": "B", "в": "B",
        "С": "C", "с": "C", "Д": "D", "д": "D", "Е": "E", "е": "E",
    }
    # Берём последний токен (обрабатывает «Вариант A», «вариант b», etc.)
    tokens = s.split()
    candidate = tokens[-1] if tokens else s
    # Прямое отображение кириллицы
    if candidate in _CYR_TO_LAT:
        return _CYR_TO_LAT[candidate]
    # Первый ASCII-буквенный символ в токене
    for ch in candidate:
        if ch.isascii() and ch.isalpha():
            return ch.upper()
    # Fallback: сканируем всю строку
    for ch in s:
        if ch.isascii() and ch.isalpha():
            return ch.upper()
    return s.upper()


class PersonaVote(BaseModel):
    """Структурированный голос персоны в A/B раунде."""
    persona_label: str
    winner: str    # "A", "B", "C" …
    reason: str    # одно предложение — конкретная причина

    @field_validator("winner", mode="before")
    @classmethod
    def normalize_winner(cls, v: object) -> str:
        return _normalize_winner(v)


class SessionSummary(BaseModel):
    summary_type: str = "discovery"   # "discovery" | "ab"

    # ── Discovery ──
    hypothesis_verdict: str = ""   # "confirmed" | "refuted" | "mixed" | "insufficient"
    research_question: str = ""
    persona_assessments: list[PersonaAssessment] = Field(default_factory=list)
    themes: list[str] = Field(default_factory=list)
    tensions: list[TensionItem] = Field(default_factory=list)
    what_this_shows: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)

    # ── A/B ──
    winner: str = ""
    confidence: str = ""              # "high" | "medium" | "low"
    vote_counts: dict[str, int] = Field(default_factory=dict)
    votes: list[PersonaVote] = Field(default_factory=list)
    unstable_personas: list[str] = Field(default_factory=list)
    why_it_worked: list[str] = Field(default_factory=list)
    what_didnt_work: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    recommendation: str = ""

    # ── Общее ──
    per_segment: list[SegmentSignals] = Field(default_factory=list)
    what_this_cannot_show: list[str] = Field(default_factory=list)
    total_participants_expected: int = 0   # сколько участников выбрано (для сверки голосов)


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
    input_hash: Optional[str] = None
    created_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)


# ─── Внутренние LLM-схемы (structured output) ───────────────────────────────

_REACTION_MAP = {
    # русские варианты которые возвращают некоторые модели
    "позитивный": "positive", "положительный": "positive", "позитивная": "positive",
    "негативный": "negative", "отрицательный": "negative", "негативная": "negative",
    "нейтральный": "neutral", "нейтральная": "neutral",
    "смешанный": "mixed", "смешанная": "mixed", "неоднозначный": "mixed",
}


class LLMPersonaTurn(BaseModel):
    """Одна реплика персоны, как ждёт от LLM."""
    persona_label: str
    emotional_reaction: EmotionalReaction
    text: str
    key_objections: list[str] = Field(default_factory=list)
    conditions_to_adopt: list[str] = Field(default_factory=list)

    @field_validator("emotional_reaction", mode="before")
    @classmethod
    def normalize_reaction(cls, v: object) -> str:
        # Use .value for Enum members — Python 3.11 str(StrEnum.x) returns "ClassName.x"
        raw = v.value if hasattr(v, "value") else v
        s = str(raw).strip().lower()
        return _REACTION_MAP.get(s, s)


class LLMRound(BaseModel):
    """Полный ответ LLM на один раунд."""
    moderator_opening: str
    persona_turns: list[LLMPersonaTurn]
    moderator_closing: str


class LLMFinalRoundAB(BaseModel):
    """Финальный раунд A/B: дискуссия + структурированное голосование."""
    moderator_opening: str
    persona_turns: list[LLMPersonaTurn]
    moderator_closing: str
    votes: list[PersonaVote]   # голос от каждой персоны, агрегируется в коде


class TensionItem(BaseModel):
    """Противоречие/напряжение с двумя сторонами: кто за (+) и кто против (−)."""
    title: str
    pro: str
    con: str


class LLMSegmentSignals(BaseModel):
    segment_id: str
    segment_label: str
    signals: list[str]
    concerns: list[str]
    leaning: str


class PersonaAssessment(BaseModel):
    """Оценка участника по шкале Ликерта."""
    persona_label: str
    likert_score: int       # 1–5: 1 = категорически против, 5 = полностью поддерживает
    key_quote: str          # дословная цитата из транскрипта


class LLMDiscoverySummary(BaseModel):
    """Аналитический отчёт для режима дискавери."""
    hypothesis_verdict: str     # "confirmed" | "refuted" | "mixed" | "insufficient"
    research_question: str
    persona_assessments: list[PersonaAssessment] = Field(default_factory=list)
    per_segment: list[LLMSegmentSignals]
    themes: list[str]
    tensions: list[TensionItem]
    what_this_shows: list[str]
    what_this_cannot_show: list[str]
    next_steps: list[str]


class LLMABSummary(BaseModel):
    """Аналитический отчёт для A/B режима (голоса уже посчитаны в коде)."""
    why_it_worked: list[str]
    what_didnt_work: list[str]
    per_segment: list[LLMSegmentSignals]
    risks: list[str]
    recommendation: str
    what_this_cannot_show: list[str]


# Алиас для обратной совместимости с session_service
LLMSummary = LLMDiscoverySummary
