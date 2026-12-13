# Atalhos do projeto. "make run" sobe a infraestrutura e roda o pipeline
# completo dentro do compose.

COMPOSE ?= docker compose
ANP_BASE := https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/shpc/dsan

.PHONY: help up run backfill dashboard test integration lint down clean

help:
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

up: ## Sobe Postgres, MinIO e Metabase
	$(COMPOSE) up -d db minio metabase

run: up ## Roda o pipeline completo (extração, Data Lake, carga e dbt) no compose
	$(COMPOSE) run --rm --build pipeline

backfill: up ## Carrega meses fechados da série histórica (MONTHS="2026/10 2026/11")
	$(COMPOSE) run --rm --build \
		-e ANP_DATASETS="$(foreach m,$(MONTHS),$(ANP_BASE)/$(dir $(m))$(notdir $(m))-gasolina-etanol.csv,$(ANP_BASE)/$(dir $(m))$(notdir $(m))-diesel-gnv.csv,$(ANP_BASE)/$(dir $(m))$(notdir $(m))-glp.csv,)" \
		pipeline

dashboard: up ## Cria (ou recria) as perguntas e o dashboard no Metabase
	$(COMPOSE) run --rm --build pipeline python metabase/setup_dashboard.py

test: ## Testes unitários
	pytest

integration: ## Testes de integração (precisa de Postgres e MinIO no ar)
	RUN_INTEGRATION_TESTS=1 pytest -m integration

lint: ## Ruff (lint e formatação)
	ruff check .
	ruff format --check .

down: ## Para os containers (mantém os volumes)
	$(COMPOSE) down

clean: ## Para os containers e apaga os volumes de dados
	$(COMPOSE) down -v
