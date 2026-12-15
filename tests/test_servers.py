"""Сквозные проверки через MCP: инструменты, блокировки записи и 1С на подменённом транспорте."""
import asyncio
import json

import httpx
import pytest

from ru_mcp.cli import build


def run(mcp, tool, args):
    try:
        res = asyncio.run(mcp.call_tool(tool, args))
    except Exception as e:  # ToolError в разных версиях SDK приходит исключением или результатом
        return {"error": str(e)}
    text = json.dumps(res, ensure_ascii=False, default=str)
    return {"text": text}


@pytest.fixture
def clean_env(monkeypatch):
    for k in ("WB_ALLOW_WRITE", "WB_ALLOW_MONEY", "AVITO_ALLOW_WRITE", "AVITO_ALLOW_MONEY",
              "ONEC_ALLOW_WRITE", "YANDEX_DIRECT_ALLOW_WRITE", "YANDEX_DIRECT_ALLOW_MONEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("WB_TOKEN", "test")
    return monkeypatch


def test_all_tools_registered():
    tools = asyncio.run(build(["wb", "ozon", "avito", "direct", "1c"]).list_tools())
    names = {t.name for t in tools}
    for svc in ("wb", "ozon", "avito"):
        assert {f"{svc}_search", f"{svc}_describe", f"{svc}_call", f"{svc}_check"} <= names
    assert {"direct_call", "direct_report", "onec_query", "onec_register"} <= names
    for t in tools:
        assert t.description and len(t.description) > 20, t.name


def test_write_blocked_without_env(clean_env):
    mcp = build(["wb"])
    r = run(mcp, "wb_call", {"operation": "POST /api/v1/feedbacks/answer", "body": {"id": "x", "text": "ок"},
                             "confirm": True})
    assert "ALLOW_WRITE" in str(r)


def test_money_blocked_even_with_write(clean_env):
    clean_env.setenv("WB_ALLOW_WRITE", "1")
    mcp = build(["wb"])
    r = run(mcp, "wb_call", {"operation": "POST /api/v2/upload/task", "body": {"data": []}, "confirm": True})
    assert "ALLOW_MONEY" in str(r)


def test_direct_money_blocked(clean_env):
    clean_env.setenv("YANDEX_DIRECT_TOKEN", "test")
    clean_env.setenv("YANDEX_DIRECT_ALLOW_WRITE", "1")
    mcp = build(["direct"])
    r = run(mcp, "direct_call", {"service": "keywordbids", "method": "set", "params": {}, "confirm": True})
    assert "ALLOW_MONEY" in str(r)


METADATA = b"""<?xml version="1.0" encoding="utf-8"?>
<edmx:Edmx xmlns:edmx="http://schemas.microsoft.com/ado/2007/06/edmx"><edmx:DataServices>
<Schema xmlns="http://schemas.microsoft.com/ado/2009/11/edm" Namespace="StandardODATA">
<EntityType Name="Catalog_\xd0\x9a\xd0\xbe\xd0\xbd\xd1\x82\xd1\x80\xd0\xb0\xd0\xb3\xd0\xb5\xd0\xbd\xd1\x82\xd1\x8b">
<Property Name="Ref_Key" Type="Edm.Guid"/><Property Name="Description" Type="Edm.String"/></EntityType>
<EntityContainer Name="EnterpriseV8">
<EntitySet Name="Catalog_\xd0\x9a\xd0\xbe\xd0\xbd\xd1\x82\xd1\x80\xd0\xb0\xd0\xb3\xd0\xb5\xd0\xbd\xd1\x82\xd1\x8b" EntityType="StandardODATA.Catalog_X"/>
<EntitySet Name="AccumulationRegister_\xd0\xa2\xd0\xbe\xd0\xb2\xd0\xb0\xd1\x80\xd1\x8b" EntityType="StandardODATA.R"/>
</EntityContainer></Schema></edmx:DataServices></edmx:Edmx>"""


@pytest.fixture
def onec(monkeypatch):
    from ru_mcp.services import onec as mod
    seen = []

    def handler(request: httpx.Request):
        seen.append(str(request.url))
        if request.url.path.endswith("$metadata"):
            return httpx.Response(200, content=METADATA)
        if request.url.path.endswith("$count"):
            return httpx.Response(200, text="42")
        return httpx.Response(200, json={"value": [{"Ref_Key": "1", "Description": "ООО Ромашка",
                                                    "Телефон": "+79991234567"}]})

    mod._clients.clear()
    mod._meta.clear()
    mod._clients[""] = httpx.Client(base_url="http://1c.test/base/odata/standard.odata/",
                                    transport=httpx.MockTransport(handler))
    monkeypatch.delenv("ONEC_ALLOW_WRITE", raising=False)
    yield build(["1c"]), seen
    mod._clients.clear()
    mod._meta.clear()


def test_onec_query_and_privacy(onec):
    mcp, seen = onec
    r = run(mcp, "onec_query", {"entity": "Catalog_Контрагенты", "filter": "DeletionMark eq false"})
    assert "Ромашка" in r["text"] and "1234567" not in r["text"]
    assert run(mcp, "onec_count", {"entity": "Catalog_Контрагенты"})["text"].count("42")


def test_onec_register_url(onec):
    mcp, seen = onec
    run(mcp, "onec_register", {"register": "AccumulationRegister_Товары", "table": "Turnovers",
                               "start": "2026-01-01", "end": "2026-01-31"})
    url = seen[-1]
    assert "/Turnovers(StartPeriod=datetime'2026-01-01T00:00:00',EndPeriod=datetime'2026-01-31T23:59:59')" in \
        httpx.URL(url).path or "Turnovers(StartPeriod" in httpx.URL(url).path


@pytest.mark.parametrize("entity", ["Catalog_Контрагенты/../$metadata", "Catalog_Нет", "../x", "Catalog_Контрагенты?$x"])
def test_onec_rejects_bad_names(onec, entity):
    mcp, seen = onec
    before = len([u for u in seen if "$metadata" not in u])
    r = run(mcp, "onec_query", {"entity": entity})
    assert "Ромашка" not in str(r)
    assert len([u for u in seen if "$metadata" not in u]) == before


def test_onec_write_blocked(onec):
    mcp, _ = onec
    r = run(mcp, "onec_create", {"entity": "Catalog_Контрагенты", "data": {"Description": "x"}, "confirm": True})
    assert "ALLOW_WRITE" in str(r)


def test_prompts_follow_services():
    names = {p.name for p in asyncio.run(build(["avito"]).list_prompts())}
    assert names == {"avito_audit"}
    full = {p.name for p in asyncio.run(build(["wb", "ozon", "avito", "direct", "1c", "metrika", "wordstat"]).list_prompts())}
    assert {"seller_morning_brief", "reviews_triage", "ads_audit", "stock_reconcile", "semantic_core"} <= full
    text = asyncio.run(build(["direct", "metrika"]).get_prompt("ads_audit", {"days": "7"})).messages[0].content.text
    assert "metrika_sources_summary" in text and "согласия" in text


def test_metrika_rejects_injection(monkeypatch):
    monkeypatch.setenv("YANDEX_METRIKA_TOKEN", "x")
    r = run(build(["metrika"]), "metrika_report", {"counter_id": 1, "filters": "a&ids=2"})
    assert "Недопустимые" in str(r)
