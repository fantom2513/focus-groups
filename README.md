# Focus Groups API

Сервис синтетических фокус-групп: тестирует продуктовые гипотезы через LLM-персон
(имитация качественного интервью — раунды реплик + итоговое саммари).

Перенесён из `focus-groups-prototype/` (FastAPI + Streamlit + Ollama, порт 8008) в
платформенный сервис на порту **8007**, проксируемый через api-gateway по `/api/focus-groups`.

## Тестовый режим

- **Хранилище — in-memory** (`storage.py`, dict-based CRUD). Без PostgreSQL/Alembic —
  данные сбрасываются при рестарте. Это сознательный выбор для тестового режима, не временная заглушка.
- **Фоновые сессии** запускаются через `asyncio.create_task` (in-process) — без очереди задач
  (Celery/ARQ). При рестарте незавершённые сессии теряются — приемлемо для теста.
- **Аутентификации нет.**

## UI для ручного теста (admin)

Полноценная React-страница пока не сделана (отдельный этап). Для ручного прогона полного флоу
(продукт → персоны → гипотеза → сессия → транскрипт + саммари) используется прототипный
Streamlit `ui.py` из `focus-groups-prototype/` — переключён на платформенный сервис через
`FOCUS_GROUPS_API_URL` (по умолчанию `http://api-gateway:9000/api/focus-groups`, без env —
`http://localhost:9000/api/focus-groups`).

- В docker-compose поднимается как `focus-groups-ui` на `:8501` (`docker-compose up focus-groups-ui`)
- Ссылка на него — в `/admin` фронтенда («Синтетические фокус-группы (тест)»)
- Локально: `cd focus-groups-prototype && FOCUS_GROUPS_API_URL=http://localhost:9000/api/focus-groups streamlit run ui.py`

## LLM — vLLM/OpenAI-совместимый (вместо Ollama)

В отличие от прототипа (самописный синхронный Ollama-клиент без ретраев), сервис использует
тот же LLM-стек, что и AI-саммари UMUX:

- `infrastructure/llm/client.py` — `VLLMClient` (async, `/v1/chat/completions`, structured output
  через JSON Schema, фоллбэк на `structured_output=False` при `STRUCTURED_OUTPUT_UNSUPPORTED`)
- `infrastructure/llm/retry.py` — `execute_with_retry` (экспоненциальный backoff + jitter,
  ретраятся `TIMEOUT`, `NETWORK_ERROR`, `INVALID_JSON`, `SCHEMA_MISMATCH`)
- `services/session_service.py` — дружелюбные русские сообщения об ошибках вместо сырых
  SSL/HTTP-трейсов (`_user_error_message`); сессия переходит в `status=failed` с понятным `error`,
  а не падает целиком

Оба модуля портированы из `services/umux-api/src/infrastructure/llm/` дословно — единственное
отличие: `complete_json` принимает опциональный `system`-промпт (прототип использует раздельные
system/user промпты, в отличие от umux-саммари с одним user-сообщением).

## Доступ

Только через api-gateway: `http://localhost:9000/api/focus-groups/...`
(прямого обращения к `:8007` извне платформы быть не должно — см. `proxy_focus_groups` в api-gateway).

## Переменные окружения

Используются те же переменные, что и для AI-саммари UMUX (`services/umux-api`) — единый
LLM-стек платформы, новых имён не вводим. Значения задаются отдельно в `environment:` блоке
контейнера `focus-groups` в docker-compose (могут отличаться от umux-api, например `UMUX_LLM_TIMEOUT`).

| Переменная | Default в этом сервисе | Описание |
|------------|------------------------|----------|
| `VLLM_URL` | — | URL LLM-бэкенда (vLLM/OpenAI-совместимый) |
| `VLLM_MODEL` | — | Модель |
| `VLLM_API_KEY` | — | API-ключ (опционально) |
| `VLLM_SSL_VERIFY` | `true` | Проверка SSL-сертификата LLM-бэкенда |
| `VLLM_STRUCTURED_OUTPUT` | `true` | Структурированный вывод через JSON Schema |
| `VLLM_TEMPERATURE` | `0.1` | Температура генерации |
| `UMUX_LLM_TIMEOUT` | `180` | Таймаут LLM-запроса (сек) |

## Рекомендованные режимы structured output

| Модель | Рекомендованный режим | Примечание |
|---|---|---|
| llama-3, mistral, qwen (без reasoning) | `json_schema` | Guided decoding на vLLM, строгое следование схеме |
| MiniMax M2.7 | `json_object` | Reasoning-модель, возвращает JSON в reasoning_content |
| DeepSeek-R1, QwQ | `json_object` | То же — reasoning pipeline |
| Любая модель | `none` | Резервный вариант: структура описывается в тексте промпта |

Установка: `LLM_RESPONSE_FORMAT_MODE=json_object` в `.env` или docker-compose environment.

## Архитектура слоёв

```
routers/ → services/ → storage (in-memory)
```

Без `repositories/`/`models/`/`alembic/` — намеренно, см. «Тестовый режим» выше.

## Запуск

```bash
cd services/focus-groups
pip install -r requirements.txt
uvicorn src.main:app --host 0.0.0.0 --port 8007 --reload
```

- `GET /health` → `{"status": "ok", "service": "focus-groups"}`
- `GET /docs` → Swagger со всеми роутами `/api/focus-groups/*`

## Тесты

```bash
cd services/focus-groups
pytest tests/
```

## План внедрения

Полный план переноса прототипа в сервис — `INTEGRATION_PLAN.md`.
