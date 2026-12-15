"""Яндекс.Директ API v5/v501: все сервисы через один вызов + отчёты и готовые инструменты.

YANDEX_DIRECT_TOKEN — OAuth-токен с доступом к API Директа.
YANDEX_DIRECT_CLIENT_LOGIN — логин клиента (агентствам и представителям), можно передавать в вызове.
YANDEX_DIRECT_SANDBOX=1 — песочница. Кабинеты: YANDEX_DIRECT_TOKEN__<ИМЯ> (account="<имя>").
YANDEX_DIRECT_ALLOW_WRITE=1 — запись; YANDEX_DIRECT_ALLOW_MONEY=1 — ставки, бюджеты, стратегии, запуск показов.
"""
import csv
import io
import os
import time
from datetime import date, timedelta

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from ..core import http, safety, tools

SVC = "yandex_direct"
_client = httpx.Client(timeout=120, headers={"User-Agent": http.UA})

# Сервисы API v5 и их методы (документация: yandex.ru/dev/direct/doc/ru/)
SERVICES = {
    "campaigns": ("Кампании (в т.ч. ЕПК)", "get add update delete suspend resume archive unarchive"),
    "adgroups": ("Группы объявлений", "get add update delete"),
    "ads": ("Объявления", "get add update delete suspend resume archive unarchive moderate"),
    "keywords": ("Ключевые фразы и автотаргетинг", "get add update delete suspend resume"),
    "keywordbids": ("Ставки и приоритеты фраз", "get set setAuto"),
    "bids": ("Ставки (устаревший сервис)", "get set setAuto"),
    "bidmodifiers": ("Корректировки ставок", "get add set delete"),
    "strategies": ("Пакетные стратегии", "get add update archive unarchive"),
    "audiencetargets": ("Условия нацеливания на аудиторию", "get add delete suspend resume setBids"),
    "retargetinglists": ("Условия ретаргетинга", "get add update delete"),
    "dynamictextadtargets": ("Таргетинги динамических объявлений", "get add delete suspend resume setBids"),
    "smartadtargets": ("Таргетинги смарт-баннеров", "get add update delete suspend resume setBids"),
    "negativekeywordsharedsets": ("Наборы минус-фраз", "get add update delete"),
    "sitelinks": ("Быстрые ссылки", "get add delete"),
    "vcards": ("Визитки", "get add delete"),
    "adextensions": ("Уточнения", "get add delete"),
    "adimages": ("Изображения", "get add delete"),
    "advideos": ("Видео", "get add"),
    "creatives": ("Креативы", "get add"),
    "feeds": ("Фиды", "get add update delete"),
    "turbopages": ("Турбо-страницы", "get"),
    "businesses": ("Организации Яндекс Бизнеса", "get"),
    "leads": ("Лиды с форм", "get"),
    "changes": ("Изменения с даты", "check checkCampaigns checkDictionaries"),
    "dictionaries": ("Справочники", "get"),
    "keywordsresearch": ("Подбор и чистка фраз", "hasSearchVolume deduplicate"),
    "clients": ("Параметры клиента", "get update"),
    "agencyclients": ("Клиенты агентства", "get add update"),
}
V501 = {"campaigns", "adgroups", "ads", "strategies"}
READ = {"get", "check", "checkCampaigns", "checkDictionaries", "hasSearchVolume", "deduplicate"}
MONEY_SERVICES = {"keywordbids", "bids", "bidmodifiers", "strategies"}
MONEY_METHODS = {"set", "setAuto", "setBids", "resume", "unarchive", "moderate"}


def level(service: str, method: str, params=None) -> str:
    """read — получение; money — ставки, бюджеты, стратегии и всё, что запускает показы (resume, moderate);
    destructive — удаление и архив; write — остальное (в т.ч. остановка показов)."""
    if method in READ:
        return "read"
    # keywords.add/update, audiencetargets.add и т.п. принимают Bid/ContextBid/Strategy в параметрах
    if params is not None and safety.body_has_money(params):
        return "money"
    if service in MONEY_SERVICES or method in MONEY_METHODS or (service == "campaigns" and method in ("add", "update")):
        return "money"
    if method in ("delete", "archive"):
        return "destructive"
    return "write"


