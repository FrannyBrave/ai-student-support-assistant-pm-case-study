# syntax=docker/dockerfile:1

FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

COPY requirements.txt .
RUN python -m pip install --upgrade pip && \
    pip wheel --wheel-dir /wheels -r requirements.txt


FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_SERVER_HEADLESS=true \
    EDUASSIST_PUBLIC_DEMO_LOCK=true \
    EDUASSIST_RETRIEVAL_MODE=hybrid \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed

WORKDIR /app

RUN groupadd --system eduassist && \
    useradd --system --gid eduassist --create-home eduassist

COPY --from=builder /wheels /wheels
RUN python -m pip install --no-cache-dir --no-index --find-links=/wheels /wheels/* && \
    rm -rf /wheels

COPY --chown=eduassist:eduassist app.py pyproject.toml ./
COPY --chown=eduassist:eduassist .streamlit ./.streamlit
COPY --chown=eduassist:eduassist eduassist ./eduassist
COPY --chown=eduassist:eduassist ui ./ui
COPY --chown=eduassist:eduassist data ./data
COPY --chown=eduassist:eduassist evals ./evals

RUN mkdir -p /app/.cache/fastembed && chown -R eduassist:eduassist /app/.cache

USER eduassist

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3)" || exit 1

CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
