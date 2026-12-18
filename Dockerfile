FROM eclipse-temurin:21-jdk AS java

FROM python:3.14-slim-bookworm

COPY --from=java /opt/java/openjdk /opt/java/openjdk

ENV JAVA_HOME=/opt/java/openjdk
ENV PATH="${JAVA_HOME}/bin:${PATH}"

ENV PYTHONUNBUFFERED=1 C_FORCE_ROOT=1

COPY pyproject.toml .
COPY uv.lock .

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT="/venv"

RUN apt-get update -y && apt-get install -y --no-install-recommends curl firejail

ARG JPLAG_VERSION=6.1.0

ARG JPLAG_URL=https://github.com/jplag/JPlag/releases/download/v${JPLAG_VERSION}/jplag-${JPLAG_VERSION}-jar-with-dependencies.jar

RUN mkdir -p /opt/jplag && \
    curl -fSL "$JPLAG_URL" -o /opt/jplag/jplag.jar

ENV JPLAG_JAR_PATH=/opt/jplag/jplag.jar

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
RUN uv sync --frozen

WORKDIR /app
