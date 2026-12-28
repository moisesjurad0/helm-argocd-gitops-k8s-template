# Base image pinned by digest (python:3.14-slim as resolved on 2026-12-28).
FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY sample_api ./sample_api

# Numeric, non-root identity: the chart runs the pod as 10001:10001 and the namespace
# enforces the "restricted" Pod Security Standard.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid 10001 --no-create-home app
USER 10001:10001

EXPOSE 8000
CMD ["uvicorn", "sample_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
