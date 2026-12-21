FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN groupadd --gid 10002 grader \
 && useradd --uid 10002 --gid 10002 --create-home --shell /bin/sh grader

USER grader
WORKDIR /workspace
