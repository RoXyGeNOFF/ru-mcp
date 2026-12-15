"""Готовые сценарии (MCP prompts): в Claude Desktop/Code они видны как команды, например /seller_morning_brief.

Сценарий регистрируется, только если запущены нужные ему сервисы. Тексты задают план: какие инструменты
вызвать, что посчитать и в каком виде отдать результат. Записи и траты сценарии не делают — только
предлагают, а действие выполняется после явного согласия пользователя.
"""

RULES = ("Правила: только чтение. Если что-то стоит изменить (ответить, поменять цену, остановить рекламу) — "
         "предложи конкретное действие с текстом/суммой и жди моего согласия. Цифры — из инструментов, не выдумывай. "
         "Итог — коротко: главное сверху, таблица, 3–5 действий по приоритету.")


def _brief(days, wb, ozon):
    parts = [f"Подготовь утреннюю сводку продавца за последние {days} дн. и сравни со вчерашним днём, где возможно."]
    if wb:
        parts.append("WB: wb_sales_report (group_by=day, затем group_by=nm) — заказы, выкупы, % выкупа, к перечислению; "
                     "wb_stocks — товары, которых осталось меньше чем на 7 дней продаж; "
                     "wb_feedbacks — неотвеченные отзывы и вопросы, отдельно с оценкой ниже 4.")
    if ozon:
        parts.append("Ozon: ozon_postings (fbs, статус awaiting_packaging — что собрать сегодня); "
                     "ozon_analytics (revenue, ordered_units по дням); ozon_finance_summary за неделю; "
                     "ozon_stocks — товары на исходе.")
    parts.append("Выдели аномалии: падение продаж товара >30%, всплеск возвратов, нулевые остатки у ходовых позиций.")
    return " ".join(parts) + " " + RULES


PROMPTS = {
    "seller_morning_brief": {
        "needs": {"wb", "ozon"}, "any": True,
        "description": "Утренняя сводка продавца WB/Ozon: продажи, выкуп, что собрать, что заканчивается, отзывы.",
        "fn": lambda services: (lambda days=1: _brief(days, "wb" in services, "ozon" in services)),
    },
    "reviews_triage": {
        "needs": {"wb"},
        "description": "Разбор неотвеченных отзывов и вопросов WB с черновиками ответов.",
        "fn": lambda services: (lambda tone="вежливо, по делу, без шаблонов": (
            "Возьми wb_feedbacks (kind=feedbacks и kind=questions, is_answered=false). Сгруппируй по товарам и темам "
            "(брак, размер, доставка, комплектация, похвала). Для каждого отзыва/вопроса предложи ответ: "
            f"{tone}; до 500 знаков; на негатив — признать, объяснить, что сделаем; без обещаний компенсаций. "
            "Отдельно: повторяющиеся претензии к одному товару — это сигнал к карточке или поставщику. "
            "Не отправляй ответы, пока я не одобрю каждый (потом wb_answer с confirm=true). " + RULES)),
    },
    "ads_audit": {
        "needs": {"direct"},
        "description": "Аудит Яндекс.Директа: расход, CPA, мусорные запросы и площадки, что отключить.",
        "fn": lambda services: (lambda days=14, goal_id="": (
            f"Аудит Директа за {days} дн. direct_campaigns — активные кампании. direct_report: "
            "CAMPAIGN_PERFORMANCE_REPORT по кампаниям (Cost, Clicks, Conversions, CostPerConversion"
            + (f", goals=[{goal_id}]" if goal_id else "") + "); SEARCH_QUERY_PERFORMANCE_REPORT (Query, Cost, Clicks, "
            "Conversions, order_by=Cost) — запросы с расходом без конверсий → кандидаты в минус-слова; "
            "CUSTOM_REPORT по Placement для РСЯ — площадки с расходом без конверсий. "
            + ("Сверь с Метрикой: metrika_sources_summary — визиты и конверсии по кампаниям Директа, отказы. "
               if "metrika" in services else "")
            + "Дай таблицу кампаний с CPA и выводом, список минус-слов и площадок для исключения. " + RULES)),
    },
    "avito_audit": {
        "needs": {"avito"},
        "description": "Аудит Авито: цена контакта, объявления без контактов, на что уходят деньги.",
        "fn": lambda services: (lambda days=30: (
            f"avito_report за {days} дн.: расход по типам и услугам, цена контакта. Найди объявления с просмотрами, "
            "но без контактов (проблема в цене, фото или тексте), и объявления-лидеры (что в них работает). "
            "avito_chats unread_only=true — есть ли чаты без ответа. Предложи 5 конкретных правок. " + RULES)),
    },
    "stock_reconcile": {
        "needs": {"1c"}, "also": {"wb", "ozon"},
        "description": "Сверка остатков 1С с маркетплейсами: расхождения по артикулам.",
        "fn": lambda services: (lambda register="", warehouse_condition="": (
            "Сверь остатки учёта 1С с маркетплейсами. 1С: onec_entities prefix=AccumulationRegister_ — найди регистр "
            "остатков товаров" + (f" ({register})" if register else "") + ", onec_register table=Balance"
            + (f" condition=\"{warehouse_condition}\"" if warehouse_condition else "") + "; артикулы — из "
            "Catalog_Номенклатура (поле Артикул). "
            + ("WB: wb_stocks seller_warehouses=true. " if "wb" in services else "")
            + ("Ozon: ozon_stocks (fbs present). " if "ozon" in services else "")
            + "Сопоставь по артикулу продавца, покажи расхождения больше 0, отдельно — есть в 1С, нет на площадке. "
            + RULES)),
    },
    "semantic_core": {
        "needs": {"wordstat"},
        "description": "Семантика из Wordstat: частотность, кластеры, минус-слова, сезонность.",
        "fn": lambda services: (lambda topic, region="": (
            f"Собери семантику по теме «{topic}»" + (f" для региона {region}" if region else "") + ". wordstat_top по "
            "основной фразе и 3–5 расширениям, wordstat_dynamics (month) для сезонности, wordstat_regions — где спрос "
            "выше среднего. Сгруппируй запросы в кластеры по намерению (купить, цена, отзывы, своими руками), "
            "отметь нецелевые → минус-слова. "
            + ("Сравни с текущими ключами Директа (direct_call keywords get). " if "direct" in services else "")
            + RULES)),
    },
}


def register(mcp, services: set[str]) -> None:
    for name, p in PROMPTS.items():
        need = p["needs"]
        ok = bool(need & services) if p.get("any") else need <= services
        if ok:
            mcp.prompt(name=name, description=p["description"])(p["fn"](services))
