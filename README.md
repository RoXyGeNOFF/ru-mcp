# ru-mcp — MCP-серверы для российских сервисов

[![RoXyGeNOFF/ru-mcp MCP server](https://glama.ai/mcp/servers/RoXyGeNOFF/ru-mcp/badges/score.svg)](https://glama.ai/mcp/servers/RoXyGeNOFF/ru-mcp)

Подключите **1С, Авито, Яндекс.Директ, Ozon и Wildberries** к Claude, Cursor и любому клиенту [Model Context Protocol](https://modelcontextprotocol.io). ИИ-ассистент сам читает данные кабинетов: статистику, заказы, остатки, расходы, сообщения. Он отвечает на вопросы обычным языком: «какие объявления не дают звонков?», «что заканчивается на складе?», «куда ушёл бюджет Директа?».

| Сервер | Что умеет | Инструментов |
|---|---|---|
| [**avito**](avito) | объявления, статистика просмотров и контактов, расходы, звонки, мессенджер | 8 (+2 запись) |
| [**yandex-direct**](yandex-direct) | кампании (включая ЕПК), группы, объявления, ключи, отчёты статистики | 6 (+2 запись) |
| [**ozon**](ozon) | товары, остатки FBS/FBO, цены, отправления, аналитика, начисления | 8 |
| [**wildberries**](wildberries) | карточки, заказы, продажи, остатки, цены, FBS-задания, отзывы, вопросы | 8 (+1 запись) |
| [**1C**](1C) | 1С:Предприятие через OData: справочники, документы, остатки регистров | 5 (+3 запись) |

## Безопасность по умолчанию
- **Только чтение.** Инструменты, которые что-то меняют, появляются, только если явно включить `*_ALLOW_WRITE=1`.
- **Никаких денег.** Платные услуги, ставки, бюджеты, цены и остатки серверы не меняют.
- **Ключи остаются у вас.** Сервер запускается локально, запросы идут напрямую в API сервиса.
- Актуальные API на конец 2026 года:
  - Ozon: `/v4/posting/fbs/list`, начисления `/v1/finance/accrual/*`;
  - WB: остатки через `stocks-report`;
  - Директ: API v501 для единых кампаний.

## Быстрый старт
Нужен [uv](https://docs.astral.sh/uv/). Пример для Claude Code:
```bash
claude mcp add avito -e AVITO_CLIENT_ID=... -e AVITO_CLIENT_SECRET=... -- \
  uvx --from "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=avito" avito-mcp
```
Настройка Claude Desktop и Cursor, а также где взять ключи — в README каждого сервера.

## Glama
Серверы есть в каталоге [Glama](https://glama.ai/mcp/servers/RoXyGeNOFF/ru-mcp). Там можно:
- посмотреть инструменты и оценку качества;
- проверить сервер онлайн через [MCP Inspector](https://glama.ai/mcp/inspector) до установки.

## English
MCP servers for Russian business platforms: **1C:Enterprise (OData), Avito, Yandex Direct, Ozon Seller API, Wildberries**. Read-only by default, write tools are opt-in via `*_ALLOW_WRITE=1`, no money-spending actions. Python, `mcp` SDK 2.x, run with `uvx`.

## Нужна интеграция под ваш бизнес?
Подключим ИИ-агента к вашей 1С, маркетплейсам и рекламе, настроим отчёты и автоматизацию. Пишите в Telegram [@RoXyGeNOFF](https://t.me/RoXyGeNOFF) или на [denisnekrasov.dev](https://denisnekrasov.dev).

MIT © Denis Nekrasov
