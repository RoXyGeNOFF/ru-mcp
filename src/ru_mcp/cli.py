"""Точка входа: `ru-mcp <сервис> [сервис...]` запускает MCP-сервер (stdio), `ru-mcp doctor` — проверку.

    ru-mcp wb                 # Wildberries
    ru-mcp ozon avito         # несколько сервисов в одном сервере
    ru-mcp direct metrika wordstat   # реклама: Директ + Метрика + Wordstat
    ru-mcp all                # всё, для чего заданы ключи
    ru-mcp doctor             # проверить ключи и связь, ничего не меняя
"""
import importlib
import logging
import os
import sys

from mcp.server import MCPServer

SERVICES = {
    "wb": ("wb", "WB_TOKEN", "Wildberries"),
    "ozon": ("ozon", "OZON_API_KEY", "Ozon"),
    "avito": ("avito", "AVITO_CLIENT_ID", "Авито"),
    "direct": ("direct", "YANDEX_DIRECT_TOKEN", "Яндекс.Директ"),
    "1c": ("onec", "ONEC_ODATA_URL", "1С"),
    "metrika": ("metrika", "YANDEX_METRIKA_TOKEN", "Яндекс Метрика"),
    "wordstat": ("wordstat", "YANDEX_SEARCH_API_KEY", "Wordstat"),
}
ALIASES = {"wildberries": "wb", "yandex-direct": "direct", "onec": "1c", "1с": "1c", "метрика": "metrika",
           "yandex-metrika": "metrika", "вордстат": "wordstat"}
CHECKS = {"wb": "wb_check", "ozon": "ozon_check", "avito": "avito_check", "direct": "direct_check", "1c": "onec_check",
          "metrika": "metrika_counters", "wordstat": None}


def _resolve(names):
    if not names or names == ["all"]:
        found = [k for k, (_, env, _) in SERVICES.items() if os.environ.get(env)]
        return found or list(SERVICES)
    out = []
    for n in names:
        n = ALIASES.get(n.lower(), n.lower())
        if n not in SERVICES:
            sys.exit(f"Неизвестный сервис {n!r}. Есть: {', '.join(SERVICES)}, all, doctor")
        out.append(n)
    return out


def build(names):
    logging.getLogger("httpx").setLevel(logging.WARNING)  # иначе каждый запрос с id аккаунта летит в stderr
    mcp = MCPServer("ru-mcp" if len(names) > 1 else f"ru-mcp-{names[0]}")
    for n in names:
        importlib.import_module(f"ru_mcp.services.{SERVICES[n][0]}").setup(mcp)
    from .prompts import register
    register(mcp, set(names))
    return mcp


def doctor(names):
    import asyncio
    import json

    configured = [n for n in _resolve(names) if os.environ.get(SERVICES[n][1])]
    if not configured:
        print("Ключи не заданы ни для одного сервиса. Переменные: " +
              ", ".join(f"{SERVICES[k][1]} ({SERVICES[k][2]})" for k in SERVICES))
        return 1
    mcp = build(configured)
    bad = 0
    for n in configured:
        if not CHECKS.get(n):
            print(f"➖ {SERVICES[n][2]}: ключ задан; проверка без платного запроса недоступна")
            continue
        try:
            res = asyncio.run(mcp.call_tool(CHECKS[n], {}))
            content = getattr(res, "content", res if isinstance(res, list) else [])
            text = "".join(getattr(c, "text", "") for c in content) or str(res)
            if getattr(res, "isError", False) or getattr(res, "is_error", False):
                raise RuntimeError(text)
            try:
                data = json.loads(text)
                brief = ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)[:60]}" for k, v in data.items())
            except ValueError:
                brief = text
            print(f"✅ {SERVICES[n][2]}: {brief[:400]}")
        except Exception as e:  # noqa: BLE001 — doctor показывает любую ошибку как есть
            bad += 1
            print(f"❌ {SERVICES[n][2]}: {str(e)[:400]}")
    return 1 if bad else 0


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    if args and args[0] == "doctor":
        sys.exit(doctor(args[1:]))
    build(_resolve(args)).run()


def _single(name):
    return lambda: main([name])


wb = _single("wb")
ozon = _single("ozon")
avito = _single("avito")
direct = _single("direct")
onec = _single("1c")
metrika = _single("metrika")
wordstat = _single("wordstat")
