# wildberries-mcp — MCP-сервер для Wildberries

Подключает Wildberries к Claude, Cursor и другим клиентам [MCP](https://modelcontextprotocol.io): ИИ-ассистент сам читает данные кабинета и отвечает на вопросы.

## Инструменты
| Инструмент | Что делает |
|---|---|
| `wb_cards` | Карточки товаров: nmID, артикул продавца, бренд, предмет, размеры (chrtID, штрихкоды), фото |
| `wb_orders` | Заказы (обновляются раз в 30 минут, хранятся 90 дней). date_from YYYY-MM-DD, по умолчанию 7 дней |
| `wb_sales` | Продажи и возвраты (saleID с S — продажа, с R — возврат). Параметры как у wb_orders |
| `wb_stocks` | Остатки. По умолчанию — на складах WB; seller_warehouses=true — на своих складах (FBS) |
| `wb_prices` | Цены и скидки товаров. nm_id — один товар; иначе листайте через offset |
| `wb_new_fbs_orders` | Новые сборочные задания FBS, которые ждут сборки |
| `wb_feedbacks` | Отзывы покупателей. is_answered=false — без ответа. take до 5000 |
| `wb_questions` | Вопросы покупателей о товарах. is_answered=false — без ответа |
| `wb_answer_feedback` | Ответить на отзыв покупателя (текст публикуется на витрине) |

### Запись (выключена по умолчанию)
`WB_ALLOW_WRITE=1` включает: `wb_answer_feedback` — ответ на отзыв (публикуется на витрине, для неё нужен токен с правом записи).

## Где взять доступ
1. Кабинет продавца WB → Настройки → Доступ к API → «Создать токен».
2. Отметьте категории: Контент, Статистика, Аналитика, Цены и скидки, Маркетплейс, Вопросы и отзывы. Для чтения выберите «Только на чтение».

## Подключение
Нужен [uv](https://docs.astral.sh/uv/). Устанавливать пакет отдельно не нужно.

**Claude Code:**
```bash
claude mcp add wildberries -e WB_TOKEN=... -- \
  uvx --from "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=wildberries" wildberries-mcp
```

**Claude Desktop / Cursor** (`claude_desktop_config.json`, `.cursor/mcp.json`):
```json
{
  "mcpServers": {
    "wildberries": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/RoXyGeNOFF/ru-mcp#subdirectory=wildberries", "wildberries-mcp"],
      "env": {
        "WB_TOKEN": "токен"
      }
    }
  }
}
```

## Примеры вопросов
- «Какие товары продавались лучше всего за неделю и сколько их осталось на складах WB?»
- «Покажи отзывы без ответа и предложи ответы.»
- «Сравни заказы и выкупы за последние 7 дней.»

Лицензия MIT. Часть набора [ru-mcp](https://github.com/RoXyGeNOFF/ru-mcp).
