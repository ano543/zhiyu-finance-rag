FROM python:3.12-slim AS build
WORKDIR /src
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PATH="/opt/venv/bin:$PATH"
RUN python -m venv /opt/venv
COPY config/requirements-core.txt config/requirements-web.txt config/requirements-models.txt ./config/
RUN --mount=type=cache,target=/root/.cache/pip --mount=type=secret,id=pip_ca \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi && \
    python -m pip install -r config/requirements-core.txt -r config/requirements-web.txt
COPY pyproject.toml LICENSE ./
COPY LICENSES/ LICENSES/
COPY docs/README.en.md docs/
COPY data/fincuge_wordfreq/ data/fincuge_wordfreq/
COPY demo/ demo/
COPY zhiyu_finance/ zhiyu_finance/
RUN --mount=type=cache,target=/root/.cache/pip --mount=type=secret,id=pip_ca \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi && \
    python -m pip install --no-deps . && python -m pip check

FROM python:3.12-slim
COPY --from=build /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    ZHIYU_WEB_BIND=0.0.0.0 ZHIYU_WEB_MODE=demo XDG_DATA_HOME=/tmp
WORKDIR /app
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/healthz', timeout=4).close()"]
CMD ["zhiyu-web"]
