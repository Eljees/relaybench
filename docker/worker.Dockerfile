FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN groupadd --gid 10001 relay \
 && useradd --uid 10001 --gid 10001 --create-home --shell /bin/sh relay

USER relay
WORKDIR /workspace
