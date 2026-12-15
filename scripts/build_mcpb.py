"""Собирает расширения Claude Desktop (.mcpb, установка в один клик) — по одному на сервис.

    uv run python scripts/build_mcpb.py      # → dist/mcpb/ru-mcp-<сервис>.mcpb

Тип сервера uv (манифест 0.4): зависимости ставит сам Claude Desktop по pyproject.toml, бандл ~300 КБ.
Ключи пользователь вводит в окне установки (поля sensitive хранятся в связке ключей ОС).
"""
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "mcpb"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def s(title, desc, required=True, sensitive=True):
    return {"type": "string", "title": title, "description": desc, "required": required, "sensitive": sensitive}


def flag(title, desc):
    return {"type": "boolean", "title": title, "description": desc, "required": False, "default": False}


def perms(prefix, money=True):
    out = {"allow_write": flag("Разрешить запись",
                               "Ответы, статусы, карточки. Каждое действие агент всё равно подтверждает у вас.")}
    if money:
        out["allow_money"] = flag("Разрешить деньги", "Цены, ставки, бюджеты, акции, реклама. Работает только вместе "
                                                      "с записью. Оставьте выключенным, если не уверены.")
    env = {f"{prefix}_ALLOW_WRITE": "${user_config.allow_write}"}
    if money:
        env[f"{prefix}_ALLOW_MONEY"] = "${user_config.allow_money}"
    return out, env


BUNDLES = {
    "wb": ("Wildberries", "309 методов API продавца WB: продажи и выкуп, остатки, карточки, отзывы, реклама.",
           {"wb_token": (s("Токен WB", "Кабинет продавца → Настройки → Доступ к API"), "WB_TOKEN")}, "WB"),
    "ozon": ("Ozon", "500 методов Seller API и 48 Performance API: товары, остатки, отправления, финансы, реклама.",
             {"client_id": (s("Client-Id", "Кабинет → Настройки → Seller API", sensitive=False), "OZON_CLIENT_ID"),
              "api_key": (s("API-ключ", "Кабинет → Настройки → Seller API"), "OZON_API_KEY"),
              "perf_id": (s("Performance client_id", "Для рекламы, необязательно", False, False), "OZON_PERF_CLIENT_ID"),
              "perf_secret": (s("Performance client_secret", "Для рекламы, необязательно", False), "OZON_PERF_CLIENT_SECRET")},
             "OZON"),
    "avito": ("Авито", "Объявления, статистика, расходы и цена контакта, мессенджер, заказы, отзывы.",
              {"client_id": (s("Client ID", "avito.ru/professionals/api", sensitive=False), "AVITO_CLIENT_ID"),
               "client_secret": (s("Client Secret", "avito.ru/professionals/api"), "AVITO_CLIENT_SECRET")}, "AVITO"),
    "direct": ("Яндекс.Директ", "Все сервисы API Директа, отчёты с CPC/CPA, аудит кампаний.",
               {"token": (s("OAuth-токен", "Токен с доступом к API Директа"), "YANDEX_DIRECT_TOKEN"),
                "login": (s("Логин клиента", "Для агентств и представителей, необязательно", False, False),
                          "YANDEX_DIRECT_CLIENT_LOGIN")}, "YANDEX_DIRECT"),
    "1c": ("1С:Предприятие", "Любая конфигурация 1С через OData: справочники, документы, остатки и обороты регистров.",
           {"url": (s("Адрес OData", "http://сервер/база/odata/standard.odata", sensitive=False), "ONEC_ODATA_URL"),
            "user": (s("Пользователь 1С", "С правами на нужные объекты", sensitive=False), "ONEC_USER"),
            "password": (s("Пароль", "Пароль пользователя 1С"), "ONEC_PASSWORD")}, "ONEC"),
    "metrika": ("Яндекс Метрика", "Счётчики, цели, отчёты, сводка по источникам и кампаниям Директа. Только чтение.",
                {"token": (s("OAuth-токен", "Токен с правом metrika:read"), "YANDEX_METRIKA_TOKEN")}, None),
    "wordstat": ("Wordstat", "Частотность, похожие запросы, сезонность и регионы спроса (Search API Yandex Cloud).",
                 {"key": (s("API-ключ", "Сервисный аккаунт Yandex Cloud с ролью search-api.webSearch.user"),
                          "YANDEX_SEARCH_API_KEY"),
                  "folder": (s("ID каталога", "Если ключ не сервисного аккаунта, необязательно", False, False),
                             "YANDEX_CLOUD_FOLDER_ID")}, None),
}


def build(svc):
    title, desc, fields, prefix = BUNDLES[svc]
    tmp = OUT / f"_{svc}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    shutil.copytree(ROOT / "src", tmp / "src", ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy(ROOT / f, tmp / f)
    (tmp / "server.py").write_text(f"from ru_mcp.cli import main\n\nmain([{svc!r}])\n")
    (tmp / ".mcpbignore").write_text(".venv/\n__pycache__/\n*.pyc\n")
    user_config = {k: v[0] for k, v in fields.items()}
    env = {v[1]: "${user_config.%s}" % k for k, v in fields.items()}
    if prefix:
        p_cfg, p_env = perms(prefix, money=svc != "1c")
        user_config |= p_cfg
        env |= p_env
    manifest = {
        "manifest_version": "0.4",
        "name": f"ru-mcp-{svc}",
        "display_name": f"{title} — ru-mcp",
        "version": VERSION,
        "description": desc,
        "long_description": "Только чтение по умолчанию; запись и деньги включаются отдельно и подтверждаются. "
                            "Персональные данные покупателей маскируются до передачи в модель.",
        "author": {"name": "Denis Nekrasov", "url": "https://denisnekrasov.dev"},
        "repository": {"type": "git", "url": "https://github.com/RoXyGeNOFF/ru-mcp"},
        "homepage": "https://github.com/RoXyGeNOFF/ru-mcp",
        "license": "MIT",
        "keywords": ["russia", svc, "marketplace", "ads", "1c"],
        "server": {"type": "uv", "entry_point": "server.py",
                   "mcp_config": {"command": "uv", "args": ["run", "--directory", "${__dirname}", "server.py"],
                                  "env": env}},
        "user_config": user_config,
        "compatibility": {"platforms": ["darwin", "win32", "linux"], "runtimes": {"python": ">=3.10"}},
    }
    (tmp / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    dst = OUT / f"ru-mcp-{svc}.mcpb"
    subprocess.run(["npx", "-y", "@anthropic-ai/mcpb", "pack", str(tmp), str(dst)], check=True,
                   stdout=subprocess.DEVNULL)
    shutil.rmtree(tmp)
    print(f"{dst.relative_to(ROOT)} ({dst.stat().st_size // 1024} КБ)")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for svc in sys.argv[1:] or BUNDLES:
        build(svc)
