import json
import re
from importlib import resources

import pytest

from ru_mcp.core import safety
from ru_mcp.services.direct import level as direct_level

CATALOGS = ["wb", "ozon", "ozon_perf", "avito"]


def ops(name):
    return json.loads(resources.files("ru_mcp.catalogs").joinpath(f"{name}.json").read_text("utf-8"))["operations"]


# Методы, которые обязаны быть «деньгами»: ошибка здесь = модель может поменять цену или потратить бюджет
MUST_BE_MONEY = {
    "wb": ["/api/v2/upload/task", "/api/v2/upload/task/size", "/api/v2/upload/task/club-discount",
           "/adv/v1/budget/deposit", "/api/advert/v1/bids", "/api/v1/calendar/promotions/upload",
           "/api/advert/v0/daily-limits", "/adv/v0/start"],
    "ozon": ["/v1/product/import/prices", "/v1/product/update/discount", "/v1/actions/products/activate",
             "/v1/pricing-strategy/create", "/v1/seller-actions/create/discount", "/v1/seller-actions/change-activity",
             "/v3/product/import", "/v1/product/import-by-sku"],
    "ozon_perf": ["/api/client/campaign/{campaignId}/activate", "/api/client/campaign/search_promo/v2/bids/set",
                  "/api/client/search_promo/product/enable", "/api/client/campaign/all_sku_promo/activate",
                  "/api/client/campaign/all_sku_promo/set_bid"],
    "avito": ["/core/v1/items/{item_id}/update_price", "/core/v2/items/{itemId}/vas/",
              "/promotion/v1/items/services/bbip/orders/create"],
}
MUST_BE_READ = {
    "wb": ["/api/v1/supplier/sales", "/content/v2/get/cards/list", "/api/v2/list/goods/filter",
           "/api/analytics/v1/stocks-report/wb-warehouses"],
    "ozon": ["/v3/product/list", "/v3/product/info/list", "/v4/product/info/stocks", "/v5/product/info/prices",
             "/v4/posting/fbs/list", "/v1/finance/accrual/by-day", "/v1/analytics/data", "/v1/review/list"],
    "avito": ["/core/v1/items", "/stats/v1/accounts/{user_id}/items", "/messenger/v2/accounts/{user_id}/chats"],
}


@pytest.mark.parametrize("name", CATALOGS)
def test_catalog_integrity(name):
    items = ops(name)
    assert len(items) > 40
    ids = [o["id"] for o in items]
    assert len(ids) == len(set(ids)), "id методов должны быть уникальны"
    for o in items:
        assert o["level"] in safety.LEVELS
        assert o["host"].startswith("https://"), o
        if o["method"] == "DELETE":
            assert o["level"] in ("destructive", "money"), o["path"]


@pytest.mark.parametrize("name,paths", MUST_BE_MONEY.items())
def test_money_methods(name, paths):
    by_path = {o["path"]: o["level"] for o in ops(name)}
    for p in paths:
        assert by_path.get(p) == "money", f"{name} {p}: {by_path.get(p)}"


@pytest.mark.parametrize("name,paths", MUST_BE_READ.items())
def test_read_methods(name, paths):
    levels = {o["path"]: o["level"] for o in ops(name)}
    for p in paths:
        assert levels.get(p) == "read", f"{name} {p}: {levels.get(p)}"


def test_get_that_deletes_is_not_read():
    levels = {o["path"]: o["level"] for o in ops("wb") if o["method"] == "GET"}
    assert levels["/adv/v0/delete"] == "destructive"
    assert levels["/api/v1/feedbacks/archive"] == "read"  # «архив отзывов» — это список, не действие


MUTATING_SUMMARY = re.compile(r"^(удал|отмен|создат|обнов|изменит|установ|добав|delete|cancel|create|update|set )", re.I)


@pytest.mark.parametrize("name", CATALOGS)
def test_no_mutation_marked_read(name):
    """Метод с глаголом изменения в описании не может оказаться «чтением» (кроме отчётов)."""
    bad = [o["path"] for o in ops(name) if o["level"] == "read" and MUTATING_SUMMARY.match(o.get("summary", ""))
           and not re.search(r"report|отч[её]т|statistic", o["path"] + o["summary"], re.I)]
    assert not bad, bad


def test_check_gates(monkeypatch):
    for k in ("WB_ALLOW_WRITE", "WB_ALLOW_MONEY"):
        monkeypatch.delenv(k, raising=False)
    safety.check("wb", "read", False)
    with pytest.raises(safety.Blocked, match="ALLOW_WRITE"):
        safety.check("wb", "write", True)
    monkeypatch.setenv("WB_ALLOW_WRITE", "1")
    with pytest.raises(safety.Blocked, match="confirm"):
        safety.check("wb", "write", False)
    safety.check("wb", "write", True)
    with pytest.raises(safety.Blocked, match="ALLOW_MONEY"):
        safety.check("wb", "money", True)  # разрешение записи не открывает деньги
    monkeypatch.setenv("WB_ALLOW_MONEY", "1")
    with pytest.raises(safety.Blocked, match="confirm"):
        safety.check("wb", "money", False)
    safety.check("wb", "money", True)
    monkeypatch.delenv("WB_ALLOW_WRITE")
    with pytest.raises(safety.Blocked, match="ALLOW_WRITE"):
        safety.check("wb", "money", True)  # деньги без разрешения на запись не проходят


@pytest.mark.parametrize("service,method,expected", [
    ("campaigns", "get", "read"), ("reports", "get", "read"), ("campaigns", "suspend", "write"),
    ("campaigns", "resume", "money"), ("campaigns", "update", "money"), ("keywordbids", "set", "money"),
    ("bidmodifiers", "add", "money"), ("ads", "moderate", "money"), ("ads", "add", "write"),
    ("keywords", "delete", "destructive"), ("campaigns", "archive", "destructive"),
    ("changes", "checkCampaigns", "read"), ("keywordsresearch", "deduplicate", "read"),
])
def test_direct_levels(service, method, expected):
    assert direct_level(service, method) == expected


@pytest.mark.parametrize("service,method,params", [
    ("keywords", "add", {"Keywords": [{"Keyword": "дом", "AdGroupId": 1, "Bid": 30000000}]}),
    ("keywords", "update", {"Keywords": [{"Id": 1, "ContextBid": 1}]}),
    ("audiencetargets", "add", {"AudienceTargets": [{"AdGroupId": 1, "ContextBid": 5}]}),
    ("adgroups", "update", {"AdGroups": [{"Id": 1, "BiddingStrategy": {}}]}),
])
def test_direct_bids_in_params_are_money(service, method, params):
    assert direct_level(service, method, params) == "money"
    assert direct_level("keywords", "add", {"Keywords": [{"Keyword": "дом", "AdGroupId": 1}]}) == "write"
