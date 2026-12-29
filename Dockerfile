FROM python:3.12-slim AS dependencies
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN python -m pip install --no-cache-dir uv==0.13.7 \
    && uv sync --locked --no-dev --no-install-project --no-cache

FROM python:3.12-slim
WORKDIR /srv
ENV PATH="/srv/.venv/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Hong_Kong
# Without the zone files TZ is ignored without a word and "today" follows UTC.
RUN test -f "/usr/share/zoneinfo/$TZ" || (apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*)
COPY --from=dependencies /srv/.venv ./.venv
COPY app ./app
COPY tools/container_entrypoint.py ./
RUN mkdir /data && chown 10001:10001 /data && chmod 700 /data
USER 10001:10001
ENTRYPOINT ["python", "container_entrypoint.py"]
CMD ["demo"]
