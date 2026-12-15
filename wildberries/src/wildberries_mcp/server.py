"""MCP-сервер для Wildberries (seller API).

Переменные окружения:
  WB_TOKEN — токен из кабинета продавца: Настройки → Доступ к API. Нужные категории:
             Контент, Статистика, Аналитика, Цены и скидки, Маркетплейс, Вопросы и отзывы.
  WB_ALLOW_WRITE=1 — включить ответы на отзывы.
Цены, остатки и карточки сервер не меняет.
"""
import os
import time
from datetime import date, timedelta

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

mcp = MCPServer("wildberries")
http = httpx.Client(timeout=60)

CONTENT = "https://content-api.wildberries.ru"
STATS = "https://statistics-api.wildberries.ru"
ANALYTICS = "https://seller-analytics-api.wildberries.ru"
PRICES = "https://discounts-prices-api.wildberries.ru"
MARKET = "https://marketplace-api.wildberries.ru"
FEEDBACKS = "https://feedbacks-api.wildberries.ru"


def req(method: str, url: str, retry: bool = True, **kw):
    h = {"Authorization": os.environ["WB_TOKEN"]}
    for attempt in range(4):
        r = http.request(method, url, headers=h, **kw)
        if r.status_code == 429 or (r.status_code >= 500 and retry):
            # Лимиты WB жёсткие (статистика — 1 запрос в минуту): ждём, сколько просит сервер.
            time.sleep(min(float(r.headers.get("X-Ratelimit-Retry", 10 * (attempt + 1))), 65))
            continue
        break
    if r.status_code == 204:
        return []
    if r.status_code >= 400:
        raise ToolError(f"WB {r.status_code} {method} {url}: {r.text[:500]}")
    return r.json() if r.content else {}


def _rows(data, limit):
    return {"total_rows": len(data), "rows": data[:limit]} if isinstance(data, list) else data


def _since(d, days):
    return d or str(date.today() - timedelta(days=days))


@mcp.tool()
def wb_cards(limit: int = 100, text_search: str = "", updated_at: str = "", nm_id: int = 0):
    """Карточки товаров: nmID, артикул продавца, бренд, предмет, размеры (chrtID, штрихкоды), фото.
    Пагинация: передайте updated_at и nm_id из cursor прошлого ответа. limit до 100."""
    cursor = {"limit": min(limit, 100)}
    if updated_at:
        cursor |= {"updatedAt": updated_at, "nmID": nm_id}
    f = {"withPhoto": -1}
    if text_search:
        f["textSearch"] = text_search
    return req("POST", f"{CONTENT}/content/v2/get/cards/list", json={"settings": {"cursor": cursor, "filter": f}})


@mcp.tool()
def wb_orders(date_from: str | None = None, by_order_date: bool = False, limit: int = 300):
    """Заказы (обновляются раз в 30 минут, хранятся 90 дней). date_from YYYY-MM-DD, по умолчанию 7 дней.
    by_order_date=true — только заказы за день date_from; иначе — изменённые после date_from.
    Лимит WB: 1 запрос в минуту."""
    return _rows(req("GET", f"{STATS}/api/v1/supplier/orders",
                     params={"dateFrom": _since(date_from, 7), "flag": int(by_order_date)}), limit)


@mcp.tool()
def wb_sales(date_from: str | None = None, by_sale_date: bool = False, limit: int = 300):
    """Продажи и возвраты (saleID с S — продажа, с R — возврат). Параметры как у wb_orders."""
    return _rows(req("GET", f"{STATS}/api/v1/supplier/sales",
                     params={"dateFrom": _since(date_from, 7), "flag": int(by_sale_date)}), limit)


@mcp.tool()
def wb_stocks(nm_ids: list[int] | None = None, seller_warehouses: bool = False, limit: int = 1000,
              offset: int = 0):
    """Остатки. По умолчанию — на складах WB; seller_warehouses=true — на своих складах (FBS).
    Данные обновляются раз в 30 минут. Нужен токен с категорией «Аналитика»."""
    kind = "seller-warehouses" if seller_warehouses else "wb-warehouses"
    body = {"nmIds": nm_ids} if nm_ids else {}
    if not seller_warehouses:
        body |= {"limit": limit, "offset": offset}
    return _rows(req("POST", f"{ANALYTICS}/api/analytics/v1/stocks-report/{kind}", json=body), limit)


@mcp.tool()
def wb_prices(limit: int = 100, offset: int = 0, nm_id: int | None = None):
    """Цены и скидки товаров. nm_id — один товар; иначе листайте через offset."""
    params = {"limit": min(limit, 1000), "offset": offset}
    if nm_id:
        params["filterNmID"] = nm_id
    return req("GET", f"{PRICES}/api/v2/list/goods/filter", params=params)


@mcp.tool()
def wb_new_fbs_orders():
    """Новые сборочные задания FBS, которые ждут сборки."""
    return req("GET", f"{MARKET}/api/v3/orders/new")


@mcp.tool()
def wb_feedbacks(is_answered: bool = False, take: int = 50, skip: int = 0, nm_id: int | None = None):
    """Отзывы покупателей. is_answered=false — без ответа. take до 5000."""
    params = {"isAnswered": str(is_answered).lower(), "take": take, "skip": skip, "order": "dateDesc"}
    if nm_id:
        params["nmId"] = nm_id
    return req("GET", f"{FEEDBACKS}/api/v1/feedbacks", params=params)


@mcp.tool()
def wb_questions(is_answered: bool = False, take: int = 50, skip: int = 0):
    """Вопросы покупателей о товарах. is_answered=false — без ответа."""
    return req("GET", f"{FEEDBACKS}/api/v1/questions",
               params={"isAnswered": str(is_answered).lower(), "take": take, "skip": skip, "order": "dateDesc"})


if os.environ.get("WB_ALLOW_WRITE") == "1":
    @mcp.tool()
    def wb_answer_feedback(feedback_id: str, text: str):
        """Ответить на отзыв покупателя (текст публикуется на витрине)."""
        return req("POST", f"{FEEDBACKS}/api/v1/feedbacks/answer", retry=False,
                   json={"id": feedback_id, "text": text}) or {"ok": True}


def main():
    mcp.run()


if __name__ == "__main__":
    main()
