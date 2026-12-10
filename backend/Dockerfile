FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9.9 /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
# Keep downloaded wheels and unpacking scratch out of the image layer.
RUN --mount=type=tmpfs,target=/tmp,size=536870912 \
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy uv sync --frozen --no-dev
COPY voz ./voz
RUN useradd --uid 10001 --create-home voz
USER voz
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn","voz.main:app","--host","0.0.0.0","--port","8000","--workers","1","--no-proxy-headers","--no-access-log"]
