"""Каталог методов API: поиск по-русски и по-английски, описание, сборка запроса."""
import json
import re
from functools import lru_cache
from importlib import resources
from urllib.parse import quote

from mcp.server.mcpserver.exceptions import ToolError

PATH_VALUE = re.compile(r"[A-Za-z0-9_~:.@=+\-]{1,200}")


@lru_cache(maxsize=None)
def load(name: str) -> dict:
    data = json.loads(resources.files("ru_mcp.catalogs").joinpath(f"{name}.json").read_text("utf-8"))
    ops = data["operations"]
    return {"ops": ops, "by_id": {o["id"]: o for o in ops}, "by_path": {(o["method"], o["path"]): o for o in ops}}


def _stem(word: str) -> str:
    # Грубая основа для русского и английского: «остатки/остатков» и «stocks/stock» совпадут
    w = word.lower()
    return w[:5] if len(w) > 5 else w


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^0-9a-zа-яё]+", text.lower()) if len(w) > 1]


# Синонимы: продавцы спрашивают по-своему, а в документации пишут иначе
SYNONYMS = {
    "остат": "stock остаток склад", "склад": "warehouse stock", "заказ": "order posting отправление",
    "отпра": "posting order", "продаж": "sales продажи реализация", "возвр": "return возврат",
    "отзыв": "feedback review отзыв", "вопро": "question", "цена": "price цены", "цены": "price",
    "скидк": "discount", "карто": "card товар product", "товар": "product card nm item",
    "рекла": "advert campaign реклама продвижение", "ставк": "bid", "финан": "finance отчёт accrual transaction",
    "отчёт": "report", "отчет": "report", "чат": "chat messenger", "сообщ": "message chat", "аналит": "analytics",
    "постав": "supply supplies поставка", "акци": "action promotion акция", "бюдже": "budget",
    "этике": "label sticker", "рейти": "rating", "катег": "category subject", "харак": "characteristic attribute",
}


def search(name: str, query: str, limit: int = 15, include_deprecated: bool = False) -> list[dict]:
    cat = load(name)
    q = _words(query)
    if not q:
        raise ToolError("Пустой запрос. Опишите задачу словами: «остатки на складах», «ответить на отзыв».")
    terms = set()
    for w in q:
        terms.add(_stem(w))
        for key, syn in SYNONYMS.items():
            if w.startswith(key[:4]):
                terms.update(_stem(s) for s in syn.split())
    scored = []
    for o in cat["ops"]:
        if o.get("deprecated") and not include_deprecated:
            continue
        head = " ".join([o["id"], o["path"], o.get("summary", ""), o.get("section", "")])
        head_stems = {_stem(w) for w in _words(head)}
        body_stems = {_stem(w) for w in _words(o.get("description", "")[:300])}
        score = 3 * len(terms & head_stems) + len(terms & body_stems)
        if query.strip().lower() in head.lower():
            score += 10
        if score:
            scored.append((score, o))
    scored.sort(key=lambda x: (-x[0], x[1]["level"] != "read", len(x[1]["path"])))
    return [brief(o) for _, o in scored[:limit]]


def brief(o: dict) -> dict:
    return {k: v for k, v in {"id": o["id"], "method": o["method"], "path": o["path"], "level": o["level"],
                              "summary": o.get("summary"), "section": o.get("section"),
                              "deprecated": o.get("deprecated")}.items() if v}


def get(name: str, op_id: str) -> dict:
    cat = load(name)
    o = cat["by_id"].get(op_id)
    if o is None:
        # Разрешаем указывать путь вместо id: «POST /v3/product/list» или «/v3/product/list»
        m = re.fullmatch(r"\s*(GET|POST|PUT|PATCH|DELETE)?\s*(/\S+)\s*", op_id, re.I)
        if m:
            path = m.group(2)
            cands = [x for (meth, p), x in cat["by_path"].items()
                     if p == path and (not m.group(1) or meth == m.group(1).upper())]
            if len(cands) == 1:
                return cands[0]
        raise ToolError(f"Метод «{op_id}» не найден в каталоге. Найдите его через поиск (*_search).")
    return o


def build_url(o: dict, path_params: dict | None) -> str:
    """Подставляет параметры пути. Значения проверяются: без / ? # и обхода каталогов —
    иначе модель, прочитавшая враждебный текст (отзыв, чат), могла бы увести запрос на другой метод."""
    path_params = path_params or {}
    path = o["path"]
    for name in re.findall(r"\{(\w+)\}", path):
        if name not in path_params:
            raise ToolError(f"Нужен параметр пути «{name}» (path_params).")
        value = str(path_params[name])
        if not PATH_VALUE.fullmatch(value) or value in (".", "..") or ".." in value:
            raise ToolError(f"Недопустимое значение параметра пути «{name}».")
        path = path.replace("{" + name + "}", quote(value, safe=""))
    return o["host"].rstrip("/") + path
