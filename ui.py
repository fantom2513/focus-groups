"""
Синтетическая фокус-группа — single-page UI.
Запуск: streamlit run ui.py  |  API: http://localhost:8007
"""
import os
import re
import time
import random
from pathlib import Path
import httpx
import streamlit as st

API = os.getenv("FOCUS_GROUPS_API_URL", "http://localhost:8007/api/focus-groups")

# Путь к Jinja2-шаблонам (читаются с диска при каждом рендере — редактор работает без рестарта)
_PROMPTS_PATH = Path(__file__).parent / "src" / "prompts"

RANDOM_NAMES = [
    "Алексей", "Мария", "Дмитрий", "Елена", "Сергей", "Анна", "Иван", "Наталья",
    "Михаил", "Ольга", "Андрей", "Татьяна", "Николай", "Ирина", "Павел", "Юлия",
    "Артём", "Светлана", "Роман", "Екатерина", "Виктор", "Галина", "Антон", "Людмила",
]

def parse_list(text: str) -> list[str]:
    """Разбивает произвольный текст на элементы — по запятой, точке с запятой или переносу."""
    items = re.split(r"[,;\n]+", text)
    return [i.strip() for i in items if i.strip()]

# ─── API helpers ─────────────────────────────────────────────────────────────

def api_get(path, params=None):
    try:
        r = httpx.get(f"{API}{path}", params=params, timeout=10)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        st.error(f"API недоступен: {e}")
        return None

def api_post(path, data):
    try:
        r = httpx.post(f"{API}{path}", json=data, timeout=10)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as e:
        detail = e.response.json().get("detail", str(e)) if e.response.content else str(e)
        st.error(f"Ошибка: {detail}")
        return None
    except Exception as e:
        st.error(f"API: {e}")
        return None

def api_delete(path):
    try:
        httpx.delete(f"{API}{path}", timeout=10).raise_for_status()
        return True
    except Exception:
        return False

def api_patch(path, data):
    try:
        r = httpx.patch(f"{API}{path}", json=data, timeout=10)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as e:
        detail = e.response.json().get("detail", str(e)) if e.response.content else str(e)
        st.error(f"Ошибка: {detail}")
        return None
    except Exception as e:
        st.error(f"API: {e}")
        return None


# ─── Редактор промптов ────────────────────────────────────────────────────────

def _prompt_editor(fname: str, height: int, key: str) -> None:
    """Виджет: текстовый редактор шаблона + кнопки Сохранить/Сбросить.

    При первом рендере показывает содержимое файла. После правок — хранит в
    session_state. «Сбросить» очищает session_state и перечитывает файл.
    Сохранённые изменения немедленно применяются к следующему запуску сессии.
    """
    path = _PROMPTS_PATH / fname
    try:
        file_content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        st.error(f"Файл не найден: {path}")
        return

    text = st.text_area(
        "",
        value=file_content,
        height=height,
        key=f"pe_{key}",
        label_visibility="collapsed",
    )
    c1, c2, _ = st.columns([1, 1, 6])
    with c1:
        if st.button("Сохранить", key=f"pe_save_{key}", type="primary", use_container_width=True):
            path.write_text(text, encoding="utf-8")
            st.success("Сохранено")
    with c2:
        if st.button("Сбросить", key=f"pe_reset_{key}", use_container_width=True):
            st.session_state.pop(f"pe_{key}", None)
            st.rerun()

# ─── Bootstrap ───────────────────────────────────────────────────────────────

OSAGO_SEED = {
    "name": "ОСАГО",
    "description": (
        "Страхование автогражданской ответственности СОГАЗ. "
        "Онлайн-оформление, тарифы, коммуникации, UX лендинга."
    ),
    "sector": "B2C",
}

def bootstrap():
    products = api_get("/products") or []
    if not products:
        p = api_post("/products", OSAGO_SEED)
        if p:
            products = [p]
    return products

def ensure_personas(product_id: str) -> list:
    existing = api_get("/personas", params={"product_id": product_id}) or []
    if existing:
        return existing
    templates = api_get("/personas/templates") or []
    for t in templates:
        api_post("/personas", {**t, "product_id": product_id})
    return api_get("/personas", params={"product_id": product_id}) or []

