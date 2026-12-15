# ozon-mcp — MCP-сервер для Ozon

Подключает Ozon к Claude, Cursor и другим клиентам [MCP](https://modelcontextprotocol.io): ИИ-ассистент сам читает данные кабинета и отвечает на вопросы.

## Инструменты
| Инструмент | Что делает |
|---|---|
| `ozon_products` | Список товаров (product_id, offer_id, архивность). visibility: ALL, VISIBLE, INVISIBLE, |
| `ozon_product_info` | Карточки товаров: название, цены, статусы, штрихкоды, остатки, картинки. До 1000 id одного типа |
| `ozon_stocks` | Остатки по FBS и FBO: present (есть), reserved (в резерве). Пагинация через cursor |
| `ozon_prices` | Цены, скидки, комиссии и индекс цен по товарам. Пагинация через cursor |
| `ozon_fbs_postings` | Отправления FBS (со своего склада). since/to: YYYY-MM-DD или ISO, по умолчанию 7 дней |
| `ozon_fbo_postings` | Отправления FBO (со склада Ozon). since/to: YYYY-MM-DD или ISO, по умолчанию 7 дней |
| `ozon_analytics` | Аналитика продаж за период (не глубже 3 месяцев). Лимит Ozon: раз в минуту, 50 раз в день |
| `ozon_accruals_by_day` | Начисления и удержания Ozon за один день YYYY-MM-DD (выручка, комиссии, логистика) |

Сервер только читает данные: цены, остатки и карточки он не меняет.

## Где взять доступ
1. Кабинет продавца Ozon → Настройки → Seller API → «Сгенерировать ключ».
2. Для чтения достаточно роли «Только чтение» (Admin read only).
3. Скопируйте Client-Id и API-ключ.

## Подключение
Нужен [uv](https://docs.astral.sh/uv/). Устанавливать пакет отдельно не нужно.

**Claude Code:**
```bash
claude mcp add ozon -e OZON_CLIENT_ID=... -e OZON_API_KEY=... -- \
  uvx --from "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=ozon" ozon-mcp
```

**Claude Desktop / Cursor** (`claude_desktop_config.json`, `.cursor/mcp.json`):
```json
{
  "mcpServers": {
    "ozon": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=ozon", "ozon-mcp"],
      "env": {
        "OZON_CLIENT_ID": "Client-Id",
        "OZON_API_KEY": "API-ключ"
      }
    }
  }
}
```

## Примеры вопросов
- «Какие товары заканчиваются на складах FBO?»
- «Покажи выручку и заказы по дням за месяц.»
- «Сколько Ozon удержал вчера за логистику и комиссии?»

Лицензия MIT. Часть набора [ru-mcp](https://github.com/RoXyGeNOFF/ru-mcp).
