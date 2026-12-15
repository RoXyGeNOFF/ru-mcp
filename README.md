# ru-mcp — MCP-серверы для Wildberries, Ozon, Авито, Яндекс.Директа и 1С

[![tests](https://github.com/RoXyGeNOFF/ru-mcp/actions/workflows/tests.yml/badge.svg)](https://github.com/RoXyGeNOFF/ru-mcp/actions/workflows/tests.yml)
[![RoXyGeNOFF/ru-mcp MCP server](https://glama.ai/mcp/servers/RoXyGeNOFF/ru-mcp/badges/score.svg)](https://glama.ai/mcp/servers/RoXyGeNOFF/ru-mcp)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Подключите Claude, Cursor или любого MCP-агента к кабинетам продавца и рекламы. Агент сможет спрашивать
«сколько продали на WB за неделю и что с выкупом», «какие объявления на Авито не дают контактов»,
«сверь остатки 1С с Ozon». Полное API, а не десяток избранных методов. Безопасность по умолчанию и защита
персональных данных покупателей.

| Сервис | Методов API | Готовые инструменты |
|---|---:|---|
| **Wildberries** | 309, из официальной спецификации | сводка продаж с % выкупа, остатки, карточки, отзывы и вопросы, ответ на отзыв |
| **Ozon** Seller + Performance | 500 + 48 (реклама) | товары одним вызовом, остатки, отправления FBS/FBO, аналитика, финансы за период |
| **Авито** | 64 | эффективность объявлений и цена контакта (CPL), чаты, отправка сообщения |
| **Яндекс.Директ** | все сервисы API v5/v501 (28) | кампании, отчёты с итогами, CPC и CPA, любой метод через `direct_call` |
| **1С:Предприятие** | любая конфигурация через OData | запросы, остатки и обороты регистров, срезы, движения документа, несколько баз |

## Чем отличается

- **Всё API в трёх инструментах.** `*_search` находит метод по задаче (по-русски или по-английски),
  `*_describe` показывает параметры, `*_call` вызывает. Сотни методов не раздувают контекст модели:
  на каждый сервис 3 мета-инструмента и 5–7 готовых.
- **Четыре уровня риска у каждого метода:** чтение, запись, удаление/отмена, деньги. Чтение выполняется сразу.
  Для записи человек при подключении должен включить `*_ALLOW_WRITE=1`, а модель — передать `confirm=true`
  после согласия пользователя. Цены, скидки, ставки, бюджеты и продвижение дополнительно закрыты `*_ALLOW_MONEY=1` (вместе с `*_ALLOW_WRITE=1`).
  Разрешения задаются только переменными окружения, модель не может выдать их себе сама.
  Классификацию 900+ методов проверяет тест в CI. Он, например, поймал, что WB удаляет рекламную
  кампанию GET-запросом.
- **Персональные данные покупателей не уходят в модель.** Телефоны, email, ФИО, адреса, паспорта и
  номера карт маскируются до отправки, токены вырезаются. Маска стабильна: один и тот же покупатель
  получает одну метку (`И. П. #a1b2`), поэтому модель может сопоставлять заказы, не видя данных.
  Это важно для 152-ФЗ. Отключается `RU_MCP_PRIVACY=off`.
- **Аналитика считается на сервере.** `wb_sales_report`, `ozon_finance_summary`, `avito_report` и итоги
  `direct_report` сводят тысячи строк в таблицу: модель получает выводы, а не сырой массив.
- **Экономия токенов.** Пустые поля убираются, длинные списки обрезаются с пометкой, сколько было всего.
- **Несколько кабинетов.** `WB_TOKEN__SHOP2=…` → `account="shop2"`. Для 1С — несколько баз.
- **Надёжность.** Повторы при 429/5xx с учётом `Retry-After`. Запись при 5xx не повторяется:
  дубль заказа хуже ошибки. Защита от подстановки пути (prompt-injection из отзывов и чатов не уведёт
  запрос на другой метод). XML 1С разбирается через defusedxml.
- **`ru-mcp doctor`** проверяет ключи и связь со всеми сервисами, ничего не меняя.

## Установка

Нужен [uv](https://docs.astral.sh/uv/). Отдельно ничего ставить не нужно.

**Claude Code:**
```bash
claude mcp add wb -e WB_TOKEN=... -- uvx --from git+https://github.com/RoXyGeNOFF/ru-mcp ru-mcp wb
claude mcp add ozon -e OZON_CLIENT_ID=... -e OZON_API_KEY=... -- uvx --from git+https://github.com/RoXyGeNOFF/ru-mcp ru-mcp ozon
```

**Claude Desktop, Cursor, Windsurf** (`claude_desktop_config.json` / `.cursor/mcp.json`):
```json
{
  "mcpServers": {
    "wb": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/RoXyGeNOFF/ru-mcp", "ru-mcp", "wb"],
      "env": { "WB_TOKEN": "..." }
    }
  }
}
```

Несколько сервисов в одном сервере: `ru-mcp wb ozon avito`. Все, для которых заданы ключи: `ru-mcp all`.
Проверка: `uvx --from git+https://github.com/RoXyGeNOFF/ru-mcp ru-mcp doctor`.

## Ключи

| Сервис | Переменные | Где взять |
|---|---|---|
| Wildberries | `WB_TOKEN` | Кабинет продавца → Настройки → Доступ к API. Отметьте нужные категории; для работы без записи выберите токен «Только чтение» |
| Ozon | `OZON_CLIENT_ID`, `OZON_API_KEY`; для рекламы — `OZON_PERF_CLIENT_ID`, `OZON_PERF_CLIENT_SECRET` | Кабинет → Настройки → Seller API; реклама — кабинет Ozon Performance → API-ключи |
| Авито | `AVITO_CLIENT_ID`, `AVITO_CLIENT_SECRET` | [avito.ru/professionals/api](https://www.avito.ru/professionals/api) |
| Яндекс.Директ | `YANDEX_DIRECT_TOKEN`, при необходимости `YANDEX_DIRECT_CLIENT_LOGIN`, `YANDEX_DIRECT_SANDBOX=1` | OAuth-токен приложения с доступом к API Директа ([инструкция](https://yandex.ru/dev/direct/doc/ru/concepts/register)) |
| 1С | `ONEC_ODATA_URL` (`http://сервер/база/odata/standard.odata`), `ONEC_USER`, `ONEC_PASSWORD`, `ONEC_VERIFY_TLS=0` для самоподписанного сертификата | Публикация базы на веб-сервере + состав объектов обработкой «Настройка автоматического REST-сервиса» |

Разрешения: `WB_ALLOW_WRITE`, `WB_ALLOW_MONEY`, `OZON_ALLOW_*`, `AVITO_ALLOW_*`, `YANDEX_DIRECT_ALLOW_*`,
`ONEC_ALLOW_WRITE`. По умолчанию всё выключено.

## Уровни риска

| Уровень | Что это | Что нужно |
|---|---|---|
| `read` | списки, отчёты, статистика | ничего |
| `write` | ответы на отзывы, карточки, статусы заказов, остатки, создание документов 1С | `*_ALLOW_WRITE=1` + `confirm=true` |
| `destructive` | удаление, отмена, архив | `*_ALLOW_WRITE=1` + `confirm=true` |
| `money` | цены, скидки, акции, стратегии, ставки, бюджеты, запуск рекламы, продвижение | `*_ALLOW_WRITE=1` + `*_ALLOW_MONEY=1` + `confirm=true` |

В Директе остановка кампании — `write`, а запуск — `money`: запуск начинает тратить бюджет.

## Что спросить

- «Сводка продаж WB за 7 дней по товарам: где выкуп ниже 50%?»
- «Покажи финансы Ozon за прошлую неделю: сколько ушло на комиссию и логистику»
- «Какие объявления Авито за месяц набрали просмотры, но не дали ни одного контакта? Сколько стоит контакт?»
- «Отчёт Директа за неделю по поисковым запросам, отсортируй по расходу, найди мусорные»
- «Остатки на складе „Основной“ в 1С на 1 декабря и обороты за ноябрь»
- «Есть ли на WB неотвеченные отзывы с оценкой ниже 4? Предложи ответы»

## Каталоги методов

`scripts/build_catalog.py` собирает каталоги из официальных спецификаций OpenAPI:
[dev.wildberries.ru](https://dev.wildberries.ru/docs/openapi/api-information),
[docs.ozon.ru/api/seller](https://docs.ozon.ru/api/seller/),
[docs.ozon.ru/api/performance](https://docs.ozon.ru/api/performance/).
Каталог Авито основан на курированном каталоге из
[ilyautov/marketplaces-mcp-ru](https://github.com/ilyautov/marketplaces-mcp-ru) (MIT, © 2026 Ilya Utov),
уровни риска пересчитаны по нашим правилам.

## Разработка

```bash
uv sync && uv run pytest
```

## English

MCP servers for Russian e-commerce and business platforms: **Wildberries** (309 API methods), **Ozon**
Seller + Performance (548), **Avito** (64), **Yandex Direct** (all API v5 services) and **1C:Enterprise**
(any configuration via OData). Full API through `search` / `describe` / `call` meta-tools plus curated tools
with server-side analytics. Every method has a risk level (read / write / destructive / money). Writes require
`*_ALLOW_WRITE=1` and `confirm=true`; prices, bids, budgets and promotion require a separate `*_ALLOW_MONEY=1`.
Buyer personal data (phones, emails, names, addresses, cards) is pseudonymized before it reaches the model.
Multi-account, retries, token-saving output, `ru-mcp doctor`. Python, MCP SDK 2.x, run with `uvx`.

## Нужна интеграция под ваш бизнес?

Подключим ИИ-агента к вашей 1С, маркетплейсам и рекламе, настроим отчёты и автоматизацию. Пишите в Telegram
[@RoXyGeNOFF](https://t.me/RoXyGeNOFF) или на [denisnekrasov.dev](https://denisnekrasov.dev).

MIT © Denis Nekrasov