# ─── Результаты ──────────────────────────────────────────────────────────────

def _normalize_summary(s: dict) -> dict:
    """Приводит старый формат резюме (verdict/suggested_next_steps/key_insights) к новому."""
    if s is None:
        return {}
    out = dict(s)
    # research_question отсутствовало в старой схеме
    if not out.get("research_question"):
        out["research_question"] = ""
    # tensions ← conflicts_between_segments
    if not out.get("tensions") and out.get("conflicts_between_segments"):
        out["tensions"] = out["conflicts_between_segments"]
    # next_steps ← suggested_next_steps
    if not out.get("next_steps") and out.get("suggested_next_steps"):
        out["next_steps"] = out["suggested_next_steps"]
    # what_this_shows/cannot_show не было — оставляем пустыми
    # per_segment: signals ← key_insights, concerns ← main_objections
    normalized_segs = []
    for seg in out.get("per_segment", []):
        seg = dict(seg)
        if not seg.get("signals") and seg.get("key_insights"):
            seg["signals"] = seg["key_insights"]
        if not seg.get("concerns") and seg.get("main_objections"):
            seg["concerns"] = seg["main_objections"]
        normalized_segs.append(seg)
    out["per_segment"] = normalized_segs
    return out


def render_compact_result(session: dict):
    """Карточка исследовательских находок — под кнопкой запуска."""
    s = _normalize_summary(session.get("summary"))
    session_id = session["id"]
    dur = session.get("duration_ms", 0)

    with st.container(border=True):
        hdr_col, close_col = st.columns([5, 1])
        with hdr_col:
            st.caption(f"Готово за {dur // 1000} сек")
        with close_col:
            if st.button("✕", key=f"close_{session_id}", help="Закрыть"):
                del st.session_state["active_session_id"]
                st.rerun()

        if not s:
            st.caption("Отчёт недоступен")
            return

        # ── Старый формат: показываем предупреждение ─────────────────────────
        _is_old_format = "verdict" in s and not s.get("themes") and not s.get("tensions")
        if _is_old_format:
            st.warning(
                "Эта сессия запущена со старой схемой резюме. "
                "Перезапусти uvicorn (`pkill -f 'uvicorn main:app' && PYTHONPATH=. uvicorn src.main:app --port 8007`) "
                "и запусти новую сессию — получишь полный отчёт."
            )
            # Показываем что есть в старом формате
            if s.get("overall_recommendation"):
                st.write(s["overall_recommendation"])
            for step in s.get("next_steps", []):
                st.markdown(f"— {step}")
            return

        # ── Debug: совсем пустой ответ ───────────────────────────────────────
        _has_content = any([
            s.get("research_question"), s.get("tensions"), s.get("themes"),
            s.get("winner"), s.get("per_segment"), s.get("what_this_shows"),
            s.get("next_steps"), s.get("why_it_worked"),
        ])
        if not _has_content:
            st.warning("Модель вернула пустой отчёт. Проверь консоль uvicorn.")
            with st.expander("Сырые данные (debug)"):
                st.json(s)
            return

        summary_type = s.get("summary_type", "discovery")

        if summary_type == "ab":
            # ════════════════════════════════════════════════
            # A/B карточка
            # ════════════════════════════════════════════════
            winner = s.get("winner", "")
            confidence = s.get("confidence", "")
            vote_counts = s.get("vote_counts", {})
            votes = s.get("votes", [])
            unstable = s.get("unstable_personas", [])

            CONF_LABEL = {"high": "высокая", "medium": "средняя", "low": "низкая"}
            conf_str = CONF_LABEL.get(confidence, confidence)

            # B1: предупреждение о потерянных голосах
            expected = s.get("total_participants_expected", 0)
            actual_votes = len(votes)
            if expected and actual_votes < expected:
                st.warning(
                    f"⚠ Голосов {actual_votes} из {expected} участников — "
                    f"{expected - actual_votes} не смогли проголосовать. "
                    "Уверенность снижена."
                )

            # B2: ничья
            if not winner and vote_counts:
                st.markdown("### Ничья — нет явного победителя")
                st.caption("Данные не дают основания выбрать один вариант")
            elif winner:
                st.markdown(f"### Победитель: вариант {winner}")
                if conf_str:
                    st.caption(f"Уверенность: {conf_str}")

            if vote_counts:
                parts = [f"**{k}** — {v}" for k, v in sorted(vote_counts.items())]
                st.markdown("Голоса: " + " · ".join(parts))

            if votes:
                with st.expander("Детали голосования"):
                    for v in votes:
                        st.markdown(f"**{v['persona_label']}** → {v['winner']} · {v['reason']}")
                    if unstable:
                        st.warning(f"Предпочтения менялись между раундами: {', '.join(unstable)}")

            if s.get("recommendation"):
                st.info(s["recommendation"])

            if s.get("why_it_worked"):
                with st.expander("Почему сработало"):
                    for item in s["why_it_worked"]:
                        st.markdown(f"— {item}")

            if s.get("what_didnt_work"):
                with st.expander("Что не сработало / вопросы"):
                    for item in s["what_didnt_work"]:
                        st.markdown(f"— {item}")

            segs = s.get("per_segment", [])
            if segs:
                with st.expander("Реакция по сегментам"):
                    for seg in segs:
                        header = f"**{seg['segment_id']} — {seg['segment_label']}**"
                        if seg.get("leaning"):
                            header += f" · {seg['leaning']}"
                        st.markdown(header)
                        for sig in seg.get("signals", []):
                            st.markdown(f"— {sig}")
                        for con in seg.get("concerns", []):
                            st.markdown(f"⚠ {con}")
                        st.divider()

            # C3: не рендерить пустой блок рисков
            risks = (s.get("risks") or []) + (s.get("what_this_cannot_show") or [])
            if risks:
                with st.expander("Риски и оговорки"):
                    for r in risks:
                        st.markdown(f"— {r}")

        else:
            # ════════════════════════════════════════════════
            # Discovery карточка
            # ════════════════════════════════════════════════
            if s.get("research_question"):
                st.markdown(f"**{s['research_question']}**")

            tensions = s.get("tensions", [])
            if tensions:
                st.markdown("**Противоречия и напряжения**")
                for t in tensions:
                    if isinstance(t, dict) and ("pro" in t or "con" in t):
                        if t.get("title"):
                            st.markdown(f"*{t['title']}*")
                        col_p, col_m = st.columns(2)
                        with col_p:
                            with st.container(border=True):
                                st.markdown(f"**＋** {t.get('pro', '')}")
                        with col_m:
                            with st.container(border=True):
                                st.markdown(f"**−** {t.get('con', '')}")
                    else:
                        st.markdown(f"— {t}")

            if s.get("themes"):
                with st.expander("Ключевые темы"):
                    for th in s["themes"]:
                        st.markdown(f"— {th}")

            segs = s.get("per_segment", [])
            if segs:
                with st.expander("По сегментам"):
                    for seg in segs:
                        st.markdown(f"**{seg['segment_id']} — {seg['segment_label']}**")
                        for sig in seg.get("signals", []):
                            st.markdown(f"— {sig}")
                        for con in seg.get("concerns", []):
                            st.markdown(f"⚠ {con}")
                        st.divider()

            shows = s.get("what_this_shows", [])
            cannot = s.get("what_this_cannot_show", [])
            if shows or cannot:
                with st.expander("Что показывает и не показывает"):
                    for item in shows:
                        st.markdown(f"✓ {item}")
                    for item in cannot:
                        st.markdown(f"✗ {item}")

            if s.get("next_steps"):
                with st.expander("Следующие шаги"):
                    for step in s["next_steps"]:
                        st.markdown(f"— {step}")

        # ── Транскрипт ───────────────────────────────────────────────────────
        with st.expander("Транскрипт"):
            for rnd in session.get("transcript", []):
                st.markdown(f"**Раунд {rnd['round_number']}**")
                if rnd.get("moderator_opening"):
                    st.markdown(f"*{rnd['moderator_opening']}*")
                for utt in rnd.get("utterances", []):
                    icon = {"positive": "🟢", "negative": "🔴", "neutral": "⚪", "mixed": "🟡"}.get(
                        utt["emotional_reaction"], "⚪"
                    )
                    st.markdown(f"**{icon} {utt['speaker']}**")
                    st.write(utt["text"])
                    for obj in utt.get("key_objections", []):
                        st.markdown(f"↳ ⚠ {obj}")
                    for cond in utt.get("conditions_to_adopt", []):
                        st.markdown(f"↳ ✓ {cond}")
                st.divider()

        # ── Скачать ──────────────────────────────────────────────────────────
        dl1, dl2 = st.columns(2)
        with dl1:
            try:
                r = httpx.get(f"{API}/sessions/{session_id}/export", params={"format": "json"}, timeout=10)
                if r.status_code == 200:
                    st.download_button("⬇ JSON", r.content, f"session_{session_id[:8]}.json",
                                       "application/json", use_container_width=True)
            except Exception:
                pass
        with dl2:
            try:
                r = httpx.get(f"{API}/sessions/{session_id}/export", params={"format": "md"}, timeout=10)
                if r.status_code == 200:
                    st.download_button("⬇ Markdown", r.content, f"session_{session_id[:8]}.md",
                                       "text/markdown", use_container_width=True)
            except Exception:
                pass

