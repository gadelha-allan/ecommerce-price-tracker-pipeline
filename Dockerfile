FROM docker.io/library/python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DBT_PROFILES_DIR=/app/dbt

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY dbt ./dbt
RUN cp dbt/profiles.yml.example dbt/profiles.yml \
    && cd dbt && dbt deps

COPY main.py ./
COPY src ./src
COPY scripts/run_pipeline.sh ./scripts/
COPY metabase ./metabase

RUN useradd --create-home --uid 1000 app && chown -R app /app
USER app

CMD ["bash", "scripts/run_pipeline.sh"]