def _host():
    return "https://api-sandbox.direct.yandex.com" if os.environ.get("YANDEX_DIRECT_SANDBOX") == "1" \
        else "https://api.direct.yandex.com"


def _headers(account, client_login):
    token = http.account_env("YANDEX_DIRECT_TOKEN", account)
    if not token:
        raise ToolError("Не задан YANDEX_DIRECT_TOKEN (OAuth-токен с доступом к API Директа).")
    h = {"Authorization": "Bearer " + token, "Accept-Language": "ru"}
    login = client_login or http.account_env("YANDEX_DIRECT_CLIENT_LOGIN", account)
    if login:
        h["Client-Login"] = login
    return h


def call(service, method, params, account=None, client_login=None):
    version = "v501" if service in V501 else "v5"
    r = http.request(_client, "POST", f"{_host()}/json/{version}/{service}", idempotent=level(service, method) == "read",
                     label=f"Директ {service}.{method}", headers=_headers(account, client_login),
                     json={"method": method, "params": params})
    http.raise_for(r, f"Директ {service}.{method}")
    j = r.json()
    if "error" in j:
        e = j["error"]
        raise ToolError(f"Директ {e.get('error_code')}: {e.get('error_string')} — {e.get('error_detail')}")
    units = r.headers.get("Units")
    res = j.get("result", j)
    if units and isinstance(res, dict):
        res["_units"] = units  # израсходовано/остаток/суточный лимит баллов API
    return res