# ─── Библиотека участников (модалка) ─────────────────────────────────────────

PSYCHOTYPE_HELP = (
    "**Скептик** — сомневается, ищет подвох, нужны доказательства\n\n"
    "**Прагматик** — решения по логике и выгоде, без лишних эмоций\n\n"
    "**Энтузиаст** — любит новинки, быстро принимает решения\n\n"
    "**Оптимист** — позитивно настроен, лоялен к бренду"
)

AI_ATTITUDE_HELP = (
    "**Энтузиаст** — активно использует AI-инструменты, следит за новостями\n\n"
    "**Прагматик** — использует AI когда это очевидно выгодно\n\n"
    "**Скептик** — относится с недоверием, предпочитает проверенные методы\n\n"
    "**Новичок** — почти не знаком с AI, не использует"
)


@st.dialog("Библиотека участников", width="large")
def library_modal(product_id: str, existing_ids: set):
    tab_sogaz, tab_custom = st.tabs(["📋 Шаблоны СОГАЗ", "✏️ Создать своего"])

    # ── Шаблоны СОГАЗ ─────────────────────────────────────────────────────
    with tab_sogaz:
        templates = api_get("/personas/templates") or []
        seg_groups: dict[str, list] = {}
        for t in templates:
            seg_groups.setdefault(t["segment_id"], []).append(t)

        for seg_id in sorted(seg_groups):
            seg_list = seg_groups[seg_id]
            st.markdown(f"**{seg_id} — {seg_list[0]['segment_label']}**")
            for t in seg_list:
                c1, c2 = st.columns([5, 1])
                with c1:
                    age_str = f", {t['age']} лет" if t.get("age") else ""
                    st.markdown(f"*{t['name']}*{age_str} · {t['psychotype']}")
                    st.caption(t["role"][:100] + ("…" if len(t["role"]) > 100 else ""))
                with c2:
                    key = f"add_tmpl_{seg_id}_{t['name']}"
                    if st.button("＋", key=key, help="Добавить"):
                        if api_post("/personas", {**t, "product_id": product_id}):
                            st.rerun()

    # ── Форма создания своего участника ───────────────────────────────────
    with tab_custom:
        st.caption("Заполни анкету — чем точнее описание, тем реалистичнее реакции")
        with st.form("custom_persona_form", clear_on_submit=True):
            p_arch = st.radio(
                "Сегмент",
                ["B2C", "B2B", "B2E"],
                horizontal=True,
                help="B2C — частные клиенты · B2B — бизнес-клиенты · B2E — корпоративные покупатели",
            )
            st.divider()
            col_a, col_b = st.columns(2)
            with col_a:
                p_name = st.text_input("Имя", placeholder="Оставь пустым — имя выберется случайно")
                p_age  = st.number_input("Возраст", min_value=16, max_value=80, value=35, step=1)
                p_gender = st.selectbox("Пол", ["Не указан", "Мужской", "Женский"])
            with col_b:
                p_psychotype = st.selectbox("Психотип *",
                    ["skeptic", "pragmatist", "enthusiast", "optimist"],
                    format_func=lambda x: {
                        "skeptic": "Скептик", "pragmatist": "Прагматик",
                        "enthusiast": "Энтузиаст", "optimist": "Оптимист",
                    }[x],
                    help=PSYCHOTYPE_HELP)
                p_digital_exp = st.selectbox("Цифровой опыт *",
                    ["low", "medium", "high"],
                    format_func=lambda x: {"low": "Низкий", "medium": "Средний", "high": "Высокий"}[x])
                p_ai_attitude = st.selectbox("Отношение к AI *",
                    ["skeptic", "pragmatist", "enthusiast", "novice"],
                    format_func=lambda x: {
                        "skeptic": "Скептик", "pragmatist": "Прагматик",
                        "enthusiast": "Энтузиаст", "novice": "Новичок",
                    }[x],
                    help=AI_ATTITUDE_HELP)

            p_role = st.text_area("Роль / контекст *",
                placeholder="Кто этот человек, чем занимается, какой у него опыт с продуктом…",
                height=80)
            p_fears = st.text_area("Страхи и боли",
                placeholder="Перечисли через запятую, точку с запятой или с новой строки",
                height=68)
            p_triggers = st.text_area("Триггеры принятия решений",
                placeholder="Перечисли через запятую, точку с запятой или с новой строки",
                height=68)

            if st.form_submit_button("Создать участника", use_container_width=True, type="primary"):
                if not p_role:
                    st.warning("Заполни поле «Роль / контекст»")
                else:
                    name = p_name.strip() or random.choice(RANDOM_NAMES)
                    seg_id = f"custom_{p_arch.lower()}"
                    payload = {
                        "product_id": product_id,
                        "segment_id": seg_id,
                        "segment_label": f"Другие ({p_arch})",
                        "name": name,
                        "age": int(p_age),
                        "gender": p_gender,
                        "role": p_role,
                        "psychotype": p_psychotype,
                        "digital_experience": p_digital_exp,
                        "ai_attitude": p_ai_attitude,
                        "fears": parse_list(p_fears),
                        "decision_triggers": parse_list(p_triggers),
                    }
                    if api_post("/personas", payload):
                        st.success(f"Участник {name} создан")
                        st.rerun()

