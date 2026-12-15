"""Компактный вывод: экономия токенов без потери смысла."""
import json
import os

MAX_CHARS = int(os.environ.get("RU_MCP_MAX_CHARS", "60000"))


def prune(data):
    """Убирает null, пустые строки, пустые списки и словари — в ответах маркетплейсов их до половины."""
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            v = prune(v)
            if v is None or v == "" or v == [] or v == {}:
                continue
            out[k] = v
        return out
    if isinstance(data, list):
        return [prune(x) for x in data]
    return data


def cap_lists(data, limit: int):
    """Обрезает длинные списки до limit элементов и оставляет пометку, сколько было всего."""
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            if isinstance(v, list) and len(v) > limit:
                out[k] = [cap_lists(x, limit) for x in v[:limit]]
                out[f"_{k}_total"] = len(v)
            else:
                out[k] = cap_lists(v, limit)
        return out
    if isinstance(data, list):
        if len(data) > limit:
            return {"items": [cap_lists(x, limit) for x in data[:limit]], "_total": len(data),
                    "_note": f"показаны первые {limit} из {len(data)}"}
        return [cap_lists(x, limit) for x in data]
    return data


def fit(data, max_chars: int = MAX_CHARS):
    """Если ответ всё ещё огромный — уменьшаем списки, пока не влезет."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str)
    limit = 200
    while len(text) > max_chars and limit > 3:
        limit //= 2
        data = cap_lists(data, limit)
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str)
    if len(text) > max_chars:
        return {"_truncated": True, "_note": "Ответ слишком большой — сузьте запрос (фильтр, limit, даты).",
                "preview": text[:max_chars]}
    return data
