# Minimaler Container-Start für den Remote-MCP-Konnektor (`chempane.remote`).
# Baut das Python-Paket samt eingebautem UI-Bundle (`chempane/ui/dist/index.html`)
# und startet den zustandslosen Streamable-HTTP-Server als unprivilegierter Nutzer.
# Basis per Digest festgelegt (Stand 11.12.2026); beim Anheben Tag und Digest zusammen ändern.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CHEMPANE_REMOTE_HOST=0.0.0.0 \
    CHEMPANE_REMOTE_PORT=8080 \
    JAVA_TOOL_OPTIONS="-Xmx96m"

# Headless JRE für OPSIN (löst systematische IUPAC-Namen offline, entlastet PubChem).
# Gemessen mit -Xmx96m: ~106 MB JVM-RSS + ~145 MB Python/RDKit ≈ 251 MB (Container: 512 MB).
RUN mkdir -p /usr/share/man/man1 \
    && apt-get update \
    && apt-get install -y --no-install-recommends default-jre-headless \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /usr/sbin/nologin chempane

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.11.11@sha256:798712e57f879c5393777cbda2bb309b29fcdeb0532129d4b1c3125c5385975a /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock README.md LICENSE NOTICE THIRD_PARTY_LICENSES CHANGELOG.md ./
COPY chempane ./chempane

RUN uv sync --frozen --no-dev

ARG CHEMPANE_BUILD_SHA=""
ENV CHEMPANE_BUILD_SHA=${CHEMPANE_BUILD_SHA}
LABEL org.opencontainers.image.revision=${CHEMPANE_BUILD_SHA}

USER chempane
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD .venv/bin/python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"

CMD [".venv/bin/python", "-m", "chempane.remote"]
