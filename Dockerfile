FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim

RUN useradd -m -u 1000 user

WORKDIR /app

ENV HOME=/home/user \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

COPY main.py ui.py start.sh ./
COPY src/ ./src/
RUN sed -i 's/\r$//' start.sh && chmod +x start.sh && chown -R user:user /app

USER user
EXPOSE 7860

CMD ["sh", "start.sh"]