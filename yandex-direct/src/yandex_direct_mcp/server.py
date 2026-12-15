"""MCP-сервер для Яндекс.Директа (API v5).

Переменные окружения:
  YANDEX_DIRECT_TOKEN — OAuth-токен с доступом к API Директа
  YANDEX_DIRECT_CLIENT_LOGIN — логин клиента (нужен агентствам и представителям)
  YANDEX_DIRECT_SANDBOX=1 — работать с песочницей api-sandbox.direct.yandex.com
  YANDEX_DIRECT_ALLOW_WRITE=1 — включить остановку/запуск кампаний и ключевых фраз.
Бюджеты, ставки и стратегии сервер не меняет.
"""
import csv
import io
import os
import time
from datetime import date, timedelta

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

mcp = MCPServer("yandex-direct")
HOST = "https://api-sandbox.direct.yandex.com" if os.environ.get("YANDEX_DIRECT_SANDBOX") == "1" \
    else "https://api.direct.yandex.com"
http = httpx.Client(base_url=HOST, timeout=120)


def _headers():
    h = {"Authorization": "Bearer " + os.environ["YANDEX_DIRECT_TOKEN"], "Accept-Language": "ru"}
    if os.environ.get("YANDEX_DIRECT_CLIENT_LOGIN"):
        h["Client-Login"] = os.environ["YANDEX_DIRECT_CLIENT_LOGIN"]
    return h


def call(service: str, method: str, params: dict, version: str = "v5"):
    r = http.post(f"/json/{version}/{service}", headers=_headers(), json={"method": method, "params": params})
    j = r.json()
    if "error" in j:
        e = j["error"]
        raise ToolError(f"Директ {e.get('error_code')}: {e.get('error_string')} — {e.get('error_detail')}")
    return j.get("result", j)


def _crit(campaign_ids=None, ad_group_ids=None, ids=None):
    c = {}
    if ids:
        c["Ids"] = ids
    if campaign_ids:
        c["CampaignIds"] = campaign_ids
    if ad_group_ids:
        c["AdGroupIds"] = ad_group_ids
    if not c:
        raise ToolError("Укажите campaign_ids, ad_group_ids или ids")
    return c


@mcp.tool()
def direct_campaigns(ids: list[int] | None = None, states: list[str] | None = None):
    """Кампании аккаунта: id, название, тип, состояние, статус, дневной бюджет, показы/клики за всё время.
    states: ON, OFF, SUSPENDED, ENDED, CONVERTED, ARCHIVED. Видит и единые кампании (ЕПК)."""
    crit = {}
    if ids:
        crit["Ids"] = ids
    if states:
        crit["States"] = states
    return call("campaigns", "get", {
        "SelectionCriteria": crit,
        "FieldNames": ["Id", "Name", "Type", "State", "Status", "StatusPayment", "StartDate", "EndDate",
                       "DailyBudget", "Statistics", "Funds", "Currency"]}, version="v501")


@mcp.tool()
def direct_ad_groups(campaign_ids: list[int] | None = None, ids: list[int] | None = None):
    """Группы объявлений по кампаниям: id, название, регионы, статус, тип."""
    return call("adgroups", "get", {
        "SelectionCriteria": _crit(campaign_ids, None, ids),
        "FieldNames": ["Id", "Name", "CampaignId", "RegionIds", "NegativeKeywords", "Status",
                       "ServingStatus", "Type"]}, version="v501")


@mcp.tool()
def direct_ads(campaign_ids: list[int] | None = None, ad_group_ids: list[int] | None = None,
               ids: list[int] | None = None):
    """Объявления: тексты, заголовки, ссылки, статус модерации и показов."""
    return call("ads", "get", {
        "SelectionCriteria": _crit(campaign_ids, ad_group_ids, ids),
        "FieldNames": ["Id", "AdGroupId", "CampaignId", "State", "Status", "StatusClarification", "Type"],
        "TextAdFieldNames": ["Title", "Title2", "Text", "Href", "DisplayUrlPath"]}, version="v501")


