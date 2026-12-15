"""MCP-сервер для Ozon Seller API (api-seller.ozon.ru).

Переменные окружения:
  OZON_CLIENT_ID, OZON_API_KEY — из кабинета продавца: Настройки → Seller API.
Сервер только читает: цены, остатки и карточки не меняет.
"""
import os
import time
from datetime import date, datetime, timedelta, timezone

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

mcp = MCPServer("ozon")
http = httpx.Client(base_url="https://api-seller.ozon.ru", timeout=60)


def post(path: str, body: dict):
    h = {"Client-Id": os.environ["OZON_CLIENT_ID"], "Api-Key": os.environ["OZON_API_KEY"]}
    for attempt in range(4):
        r = http.post(path, headers=h, json=body)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(3 * (attempt + 1))
            continue
        break
    if r.status_code >= 400:
        raise ToolError(f"Ozon {r.status_code} {path}: {r.text[:500]}")
    return r.json()


def _ids(offer_ids, product_ids):
    f = {}
    if offer_ids:
        f["offer_id"] = offer_ids
    if product_ids:
        f["product_id"] = [str(i) for i in product_ids]
    return f


def _iso(d: str | None, days_back: int) -> str:
    if d:
        return d if "T" in d else f"{d}T00:00:00Z"
    return (datetime.now(timezone.utc) - timedelta(days=days_back)).strftime("%Y-%m-%dT%H:%M:%SZ")


@mcp.tool()
def ozon_products(visibility: str = "ALL", limit: int = 100, last_id: str = "",
                  offer_ids: list[str] | None = None, product_ids: list[int] | None = None):
    """Список товаров (product_id, offer_id, архивность). visibility: ALL, VISIBLE, INVISIBLE,
    EMPTY_STOCK, ARCHIVED и др. Пагинация: передайте last_id из прошлого ответа. limit до 1000."""
    f = _ids(offer_ids, product_ids) or {"visibility": visibility}
    return post("/v3/product/list", {"filter": f, "last_id": last_id, "limit": min(limit, 1000)})


@mcp.tool()
def ozon_product_info(offer_ids: list[str] | None = None, product_ids: list[int] | None = None,
                      skus: list[int] | None = None):
    """Карточки товаров: название, цены, статусы, штрихкоды, остатки, картинки. До 1000 id одного типа."""
    body = _ids(offer_ids, product_ids)
    if skus:
        body["sku"] = [str(s) for s in skus]
    if not body:
        raise ToolError("Укажите offer_ids, product_ids или skus")
    return post("/v3/product/info/list", body)


@mcp.tool()
def ozon_stocks(offer_ids: list[str] | None = None, product_ids: list[int] | None = None,
                visibility: str = "ALL", limit: int = 100, cursor: str = ""):
    """Остатки по FBS и FBO: present (есть), reserved (в резерве). Пагинация через cursor."""
    f = _ids(offer_ids, product_ids)
    f["visibility"] = visibility
    return post("/v4/product/info/stocks", {"filter": f, "limit": min(limit, 1000), "cursor": cursor})


@mcp.tool()
def ozon_prices(offer_ids: list[str] | None = None, product_ids: list[int] | None = None,
                visibility: str = "ALL", limit: int = 100, cursor: str = ""):
    """Цены, скидки, комиссии и индекс цен по товарам. Пагинация через cursor."""
    f = _ids(offer_ids, product_ids)
    f["visibility"] = visibility
    return post("/v5/product/info/prices", {"filter": f, "limit": min(limit, 1000), "cursor": cursor})


@mcp.tool()
def ozon_fbs_postings(since: str | None = None, to: str | None = None, statuses: list[str] | None = None,
                      limit: int = 50, cursor: str = ""):
    """Отправления FBS (со своего склада). since/to: YYYY-MM-DD или ISO, по умолчанию 7 дней.
    statuses: awaiting_packaging, awaiting_deliver, delivering, delivered, cancelled и др.
    Пагинация через cursor, пока has_next=true."""
    f = {"since": _iso(since, 7), "to": _iso(to, 0)}
    if statuses:
        f["statuses"] = statuses
    return post("/v4/posting/fbs/list", {"filter": f, "limit": min(limit, 100), "cursor": cursor,
                                         "sort_dir": "DESC", "with": {"analytics_data": True, "financial_data": True}})


@mcp.tool()
def ozon_fbo_postings(since: str | None = None, to: str | None = None, statuses: list[str] | None = None,
                      limit: int = 50, cursor: str = ""):
    """Отправления FBO (со склада Ozon). since/to: YYYY-MM-DD или ISO, по умолчанию 7 дней."""
    f = {"since": _iso(since, 7), "to": _iso(to, 0)}
    if statuses:
        f["statuses"] = statuses
    return post("/v3/posting/fbo/list", {"filter": f, "limit": min(limit, 100), "cursor": cursor,
                                         "sort_dir": "DESC", "with": {"analytics_data": True, "financial_data": True}})


@mcp.tool()
def ozon_analytics(date_from: str | None = None, date_to: str | None = None,
                   metrics: list[str] | None = None, dimension: list[str] | None = None, limit: int = 100):
    """Аналитика продаж за период (не глубже 3 месяцев). Лимит Ozon: раз в минуту, 50 раз в день.
    metrics (до 14): revenue, ordered_units, delivered_units, returns, cancellations, hits_view,
    hits_tocart, session_view, conv_tocart, adv_sum_all, position_category, postings.
    dimension: day, week, month, sku, spu, category1, brand."""
    to = date_to or str(date.today())
    return post("/v1/analytics/data", {
        "date_from": date_from or str(date.fromisoformat(to) - timedelta(days=29)), "date_to": to,
        "metrics": metrics or ["revenue", "ordered_units", "hits_view", "conv_tocart"],
        "dimension": dimension or ["day"], "limit": min(limit, 1000), "offset": 0})


@mcp.tool()
def ozon_accruals_by_day(day: str, last_id: str = ""):
    """Начисления и удержания Ozon за один день YYYY-MM-DD (выручка, комиссии, логистика).
    Пагинация: last_id из прошлого ответа, живёт 15 минут."""
    return post("/v1/finance/accrual/by-day", {"date": day, "last_id": last_id})


def main():
    mcp.run()


if __name__ == "__main__":
    main()
