# 🛍️ Price Tracker — Pipeline ELT de preços de combustíveis (ANP)

[![CI](https://github.com/gadelha-allan/ecommerce-price-tracker-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/gadelha-allan/ecommerce-price-tracker-pipeline/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-4169E1?logo=postgresql&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-1.12-FF694B?logo=dbt&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

Rastreador de preços com histórico. O pipeline baixa os preços de combustíveis que a ANP coleta toda semana em cerca de 10 mil postos, guarda o CSV bruto num Data Lake (MinIO), carrega os snapshots de forma idempotente num Postgres e modela variações, mínimos de 30 dias e quedas de preço com dbt. O Metabase responde às perguntas de negócio.

![Dashboard no Metabase](docs/images/metabase-dashboard.png)

## 📡 Fonte dos dados

O projeto começou consumindo a busca pública do Mercado Livre (`/sites/MLB/search`). Em 2026 essa API passou a responder **403 Forbidden** sem token, inclusive em endpoints antes abertos (`/sites/MLB/categories`, `/items/{id}`). Manter a fonte exigiria registrar um app e renovar tokens OAuth só para ler preços públicos.

A fonte atual é a **série de preços de combustíveis da ANP** ([dados abertos](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis)). Ela é pública, não exige autenticação, é atualizada toda semana e é mais rica para rastrear preços:

| Dataset | Produtos | Linhas (últimas 4 semanas) |
|---|---|---|
| `gasolina-etanol` | Gasolina, gasolina aditivada, etanol | ~46 mil |
| `diesel-gnv` | Diesel, diesel S10, GNV | ~21 mil |
| `glp` | GLP (botijão de 13 kg) | ~13 mil |

Cada linha é uma coleta: posto (CNPJ, nome, bandeira, endereço), produto, data da coleta e preço de venda. O "produto rastreado" do pipeline é o par **posto × combustível** (`id = CNPJ + produto`), e cada coleta vira um snapshot `(id, snapshot_date)`.

## 📐 Arquitetura

```mermaid
flowchart LR
    A["ANP — dados abertos (CSV)"] --> B["extract.py<br/>retry com backoff"]
    B -->|"CSV bruto"| C[("MinIO<br/>bucket bronze")]
    B --> D["transform.py<br/>seleção e tipos"]
    D --> E["load.py<br/>COPY + UPSERT"]
    E --> F[("Postgres<br/>price_snapshots")]
    F --> G["dbt staging<br/>stg_prices"]
    G --> H["dbt intermediate<br/>int_price_history<br/>int_price_quarantine"]
    H --> I["dbt marts<br/>variação, quedas,<br/>mínimo 30d, média semanal"]
    I --> J["Metabase"]
```

**Por que ELT?** O dado bruto é preservado no Data Lake (bucket `bronze`, um CSV por dataset e execução) e a modelagem acontece em SQL, dentro do warehouse, via dbt. Dá para reprocessar qualquer execução a partir do bronze.

**Histórico e idempotência.** `load.py` copia os dados (`COPY`) para uma tabela temporária e faz `INSERT ... ON CONFLICT (id, snapshot_date) DO UPDATE` em `price_snapshots`. Rodar de novo atualiza os snapshots existentes em vez de duplicá-los, e as semanas anteriores nunca são apagadas. A tabela é criada pelo próprio `load.py` (`CREATE TABLE IF NOT EXISTS`). Cada execução tem um único `extracted_at` em UTC.

**Extração resiliente e configurável.** O download repete falhas transitórias (rede, timeout, 429 e 5xx) com backoff exponencial (tenacity). `ANP_DATASETS` aceita nomes (`gasolina-etanol,diesel-gnv,glp`) ou URLs completas, o que permite fazer backfill com os arquivos mensais da série histórica.

### Modelos dbt

| Camada | Modelo | O que responde |
|---|---|---|
| staging | `stg_prices` | Snapshots renomeados e tipados. Preço nulo continua nulo, nunca vira zero. |
| intermediate | `int_price_history` | Só preços válidos, com o preço e a data da coleta anterior de cada produto (`lag`) |
| intermediate | `int_price_quarantine` | Snapshots com preço nulo ou não positivo, com o motivo |
| marts | `mart_price_changes` | Variação em R$ e % a cada coleta, dias desde a anterior, alta/queda/estável |
| marts | `mart_price_drops` | Reduções; `is_significant` marca quedas ≥ `price_drop_threshold_pct` (10%) |
| marts | `mart_lowest_price_30d` | Por produto: preço atual, mínimo e máximo dos últimos 30 dias, % acima do mínimo |
| marts | `mart_weekly_avg_price` | Preço médio, mínimo e máximo por semana, combustível e UF |

## 📊 Resultados

Execução local de ponta a ponta (`make clean`, `make run` e `make backfill MONTHS="2026/10 2026/11"`) em 13/12/2026:

| Métrica | Valor |
|---|---|
| Snapshots no histórico | **206.162** (01/10 a 11/12/2026, 56 dias de coleta) |
| Produtos (posto × combustível) | 29.407, em 10.035 postos de 418 municípios |
| Execução semanal (3 datasets, 79.732 linhas) | ~14 s de extração e carga + ~3 s de `dbt build` |
| Backfill (6 arquivos mensais) | 126.430 snapshots novos e 49.806 atualizados (sobreposição com as últimas 4 semanas, sem duplicar) |
| Data Lake | 9 CSVs brutos, 42 MB no bucket `bronze` |
| `dbt build` | 26/26 PASS (7 modelos + 19 testes), freshness PASS |
| Quarentena | 0 preços nulos na fonte real |

O que os dados mostram:

- **Quedas acima de 10%**: 861 entre coletas consecutivas no período, **106 na última semana**. O GLP lidera (27), seguido de etanol (23) e gasolina (22). A maior queda foi um botijão de GLP em Itajubá/MG, de R$ 115,00 para R$ 80,00 (−30,4%).
- **Movimento de preços**: entre duas coletas do mesmo posto, 75,7% dos preços ficaram estáveis, 13,4% caíram e 11,0% subiram.
- **Tendência**: a gasolina caiu de R$ 6,64 para R$ 6,49/L em média entre outubro e dezembro, enquanto o etanol subiu de R$ 4,36 para R$ 4,55/L desde meados de outubro.
- **Mínimo de 30 dias**: 82,8% dos postos estão no menor preço da janela. No etanol, que está subindo, são só 62%.
- **Gasolina mais cara**: Roraima (R$ 7,57/L), Acre (R$ 7,40) e Rondônia (R$ 7,38).

## 🧰 Stack

| Camada | Tecnologia | Papel |
|---|---|---|
| Linguagem | Python 3.12 (3.11+) | Extração, transformação leve e carga |
| Extração | `requests` + `tenacity` | Download dos CSVs da ANP com retry e backoff |
| Data Lake | MinIO (S3) | Camada bronze, com o CSV bruto de cada execução |
| Warehouse | PostgreSQL 15 | `price_snapshots` + schemas `staging`, `intermediate` e `marts` |
| Transformação | dbt 1.12 + dbt_utils | Modelagem em camadas, testes de dados e freshness |
| Testes | pytest, pytest-mock, Ruff | Testes unitários e de integração, lint e formatação |
| Infraestrutura | Docker Compose + Makefile | Postgres, MinIO, Metabase e o container do pipeline |
| Visualização | Metabase | Dashboard provisionado por script (`make dashboard`) |
| CI | GitHub Actions | Ruff, pytest, integração com Postgres e MinIO e `dbt build` |

## 📂 Estrutura do projeto

```
ecommerce-price-tracker-pipeline/
├── src/
│   ├── extract.py            # Download da ANP (retry) + upload para o MinIO
│   ├── transform.py          # Seleção e tipos das colunas, extracted_at em UTC
│   └── load.py               # CREATE TABLE IF NOT EXISTS + COPY + UPSERT
├── dbt/
│   ├── dbt_project.yml
│   ├── profiles.yml.example  # Lê as mesmas variáveis DB_* do pipeline
│   ├── packages.yml          # dbt_utils
│   └── models/
│       ├── staging/          # sources.yml (com freshness) + stg_prices
│       ├── intermediate/     # int_price_history, int_price_quarantine
│       └── marts/            # mart_price_changes, mart_price_drops, ...
├── metabase/
│   └── setup_dashboard.py    # Perguntas e dashboard via API do Metabase
├── tests/                    # Unitários + integração (Postgres e MinIO)
├── scripts/
│   ├── run_pipeline.sh       # main.py → dbt build → dbt source freshness
│   └── postgres-init/        # Cria o banco de aplicação do Metabase
├── .github/workflows/
│   ├── ci.yml                # Ruff, pytest, integração e dbt build
│   └── pipeline.yml          # Execução manual com dados reais da ANP
├── main.py                   # Orquestra extract → transform → load
├── Dockerfile
├── docker-compose.yml        # Postgres, MinIO, Metabase e pipeline
└── Makefile
```

## ▶️ Como executar

A execução é **local**: o projeto não tem um banco gerenciado acessível pelo GitHub Actions, então não há agendamento na nuvem (veja [CI/CD](#️-cicd)). Para acompanhar os preços semana a semana, rode `make run` uma vez por semana (por exemplo, pelo cron da sua máquina).

**Pré-requisitos:** Docker (ou Podman) com Docker Compose e `make`. O Python 3.11+ só é necessário para rodar os testes fora do container.

```bash
git clone https://github.com/gadelha-allan/ecommerce-price-tracker-pipeline.git
cd ecommerce-price-tracker-pipeline
cp .env.example .env        # ajuste DB_PORT se a 5432 estiver ocupada e troque MB_ADMIN_PASSWORD
```

```bash
make run                               # sobe Postgres, MinIO e Metabase e roda o pipeline completo
make backfill MONTHS="2026/10 2026/11" # opcional: carrega meses fechados da série histórica
make dashboard                         # cria as perguntas e o dashboard no Metabase
```

- Metabase: http://localhost:3000 (login com `MB_ADMIN_EMAIL` / `MB_ADMIN_PASSWORD` do `.env`; `make dashboard` também mostra um link público somente leitura)
- Console do MinIO: http://localhost:9001
- Postgres: `localhost:${DB_PORT}`, banco `price_tracker`, schemas `staging`, `intermediate` e `marts`

`make run` executa, dentro do container `pipeline`: `python main.py` (extração, Data Lake e carga), `dbt build` (modelos e testes) e `dbt source freshness`. `make help` lista os demais alvos (`test`, `integration`, `lint`, `down`, `clean`).

<details>
<summary>Rodando fora do container</summary>

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
docker compose up -d db minio          # com DB_HOST=localhost e MINIO_ENDPOINT=http://localhost:9000 no .env
python main.py
cp dbt/profiles.yml.example dbt/profiles.yml
cd dbt && dbt deps && dbt build && dbt source freshness
```
</details>

## 🧪 Testes

```bash
make test         # 18 testes unitários
make integration  # 6 testes de integração (precisa de Postgres e MinIO no ar; use um banco descartável)
```

- **Extração**: respostas HTTP simuladas com `pytest-mock` (sucesso, BOM, retry em 5xx e erro de rede, 4xx sem retry, limite de tentativas), configuração de datasets e endpoint do MinIO.
- **Transform**: seleção e tipos das colunas, id, preço com vírgula, preço vazio vira nulo (nunca zero), descarte de coleta duplicada e `extracted_at` único em UTC. A fixture `tests/fixtures/anp_sample.csv` segue o formato real da ANP.
- **Load (integração)**: carga duas vezes contra o Postgres, sem duplicar (15 inseridos e depois 15 atualizados), correção do preço do mesmo dia, preservação do histórico e preço nulo gravado como nulo.
- **Pipeline (integração)**: `run_pipeline` com MinIO e Postgres reais, conferindo o CSV no bucket e as linhas na tabela.
- **dbt**: `dbt_utils.unique_combination_of_columns(product_id, snapshot_date)`, `dbt_utils.accepted_range` (`price > 0`), `not_null` em `price` como warn com quarentena, `accepted_values` nos produtos, coerência dos marts (`lowest_price_30d <= latest_price <= highest_price_30d`, `drop_pct` entre 0 e 100) e freshness da source (warn com mais de 8 dias sem carga e erro com mais de 15).

## ⚙️ CI/CD

- **`ci.yml`** (push na `main` e pull requests):
  1. Ruff (lint e formatação) e testes unitários;
  2. integração: Postgres 15 como service container e MinIO num container do job, testes de integração e, sobre os dados carregados, `dbt build` e `dbt source freshness`.
- **`pipeline.yml`** (manual, `workflow_dispatch`): roda o pipeline com os **dados reais** da ANP num Postgres efêmero, executa o dbt e publica as maiores quedas no resumo do job. Serve para conferir que a fonte continua no formato esperado. Ele não é agendado porque o banco some ao fim do job e não guardaria o histórico; a execução contínua é local.