def setup(mcp):
    @mcp.tool()
    def direct_check(account: str | None = None, client_login: str | None = None):
        """Проверка подключения к Директу: логин, валюта, тип клиента, баллы API, включённые режимы."""
        res = call("clients", "get", {"FieldNames": ["Login", "ClientId", "Currency", "Type", "AccountQuality"]},
                   account, client_login)
        return tools.finish({"client": res, "sandbox": os.environ.get("YANDEX_DIRECT_SANDBOX") == "1",
                             "write_enabled": safety.allowed(SVC, "write"), "money_enabled": safety.allowed(SVC, "money")})

    @mcp.tool()
    def direct_methods(service: str | None = None):
        """Сервисы и методы API Директа с уровнем риска. Параметры каждого метода — в документации
        yandex.ru/dev/direct/doc/ru/<service>/<method>. Вызов — direct_call."""
        if service:
            if service not in SERVICES:
                raise ToolError(f"Нет сервиса {service}. Есть: {', '.join(SERVICES)}")
            title, methods = SERVICES[service]
            return {"service": service, "title": title, "version": "v501" if service in V501 else "v5",
                    "methods": {m: level(service, m) for m in methods.split()},
                    "doc": f"https://yandex.ru/dev/direct/doc/ru/{service}/{service}"}
        return {s: {"title": t, "methods": {m: level(s, m) for m in ms.split()}} for s, (t, ms) in SERVICES.items()}

    @mcp.tool()
    def direct_call(service: str, method: str, params: dict, confirm: bool = False, max_items: int = 100,
                    account: str | None = None, client_login: str | None = None):
        """Любой метод API Директа: service (campaigns, ads, keywords, keywordbids, bidmodifiers...),
        method (get, add, update, suspend...), params — как в документации (SelectionCriteria, FieldNames...).
        Чтение — сразу. Запись — YANDEX_DIRECT_ALLOW_WRITE=1 и confirm=true; ставки, бюджеты, стратегии,
        запуск показов — YANDEX_DIRECT_ALLOW_MONEY=1 и confirm=true. Список методов — direct_methods."""
        if service not in SERVICES:
            raise ToolError(f"Нет сервиса {service}. Есть: {', '.join(SERVICES)}")
        try:
            safety.check(SVC, level(service, method, params), confirm)
        except safety.Blocked as e:
            raise ToolError(str(e)) from None
        return tools.finish(call(service, method, params, account, client_login), max_items)

    @mcp.tool()
    def direct_campaigns(states: list[str] | None = None, ids: list[int] | None = None,
                         account: str | None = None, client_login: str | None = None):
        """Кампании: id, название, тип, состояние, статус, дневной бюджет, статистика за всё время.
        states: ON, OFF, SUSPENDED, ENDED, CONVERTED, ARCHIVED. Видит единые кампании (ЕПК)."""
        crit = ({"Ids": ids} if ids else {}) | ({"States": states} if states else {})
        return tools.finish(call("campaigns", "get", {
            "SelectionCriteria": crit,
            "FieldNames": ["Id", "Name", "Type", "State", "Status", "StatusPayment", "StartDate", "EndDate",
                           "DailyBudget", "Statistics", "Funds", "Currency"]}, account, client_login), 200)

    @mcp.tool()
    def direct_report(date_from: str | None = None, date_to: str | None = None,
                      report_type: str = "CAMPAIGN_PERFORMANCE_REPORT", field_names: list[str] | None = None,
                      campaign_ids: list[int] | None = None, goals: list[int] | None = None,
                      order_by: str | None = None, max_rows: int = 300, account: str | None = None,
                      client_login: str | None = None):
        """Отчёт статистики. Даты YYYY-MM-DD (по умолчанию 7 дней до вчера). Деньги — рубли без НДС.
        report_type: CAMPAIGN_PERFORMANCE_REPORT, ADGROUP_PERFORMANCE_REPORT, AD_PERFORMANCE_REPORT,
        CRITERIA_PERFORMANCE_REPORT, SEARCH_QUERY_PERFORMANCE_REPORT, REACH_AND_FREQUENCY_PERFORMANCE_REPORT,
        CUSTOM_REPORT. field_names по умолчанию: Date, CampaignName, Impressions, Clicks, Cost, Ctr, AvgCpc,
        Conversions. Ещё: Placement, Query, Criterion, AdNetworkType, Device, LocationOfPresenceName,
        CostPerConversion, Age, Gender. goals — цели Метрики. order_by — поле сортировки по убыванию (Cost)."""
        to = date_to or str(date.today() - timedelta(days=1))
        df = date_from or str(date.fromisoformat(to) - timedelta(days=6))
        fields = field_names or ["Date", "CampaignName", "Impressions", "Clicks", "Cost", "Ctr", "AvgCpc",
                                 "Conversions"]
        sel = {"DateFrom": df, "DateTo": to}
        if campaign_ids:
            sel["Filter"] = [{"Field": "CampaignId", "Operator": "IN", "Values": [str(i) for i in campaign_ids]}]
        spec = {"SelectionCriteria": sel, "FieldNames": fields,
                "ReportName": f"ru-mcp {report_type} {df} {to} "
                              f"{abs(hash((tuple(fields), tuple(campaign_ids or []), tuple(goals or []))))}",
                "ReportType": report_type, "DateRangeType": "CUSTOM_DATE", "Format": "TSV",
                "IncludeVAT": "NO", "IncludeDiscount": "NO"}
        if goals:
            spec |= {"Goals": [str(g) for g in goals], "AttributionModels": ["AUTO"]}
        h = _headers(account, client_login) | {"processingMode": "auto", "returnMoneyInMicros": "false",
                                               "skipReportHeader": "true", "skipReportSummary": "true"}
        for _ in range(40):
            r = http.request(_client, "POST", f"{_host()}/json/v5/reports", idempotent=True, label="Директ отчёт",
                             headers=h, json={"params": spec})
            if r.status_code == 200:
                rows = list(csv.DictReader(io.StringIO(r.text), delimiter="\t"))
                if order_by and rows and order_by in rows[0]:
                    rows.sort(key=lambda x: -float(x[order_by]) if x[order_by].replace(".", "", 1).isdigit() else 0)
                total = {}
                for f in ("Impressions", "Clicks", "Cost", "Conversions"):
                    if rows and f in rows[0]:
                        total[f] = round(sum(float(x[f]) for x in rows if x[f] not in ("", "--")), 2)
                if total.get("Clicks") and "Cost" in total:
                    total["AvgCpc"] = round(total["Cost"] / total["Clicks"], 2)
                if total.get("Conversions") and "Cost" in total:
                    total["CostPerConversion"] = round(total["Cost"] / total["Conversions"], 2)
                return {"period": [df, to], "total_rows": len(rows), "total": total, "rows": rows[:max_rows]}
            if r.status_code in (201, 202):
                time.sleep(min(int(r.headers.get("retryIn", 5)), 15))
                continue
            http.raise_for(r, "Директ отчёт")
        raise ToolError("Отчёт не готов за отведённое время — повторите запрос позже (Директ строит его в фоне).")
