FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN uv pip install --system --no-cache .
# Сервисы, для которых заданы ключи; без ключей — все (инструменты ответят, какой ключ нужен)
ENTRYPOINT ["ru-mcp"]
CMD ["all"]
