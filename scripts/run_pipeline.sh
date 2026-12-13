#!/usr/bin/env bash
# Execução completa: extração -> Data Lake -> carga -> dbt (modelos + testes).
set -euo pipefail

python main.py

cd "${DBT_PROJECT_DIR:-dbt}"
dbt build
dbt source freshness