# ─── Main ────────────────────────────────────────────────────────────────────

def main():
    st.set_page_config(
        page_title="Синтетическая фокус-группа",
        page_icon="🎯",
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    st.title("🎯 Синтетическая фокус-группа")
    st.caption(
        "Тестируй гипотезы через синтетических участников — результат за несколько минут. "
        "Метод находится между отсутствием проверки и дорогим исследованием."
    )

    # ── Продукт ──────────────────────────────────────────────────────────────
    products = bootstrap()
    if not products:
        st.error("Не удалось подключиться к API. Убедись что `PYTHONPATH=. uvicorn src.main:app --port 8007` запущен.")
        st.stop()

    product_map = {p["name"]: p["id"] for p in products}
    product_by_id = {p["id"]: p for p in products}

    col_prod, _ = st.columns([2, 5])
    with col_prod:
        selected_name = st.selectbox("Продукт", list(product_map.keys()))
    product_id = product_map[selected_name]
    product = product_by_id[product_id]

    # ── Inline-редактор описания продукта ─────────────────────────────────────
    with st.expander("✏️ Описание продукта", expanded=False):
        st.caption("Чем подробнее описан продукт, тем точнее реакции персон.")
        with st.form("product_edit_form"):
            SECTORS = ["B2C", "B2B", "B2E", "Mixed"]
            current_sector = product.get("sector") or "B2C"
            sector_idx = SECTORS.index(current_sector) if current_sector in SECTORS else 0
            new_sector = st.selectbox(
                "Сектор",
                SECTORS,
                index=sector_idx,
                help="Определяет какая группа участников раскрывается по умолчанию",
            )
            new_desc = st.text_area(
                "Описание",
                value=product.get("description", ""),
                height=100,
                placeholder=(
                    "Напр.: ОСАГО СОГАЗ — онлайн-страхование для автовладельцев. "
                    "Позволяет оформить полис за 5 минут без визита в офис."
                ),
            )
            if st.form_submit_button("Сохранить", use_container_width=False):
                updated = api_patch(f"/products/{product_id}", {
                    "name": product["name"],
                    "description": new_desc.strip(),
                    "sector": new_sector,
                })
                if updated:
                    st.success("Сохранено")
                    st.rerun()

    personas = ensure_personas(product_id)

    st.divider()

    # ── Основная форма ────────────────────────────────────────────────────────
    col_left, col_right = st.columns([3, 2], gap="large")

    # ── Левая: гипотеза ───────────────────────────────────────────────────────
    with col_left:
        st.subheader("Что тестируем")

        mode = st.radio(
            "Режим",
            ["Проверка продуктовой гипотезы", "UX-редактор (А/Б)"],
            horizontal=True,
            label_visibility="collapsed",
        )

        variants: dict = {}
        hyp_title = ""

        if mode == "Проверка продуктовой гипотезы":
            idea = st.text_area(
                "Гипотеза",
                height=150,
                placeholder=(
                    "Что меняется и почему это должно сработать.\n"
                    "Напр.: убрать шаг регистрации — упростит онбординг.\n"
                    "Или: добавить сравнение тарифов — снизит тревогу при выборе."
                ),
            )
            if idea.strip():
                # Мягкая подсветка метрических гипотез
                _METRIC_RE = re.compile(
                    r"\d+\s*%|конверси\w*|retention|отток|ctr|dau|mau|arr|ltv"
                    r"|вырастет|снизится|увеличится|упадёт|рост\s+\d|на\s+\d+\s*%",
                    re.IGNORECASE,
                )
                if _METRIC_RE.search(idea):
                    st.info(
                        "**Похоже на метрическую гипотезу.** "
                        "Фокус-группа не может проверить рост конверсии или другие метрики — "
                        "это задача A/B-теста. Она хорошо работает для восприятия, мотивации и барьеров. "
                        "Попробуй переформулировать: «Предполагаем, что пользователи воспринимают X "
                        "как более понятное / надёжное решение, потому что…»"
                    )
                first_line = idea.strip().splitlines()[0][:150]
                hyp_title = first_line
                variants["A"] = {"label": "Идея", "content": idea.strip()}
            hyp_type = "feature"

        else:
            hyp_title = "A/B тест"
            if "n_variants" not in st.session_state:
                st.session_state["n_variants"] = 2
            ru = list("АБВГД")
            en = list("ABCDE")
            for i in range(st.session_state["n_variants"]):
                content = st.text_area(
                    f"Вариант {ru[i]}",
                    key=f"v_{i}",
                    height=80,
                    placeholder="Текст варианта…",
                )
                if content.strip():
                    variants[en[i]] = {"label": f"Вариант {ru[i]}", "content": content.strip()}
            if st.session_state["n_variants"] < 5:
                if st.button("＋ Добавить вариант"):
                    st.session_state["n_variants"] += 1
                    st.rerun()
            hyp_type = "utm_copy"

            # ── Редактор промптов (A/B) ───────────────────────────────────────
            with st.expander("⚙️ Редактор промптов", expanded=False):
                st.caption(
                    "Правки сохраняются в .j2-шаблоны и применяются к следующему запуску — "
                    "рестарт сервера не нужен. «Сбросить» откатывает несохранённые изменения."
                )
                step1, step2, step3 = st.tabs([
                    "1. Участники",
                    "2. Фокус-группа",
                    "3. Анализ результатов",
                ])

                with step1:
                    st.caption(
                        "Системный промпт: описание ролей, психотипов и правил для каждого участника. "
                        "Переменные Jinja2 (`{{ product.name }}`, `{% for p in personas %}`) заполняются "
                        "автоматически перед отправкой в модель."
                    )
                    _prompt_editor("system.j2", height=420, key="ab_system")

                with step2:
                    st.caption(
                        "Промпты для каждого раунда обсуждения. Раунд 1 — первые реакции, "
                        "раунд 2 — углубление, раунд 3 — финальное голосование (A/B)."
                    )
                    round_sel = st.radio(
                        "Раунд",
                        ["Раунд 1", "Раунд 2", "Раунд 3"],
                        horizontal=True,
                        key="ab_round_sel",
                        label_visibility="collapsed",
                    )
                    round_idx = {"Раунд 1": 1, "Раунд 2": 2, "Раунд 3": 3}[round_sel]
                    _prompt_editor(f"round_{round_idx}.j2", height=380, key=f"ab_round{round_idx}")

                with step3:
                    st.caption(
                        "Промпт финального анализа: модель собирает голоса, сигналы по сегментам "
                        "и формирует отчёт с победителем A/B."
                    )
                    _prompt_editor("summary.j2", height=420, key="ab_summary")

        # ── Кнопка запуска — под полем гипотезы ──────────────────────────────
        st.markdown("")
        rounds = 3
        run_clicked = st.button("▶ Запустить фокус-группу", type="primary", use_container_width=True)

        # ── Прогресс / результат — под кнопкой ───────────────────────────────
        if "active_session_id" in st.session_state:
            _s = api_get(f"/sessions/{st.session_state['active_session_id']}")
            if _s:
                if _s["status"] in ("pending", "running"):
                    done = len(_s.get("transcript", []))
                    total = _s["rounds_config"]
                    if done >= total:
                        st.progress(1.0, text="Формируется резюме…")
                    else:
                        st.progress(done / max(total, 1), text=f"Идёт сессия {done + 1} из {total}…")
                    st.caption(f"Модель: {_s.get('model_used', '—')}  ·  обновление каждые 5 сек")
                    time.sleep(5)
                    st.rerun()
                elif _s["status"] == "failed":
                    st.error(f"Ошибка: {_s.get('error', '?')}")
                elif _s["status"] == "completed":
                    render_compact_result(_s)

    # ── Правая: участники — плитки ───────────────────────────────────────────
    with col_right:
        # Заголовок + кнопка библиотеки в одну строку
        hdr_col, lib_btn_col = st.columns([3, 2])
        with hdr_col:
            st.subheader("Участники")
        with lib_btn_col:
            st.markdown("<div style='padding-top:10px'>", unsafe_allow_html=True)
            if st.button("＋ Библиотека участников", use_container_width=True):
                library_modal(product_id, set(p["id"] for p in personas))
            st.markdown("</div>", unsafe_allow_html=True)

        n_pre = sum(1 for p in personas if st.session_state.get(f"chk_{p['id']}", False))
        if n_pre == 0:
            st.caption("Выберите минимум 5 участников")
        elif n_pre >= 5:
            st.caption(f"Выбрано: {n_pre} ✓")
        else:
            st.caption(f"Выбрано: {n_pre} / 5 минимум ⚠")

        existing_ids: set[str] = set(p["id"] for p in personas)
        selected_ids: list[str] = []

        ARCH_MAP: dict[str, tuple[str, str]] = {
            # N2C = New to Company: пользовались ОСАГО, но в другой компании
            "S1": ("B2C", "N2C — новые для компании"),
            # N2P = New to Product: пользовались другим страхованием, пробуют ОСАГО впервые
            "S4": ("B2C", "N2P — новые для продукта"),
            "S2": ("B2C", "Loyalists — постоянные"),
            "S6": ("B2C", "Dissatisfied — негативный опыт"),
            "S5": ("B2B", "Financial Decision Makers"),
            "S3": ("B2E", "HR & People Ops"),
            # кастомные участники по выбранному сегменту
            "custom_b2c": ("B2C", "Другие (B2C)"),
            "custom_b2b": ("B2B", "Другие (B2B)"),
            "custom_b2e": ("B2E", "Другие (B2E)"),
            "custom":     ("B2C", "Другие (B2C)"),  # обратная совместимость
        }

        ARCH_LABELS = {
            "B2C": "B2C — Частные клиенты",
            "B2B": "B2B — Бизнес-клиенты",
            "B2E": "B2E — Корпоративные покупатели",
        }

        SUBCAT_ORDER = {
            "B2C": ["N2C — новые для компании", "N2P — новые для продукта",
                    "Loyalists — постоянные", "Dissatisfied — негативный опыт", "Другие (B2C)"],
            "B2B": ["Financial Decision Makers", "Другие (B2B)"],
            "B2E": ["HR & People Ops", "Другие (B2E)"],
        }

        if not personas:
            st.warning("Персоны не загружены")
        else:
            # Строим дерево
            tree: dict[str, dict[str, list]] = {}
            for p in personas:
                arch, subcat = ARCH_MAP.get(p["segment_id"], ("B2C", p["segment_label"]))
                tree.setdefault(arch, {}).setdefault(subcat, []).append(p)

            product_sector = product.get("sector") or "B2C"

            # Фильтр по сегменту
            available_archs = [a for a in ["B2C", "B2B", "B2E"] if a in tree]
            seg_filter = st.radio(
                "",
                ["Все"] + available_archs,
                horizontal=True,
                label_visibility="collapsed",
                key="seg_filter",
            )

            for arch in ["B2C", "B2B", "B2E"]:
                if arch not in tree:
                    continue
                if seg_filter != "Все" and arch != seg_filter:
                    continue

                # Раскрываем по умолчанию только сектор продукта (или выбранный фильтр)
                default_open = (arch == product_sector) or (product_sector == "Mixed") or (seg_filter == arch)

                with st.expander(ARCH_LABELS[arch], expanded=default_open):
                    ordered = [s for s in SUBCAT_ORDER.get(arch, []) if s in tree[arch]]
                    ordered += [s for s in tree[arch] if s not in ordered]

                    for subcat in ordered:
                        plist = tree[arch][subcat]
                        st.caption(subcat)
                        tile_cols = st.columns(2)
                        for i, p in enumerate(plist):
                            with tile_cols[i % 2]:
                                with st.container(border=True):
                                    age_str = f", {p['age']} лет" if p.get("age") else ""
                                    checked = st.checkbox(
                                        f"**{p['name']}**{age_str}",
                                        value=False,
                                        key=f"chk_{p['id']}",
                                    )
                                    st.caption(p["psychotype"])
                                    if checked:
                                        selected_ids.append(p["id"])

    if run_clicked:
        min_v = 1 if mode == "Проверка продуктовой гипотезы" else 2
        if not variants:
            st.warning("Опиши гипотезу" if min_v == 1 else "Нужно минимум 2 заполненных варианта")
        elif len(variants) < min_v:
            st.warning("Нужно минимум 2 заполненных варианта")
        elif len(selected_ids) < 5:
            st.warning(f"Выбрано {len(selected_ids)} участника — нужно минимум 5")
        else:
            hyp = api_post("/hypotheses", {
                "product_id": product_id,
                "title": hyp_title.strip(),
                "type": hyp_type,
                "variants": variants,
            })
            if hyp:
                sess = api_post("/sessions", {
                    "hypothesis_id": hyp["id"],
                    "persona_ids": selected_ids,
                    "rounds": int(rounds),
                })
                if sess:
                    st.session_state["active_session_id"] = sess["id"]
                    st.rerun()

    # ── История ───────────────────────────────────────────────────────────────
    active_id = st.session_state.get("active_session_id")
    all_sessions = api_get("/sessions") or []
    past = [s for s in all_sessions if s["status"] == "completed" and s["id"] != active_id]
    if past:
        with st.expander(f"История — {len(past)} завершённых сессий"):
            for s in reversed(past):
                c1, c2 = st.columns([5, 1])
                with c1:
                    st.write(f"`{s['id'][:8]}` — {s['created_at'][:16]}")
                with c2:
                    if st.button("Открыть", key=f"hist_{s['id']}"):
                        st.session_state["active_session_id"] = s["id"]
                        st.rerun()


if __name__ == "__main__":
    main()
