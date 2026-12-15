"""Яндекс Wordstat через Search API Yandex Cloud: частотность, похожие запросы, динамика, регионы.

YANDEX_SEARCH_API_KEY — API-ключ сервисного аккаунта Yandex Cloud с ролью search-api.webSearch.user
(консоль Yandex Cloud → Сервисные аккаунты → API-ключ). YANDEX_CLOUD_FOLDER_ID — id каталога (если ключ
не сервисного аккаунта). Wordstat в Search API платный по запросам — см. тарифы Yandex Cloud.
"""
import os
from datetime import date, timedelta

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from ..core import http, tools

API = "https://searchapi.api.cloud.yandex.net/v2/wordstat"
_client = httpx.Client(timeout=http.TIMEOUT, headers={"User-Agent": http.UA})
DEVICES = {"all": "DEVICE_ALL", "desktop": "DEVICE_DESKTOP", "phone": "DEVICE_PHONE", "tablet": "DEVICE_TABLET"}
PERIODS = {"month": "PERIOD_MONTHLY", "week": "PERIOD_WEEKLY", "day": "PERIOD_DAILY"}


def post(method, body, account=None):
    key = http.account_env("YANDEX_SEARCH_API_KEY", account)
    if not key:
        raise ToolError("Не задан YANDEX_SEARCH_API_KEY (API-ключ сервисного аккаунта Yandex Cloud).")
    folder = http.account_env("YANDEX_CLOUD_FOLDER_ID", account) or os.environ.get("YANDEX_CLOUD_FOLDER_ID")
    if folder:
        body = body | {"folderId": folder}
    r = http.request(_client, "POST", f"{API}/{method}", idempotent=True, label=f"Wordstat {method}",
                     headers={"Authorization": "Api-Key " + key}, json=body)
    http.raise_for(r, f"Wordstat {method}")
    return r.json()


def _common(regions, devices):
    body = {}
    if regions:
        body["regions"] = [str(r) for r in regions]
    if devices:
        bad = [d for d in devices if d not in DEVICES]
        if bad:
            raise ToolError(f"devices: {', '.join(DEVICES)}")
        body["devices"] = [DEVICES[d] for d in devices]
    return body


def setup(mcp):
    @mcp.tool()
    def wordstat_top(phrase: str, regions: list[int] | None = None, devices: list[str] | None = None,
                     limit: int = 50, account: str | None = None):
        """Частотность за последние 30 дней: сколько раз искали фразу и запросы с ней (results), плюс
        похожие запросы (associations). Операторы Wordstat работают: "кавычки", !точная форма, +предлог, -минус.
        regions — id регионов Яндекса (225 — Россия, 213 — Москва, 22 — Калининград). devices: all, desktop, phone, tablet."""
        res = post("topRequests", {"phrase": phrase, "numPhrases": max(1, min(limit, 2000))} | _common(regions, devices),
                   account)
        return tools.finish(res, limit)

    @mcp.tool()
    def wordstat_dynamics(phrase: str, period: str = "month", date_from: str | None = None,
                          date_to: str | None = None, regions: list[int] | None = None,
                          devices: list[str] | None = None, account: str | None = None):
        """Динамика спроса по фразе: число запросов и доля от всех запросов по месяцам/неделям/дням.
        period: month (по умолчанию за 12 месяцев), week, day. Даты YYYY-MM-DD."""
        if period not in PERIODS:
            raise ToolError("period: month, week или day")
        dt = date.fromisoformat(date_to) if date_to else date.today()
        back = {"month": 365, "week": 90, "day": 30}[period]
        df = date.fromisoformat(date_from) if date_from else dt - timedelta(days=back)
        # API требует целых периодов: неделя — пн..вс, месяц — с 1-го по последний день
        if period == "month":
            df = df.replace(day=1)
            if (dt + timedelta(days=1)).month == dt.month:
                dt = dt.replace(day=1) - timedelta(days=1)  # последний полный месяц
        elif period == "week":
            df -= timedelta(days=df.weekday())
            dt -= timedelta(days=(dt.weekday() + 1) % 7)  # последнее воскресенье
        body = {"phrase": phrase, "period": PERIODS[period], "fromDate": f"{df}T00:00:00Z",
                "toDate": f"{dt}T23:59:59Z"} | _common(regions, devices)
        return tools.finish(post("dynamics", body, account), 400)

    @mcp.tool()
    def wordstat_regions(phrase: str, limit: int = 30, devices: list[str] | None = None, account: str | None = None):
        """Где ищут фразу: регионы за 30 дней — число запросов, доля и индекс интереса (affinity >1 — интерес
        выше среднего по стране). Полезно для выбора гео в рекламе."""
        res = post("regions", {"phrase": phrase} | _common(None, devices), account)
        items = sorted(res.get("results", []), key=lambda r: -int(r.get("count", 0) or 0))
        return tools.finish({"results": items[:limit], "_total": len(items)}, limit)
