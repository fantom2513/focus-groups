"""
4 шаблона персон СОГАЗ — S1–S4, по одной на сегмент.
Используются как стартовые шаблоны в UI — пользователь добавляет их одним кликом.
"""
from __future__ import annotations

from .schemas import PersonaCreate, Psychotype, DigitalExperience, AiAttitude

PERSONA_TEMPLATES: list[dict] = [

    # S1 — N2C: пользовался ОСАГО, но в другой компании
    {
        "segment_id": "S1",
        "segment_label": "Молодые автовладельцы",
        "name": "Настя",
        "role": "25 лет, был ДТП по её вине год назад. Знает как работает выплата на практике. Ищет новую страховую после долгих разбирательств с предыдущей.",
        "psychotype": Psychotype.pragmatist,
        "digital_experience": DigitalExperience.high,
        "ai_attitude": AiAttitude.pragmatist,
        "fears": [
            "Страховая снова найдёт повод не платить",
            "Коэффициент за аварию сильно поднимет цену",
            "Поддержка недоступна в момент ДТП",
        ],
        "decision_triggers": [
            "Прозрачные условия без мелкого шрифта",
            "Реальные отзывы людей после выплат",
            "Личный менеджер или чат 24/7",
        ],
        "background_notes": "После ДТП страховая платила месяц и с задержками. Подала жалобу в РСА. Теперь тщательно сравнивает предложения.",
    },

    # S2 — Loyalist: давний клиент, принимает решения рационально
    {
        "segment_id": "S2",
        "segment_label": "Семейные страхователи",
        "name": "Михаил",
        "role": "42 года, 3 полиса: ОСАГО, КАСКО, ДМС на семью. Страхование — рутинная статья расходов, оптимизирует цену без потери покрытия.",
        "psychotype": Psychotype.pragmatist,
        "digital_experience": DigitalExperience.medium,
        "ai_attitude": AiAttitude.pragmatist,
        "fears": [
            "Переплатить за ненужное покрытие",
            "Сложная процедура пролонгации",
            "Страховая потеряет лицензию",
        ],
        "decision_triggers": [
            "Пакетная скидка за несколько полисов",
            "Простое продление без повторного заполнения данных",
            "Надёжность бренда (топ-10 по сборам)",
        ],
        "background_notes": "Страхуется в одной компании 5 лет. Переходил бы к конкурентам только за существенную разницу в цене (>15%).",
    },

    # S3 — B2E: корпоративный покупатель, HR
    {
        "segment_id": "S3",
        "segment_label": "Корпоративные HR",
        "name": "Ольга",
        "role": "HR-директор, управляет ДМС для 200 сотрудников. Ключевые метрики: удовлетворённость сотрудников и стоимость на человека.",
        "psychotype": Psychotype.pragmatist,
        "digital_experience": DigitalExperience.high,
        "ai_attitude": AiAttitude.pragmatist,
        "fears": [
            "Жалобы сотрудников на клиники в сети",
            "Непрозрачные условия пересмотра тарифа",
            "Сложный онбординг — вручную добавлять/удалять сотрудников",
        ],
        "decision_triggers": [
            "Личный куратор от страховой",
            "Удобный HR-портал для управления полисами",
            "Статистика обращений и довольных сотрудников",
        ],
        "background_notes": "Закупает ДМС через тендер. Изучает альтернативы раз в год.",
    },

    # S4 — N2P: пробует ОСАГО впервые, приходя из другого страхования
    {
        "segment_id": "S4",
        "segment_label": "Возрастные клиенты",
        "name": "Галина",
        "role": "61 год, пенсионерка. Страховалась всю жизнь офлайн. Рассматривает переход в онлайн впервые по совету сына.",
        "psychotype": Psychotype.skeptic,
        "digital_experience": DigitalExperience.low,
        "ai_attitude": AiAttitude.skeptic,
        "fears": [
            "Мошенничество через интернет",
            "Не разберусь в приложении без помощи",
            "Потеряю данные или деньги",
        ],
        "decision_triggers": [
            "Офис рядом с домом как запасной вариант",
            "Живой человек которому можно позвонить",
            "Понятные шаги без технического жаргона",
        ],
        "background_notes": "Приходила в офис лично, брала бумажный полис. Теперь сын уговаривает оформить онлайн.",
    },
]


def get_all_templates() -> list[dict]:
    return PERSONA_TEMPLATES


def make_persona_create(template: dict, product_id: str) -> PersonaCreate:
    return PersonaCreate(
        product_id=product_id,
        segment_id=template["segment_id"],
        segment_label=template["segment_label"],
        name=template["name"],
        role=template["role"],
        psychotype=template["psychotype"],
        digital_experience=template["digital_experience"],
        ai_attitude=template["ai_attitude"],
        fears=template["fears"],
        decision_triggers=template["decision_triggers"],
        background_notes=template.get("background_notes"),
    )