@mcp.tool()
def direct_keywords(campaign_ids: list[int] | None = None, ad_group_ids: list[int] | None = None,
                    ids: list[int] | None = None):
    """Ключевые фразы и автотаргетинг: фраза, состояние, статус, ставки, статистика показов."""
    return call("keywords", "get", {
        "SelectionCriteria": _crit(campaign_ids, ad_group_ids, ids),
        "FieldNames": ["Id", "Keyword", "AdGroupId", "CampaignId", "State", "Status", "ServingStatus",
                       "Bid", "ContextBid", "StatisticsSearch", "StatisticsNetwork"]})


@mcp.tool()
def direct_report(date_from: str | None = None, date_to: str | None = None,
                  report_type: str = "CAMPAIGN_PERFORMANCE_REPORT", field_names: list[str] | None = None,
                  campaign_ids: list[int] | None = None, goals: list[int] | None = None,
                  max_rows: int = 500):
    """Отчёт статистики. Даты YYYY-MM-DD (по умолчанию 7 дней). Деньги в рублях, без НДС.
    report_type: CAMPAIGN_PERFORMANCE_REPORT, ADGROUP_PERFORMANCE_REPORT, AD_PERFORMANCE_REPORT,
    CRITERIA_PERFORMANCE_REPORT, SEARCH_QUERY_PERFORMANCE_REPORT, CUSTOM_REPORT.
    field_names по умолчанию: Date, CampaignName, Impressions, Clicks, Cost, Ctr, AvgCpc, Conversions.
    Пример других полей: Placement, Query, Criterion, AdNetworkType, LocationOfPresenceName, CostPerConversion.
    goals — id целей Метрики для Conversions/CostPerConversion."""
    to = date_to or str(date.today() - timedelta(days=1))
    df = date_from or str(date.fromisoformat(to) - timedelta(days=6))
    fields = field_names or ["Date", "CampaignName", "Impressions", "Clicks", "Cost", "Ctr", "AvgCpc", "Conversions"]
    sel = {"DateFrom": df, "DateTo": to}
    if campaign_ids:
        sel["Filter"] = [{"Field": "CampaignId", "Operator": "IN", "Values": [str(i) for i in campaign_ids]}]
    spec = {"SelectionCriteria": sel, "FieldNames": fields,
            "ReportName": f"mcp {report_type} {df} {to} {hash((tuple(fields), tuple(campaign_ids or []), tuple(goals or [])))}",
            "ReportType": report_type, "DateRangeType": "CUSTOM_DATE", "Format": "TSV",
            "IncludeVAT": "NO", "IncludeDiscount": "NO"}
    if goals:
        spec["Goals"] = [str(g) for g in goals]
        spec["AttributionModels"] = ["AUTO"]
    h = _headers() | {"processingMode": "auto", "returnMoneyInMicros": "false",
                      "skipReportHeader": "true", "skipReportSummary": "true"}
    for _ in range(30):
        r = http.post("/json/v5/reports", headers=h, json={"params": spec})
        if r.status_code == 200:
            rows = list(csv.DictReader(io.StringIO(r.text), delimiter="\t"))
            return {"total_rows": len(rows), "rows": rows[:max_rows]}
        if r.status_code in (201, 202):
            time.sleep(min(int(r.headers.get("retryIn", 5)), 15))
            continue
        raise ToolError(f"Директ отчёт {r.status_code}: {r.text[:500]}")
    raise ToolError("Отчёт не готов за отведённое время, повторите запрос позже")


@mcp.tool()
def direct_dictionaries(names: list[str]):
    """Справочники Директа: GeoRegions, Currencies, Interests, Constants, AdCategories и др."""
    return call("dictionaries", "get", {"DictionaryNames": names})


if os.environ.get("YANDEX_DIRECT_ALLOW_WRITE") == "1":
    @mcp.tool()
    def direct_campaigns_set_state(ids: list[int], action: str):
        """Остановить или запустить кампании. action: suspend или resume."""
        if action not in ("suspend", "resume"):
            raise ToolError("action: suspend или resume")
        return call("campaigns", action, {"SelectionCriteria": {"Ids": ids}}, version="v501")

    @mcp.tool()
    def direct_keywords_set_state(ids: list[int], action: str):
        """Остановить или запустить ключевые фразы. action: suspend или resume."""
        if action not in ("suspend", "resume"):
            raise ToolError("action: suspend или resume")
        return call("keywords", action, {"SelectionCriteria": {"Ids": ids}})


def main():
    mcp.run()


if __name__ == "__main__":
    main()
