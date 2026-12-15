import pytest
from mcp.server.mcpserver.exceptions import ToolError

from ru_mcp.core import catalog, output, privacy


def test_privacy_masks_personal_data(monkeypatch):
    monkeypatch.delenv("RU_MCP_PRIVACY", raising=False)
    data = {
        "posting": {"addressee": {"name": "Иванов Иван Петрович", "phone": "+7 (912) 345-67-89"},
                    "customer": {"name": "Пётр Сидоров", "email": "petr@mail.ru",
                                 "address": {"city": "Казань", "address_tail": "ул. Ленина, 5, кв 12"}}},
        "products": [{"name": "Чехол для iPhone 15", "offer_id": "A-1"}],
        "messages": [{"text": "Позвоните мне 8 912 345 67 89 или пишите petr@mail.ru"}],
        "api_key": "secret-value-123456",
        "ФИО": "Смирнова Анна Олеговна", "Телефон": "+79991234567",
        "profile": {"phones": ["79001112233", "79004445566"]},
    }
    out = privacy.scrub(data)
    flat = str(out)
    for leaked in ("Иванов", "345-67-89", "Сидоров", "petr@mail.ru", "Ленина", "secret-value", "Смирнова", "1234567",
                   "1112233", "4445566"):
        assert leaked not in flat, leaked
    assert out["products"][0]["name"] == "Чехол для iPhone 15"  # название товара — не персональные данные
    assert out["posting"]["customer"]["address"]["city"] == "Казань"
    # Одинаковый телефон в разных местах получает одинаковую метку — модель может сопоставлять
    tag_a = out["posting"]["addressee"]["phone"].split("#")[1]
    assert tag_a in out["messages"][0]["text"]


def test_privacy_off(monkeypatch):
    monkeypatch.setenv("RU_MCP_PRIVACY", "off")
    assert privacy.scrub({"phone": "+79991234567"}) == {"phone": "+79991234567"}


def test_output_prune_and_cap():
    data = {"a": None, "b": "", "c": [], "d": {"e": None}, "items": list(range(120)), "ok": 0}
    out = output.cap_lists(output.prune(data), 50)
    assert "a" not in out and "b" not in out and "c" not in out and "d" not in out
    assert out["ok"] == 0 and len(out["items"]) == 50 and out["_items_total"] == 120


def test_output_fit_huge():
    out = output.fit({"rows": [{"x": "y" * 500} for _ in range(1000)]}, max_chars=20000)
    assert len(str(out)) < 25000


@pytest.mark.parametrize("value", ["../v1/roles", "a/b", "x?y=1", "id#frag", "..", "a b", ""])
def test_path_injection_rejected(value):
    op = {"host": "https://api.example", "path": "/v1/chats/{chat_id}/messages"}
    with pytest.raises(ToolError):
        catalog.build_url(op, {"chat_id": value})


def test_path_ok():
    op = {"host": "https://api.example", "path": "/v1/chats/{chat_id}/messages"}
    assert catalog.build_url(op, {"chat_id": "u2i-AbC_12~3"}) == "https://api.example/v1/chats/u2i-AbC_12~3/messages"
    with pytest.raises(ToolError, match="chat_id"):
        catalog.build_url(op, {})


@pytest.mark.parametrize("name,query,expect", [
    ("wb", "остатки на складах", "stocks"),
    ("wb", "ответить на отзыв", "feedbacks"),
    ("wb", "продажи", "sales"),
    ("ozon", "остатки", "stocks"),
    ("ozon", "список отправлений FBS", "/posting/fbs/list"),
    ("ozon", "начисления за день", "accrual"),
    ("avito", "чаты", "chats"),
])
def test_search(name, query, expect):
    found = catalog.search(name, query, limit=10)
    assert any(expect in f["path"] for f in found), [f["path"] for f in found]


def test_get_by_path():
    assert catalog.get("ozon", "POST /v3/product/list")["path"] == "/v3/product/list"
    with pytest.raises(ToolError):
        catalog.get("ozon", "no_such_method")


def test_card_vs_guid():
    assert "4276" not in privacy.scrub_text("карта 4276 3800 1234 5679")  # проходит Луна
    g = "Склад_Key eq guid'00000000-0000-0000-0000-000000000001'"
    assert privacy.scrub_text(g) == g
    assert privacy.scrub_text("заказ 1234567812345678") == "заказ 1234567812345678"  # не карта по Луну
