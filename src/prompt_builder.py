"""
Сборка промптов из Jinja2-шаблонов.
FileSystemLoader читает шаблоны с диска при каждом рендере —
менять .j2 файлы можно без рестарта сервиса.
"""
from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .schemas import Persona, Product, Hypothesis, PersonaUtterance, TranscriptRound

_PROMPTS_DIR = Path(__file__).parent / "prompts"

def _env() -> Environment:
    """Создаём окружение без кэша — каждый вызов читает шаблон с диска."""
    return Environment(
        loader=FileSystemLoader(str(_PROMPTS_DIR)),
        undefined=StrictUndefined,
        autoescape=False,
    )


def build_system_prompt(
    product: Product,
    personas: list[Persona],
    similar_summaries: list[str] | None = None,
) -> str:
    template_name = "system.j2"
    tmpl = _env().get_template(template_name)
    try:
        result = tmpl.render(product=product, personas=personas, similar_summaries=similar_summaries)
        if not result.strip():
            raise ValueError(f"Template '{template_name}' rendered empty prompt")
        return result
    except Exception as exc:
        raise RuntimeError(f"Failed to render prompt template '{template_name}': {exc}") from exc


def build_round_prompt(
    round_number: int,
    hypothesis: Hypothesis,
    transcript: list[TranscriptRound],
) -> str:
    """
    round_number: 1, 2, 3 (или выше — для раундов 4–5 используем round_3.j2)
    transcript: уже накопленные раунды (для round_2 — [round1], для round_3 — [round1, round2])
    """
    template_name = f"round_{min(round_number, 3)}.j2"
    tmpl = _env().get_template(template_name)

    # Для round_2: передаём реплики раунда 1
    round_1_transcript: list[PersonaUtterance] = []
    if transcript:
        round_1_transcript = transcript[0].utterances

    # Для round_3+: передаём все реплики с номером раунда
    all_transcript: list[dict] = []
    for r in transcript:
        for utt in r.utterances:
            all_transcript.append({
                "speaker": utt.speaker,
                "round_num": r.round_number,
                "emotional_reaction": utt.emotional_reaction,
                "text": utt.text,
            })

    try:
        result = tmpl.render(
            hypothesis=hypothesis,
            round_1_transcript=round_1_transcript,
            all_transcript=all_transcript,
        )
        if not result.strip():
            raise ValueError(f"Template '{template_name}' rendered empty prompt")
        return result
    except Exception as exc:
        raise RuntimeError(f"Failed to render prompt template '{template_name}': {exc}") from exc


def build_summary_prompt(
    hypothesis: Hypothesis,
    personas: list[Persona],
    transcript: list[TranscriptRound],
) -> str:
    template_name = "summary_new.j2"
    tmpl = _env().get_template(template_name)

    # Группируем персон по segment_id
    segments: dict[str, list[Persona]] = {}
    for p in personas:
        segments.setdefault(p.segment_id, []).append(p)

    try:
        result = tmpl.render(
            hypothesis=hypothesis,
            segments=segments,
            transcript=transcript,
        )
        if not result.strip():
            raise ValueError(f"Template '{template_name}' rendered empty prompt")
        return result
    except Exception as exc:
        raise RuntimeError(f"Failed to render prompt template '{template_name}': {exc}") from exc
