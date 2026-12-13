# 🛍️ Price Tracker — Pipeline ELT de preços de combustíveis (ANP)

Pipeline de dados que extrai os preços de combustíveis coletados pela ANP em postos de todo o Brasil, guarda o dado bruto em um Data Lake, carrega de forma idempotente em um Data Warehouse e aplica transformação e testes de qualidade com dbt. Os dados tratados alimentam dashboards no Metabase.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-4169E1?logo=postgresql&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-transform-FF694B?logo=dbt&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-unit%20tests-0A9EDC?logo=pytest&logoColor=white)

## 📡 Fonte dos dados

O projeto começou consumindo a busca pública do Mercado Livre (`/sites/MLB/search`). Em 2026 essa API passou a responder **403 Forbidden** sem token, inclusive em endpoints antes abertos (`/sites/MLB/categories`, `/items/{id}`). Manter a fonte exigiria registrar um app e renovar tokens OAuth só para ler preços públicos.

A fonte atual é a **série de preços de combustíveis da ANP** ([dados abertos](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis)). Ela é pública, não exige autenticação, é atualizada toda semana e é mais rica para rastrear preços:

| Dataset | Produtos | Linhas (últimas 4 semanas) |
|---|---|---|
| `gasolina-etanol` | Gasolina, gasolina aditivada, etanol | ~46 mil |
| `diesel-gnv` | Diesel, diesel S10, GNV | ~21 mil |
| `glp` | GLP (botijão de 13 kg) | ~13 mil |

Cada linha é uma coleta: posto (CNPJ, nome, bandeira, endereço), produto, data da coleta e preço de venda. O "produto rastreado" do pipeline é o par **posto × combustível** (`id = CNPJ + produto`).

## 📐 Arquitetura

```mermaid
flowchart LR
    A["ANP — dados abertos (CSV)"] --> B["extract.py"]
    B -->|"CSV bruto"| C[("MinIO — bucket bronze")]
    B --> D["transform.py"]
    D --> E["load.py — UPSERT"]
    E --> F[("PostgreSQL — price_snapshots")]
    F --> G["dbt - stg_prices"]
    G --> H["dbt test"]
    F --> I["Metabase"]
    G --> I
```

**Por que ELT, e não ETL?**
O dado bruto é carregado primeiro, sem tratamento — tanto no Data Lake (bucket `bronze` no MinIO) quanto em uma tabela raw no Postgres. A transformação (renomear colunas, tipar, tratar nulos) acontece depois, em SQL, dentro do próprio Data Warehouse, via dbt. Isso preserva o dado original para reprocessamento/auditoria e usa o banco para o trabalho pesado.

**Carga idempotente**
`load.py` não faz um `INSERT` simples. Ele copia os dados (`COPY`) para uma tabela temporária e executa um `UPSERT` (`INSERT ... ON CONFLICT (id, snapshot_date) DO UPDATE`) na tabela `price_snapshots`. Cada linha é o preço de um produto (posto × combustível) em uma data de coleta: rodar o pipeline de novo atualiza os snapshots já carregados em vez de duplicá-los, e o histórico das semanas anteriores nunca é apagado.

## 🧰 Stack

| Camada | Tecnologia | Papel |
|---|---|---|
| Linguagem | Python 3.11+ | Extração e execução do pipeline |
| Extração | `requests` | Download dos CSVs de dados abertos da ANP |
| Data Lake | MinIO (S3-compatible) | Armazenamento do dado bruto (camada bronze) |
| Banco de dados | PostgreSQL 15 | Data Warehouse (raw + staging) |
| Transformação | dbt | Modelagem em SQL + testes de qualidade (`unique`, `not_null`) |
| Testes | pytest + pytest-mock | Testes unitários com mock de chamadas HTTP |
| Infraestrutura | Docker Compose | Sobe Postgres, Metabase e MinIO localmente |
| Visualização | Metabase | Dashboards sobre os dados tratados |

> dbt faz **transformação**, não orquestração. Hoje o pipeline roda de forma sequencial (`main.py` → `dbt run` → `dbt test`)

## 📂 Estrutura do projeto

```
ecommerce-price-tracker-pipeline/
├── src/
│   ├── extract.py        # Extração da API + upload para o Data Lake
│   ├── transform.py      # Conversão para DataFrame + timestamp
│   └── load.py           # Carga idempotente (UPSERT) no Postgres
├── tests/
│   └── tests_extract.py  # Testes unitários da extração
├── models/
│   ├── stg_prices.sql
│   └── schema.yml
├── main.py                # Orquestra: extract → transform → load
├── docker-compose.yml     # Postgres + Metabase + MinIO
├── requirements.txt
└── README.md
```

## ▶️ Como executar

**Pré-requisitos:** Docker + Docker Compose, Python 3.11+

**1. Clonar o repositório**
```bash
git clone https://github.com/gadelha-allan/ecommerce-price-tracker-pipeline.git
cd ecommerce-price-tracker-pipeline
```

**2. Configurar variáveis de ambiente** — crie um `.env` na raiz:
```env
# PostgreSQL
DB_USER=postgres
DB_PASS=postgres
DB_NAME=price_tracker
DB_HOST=localhost
DB_PORT=5432

# MinIO (Data Lake)
MINIO_USER=admin
MINIO_PASS=admin123
```

**3. Subir a infraestrutura**
```bash
docker-compose up -d
```
Postgres em `localhost:5432`, Metabase em `localhost:3000`, MinIO em `localhost:9000` (console em `9001`).

**4. Instalar as dependências** (versões fixadas; `requirements-dev.txt` inclui pytest e Ruff)
```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
```

**5. Tabela de histórico** — não há passo manual: `load.py` cria a tabela `price_snapshots` (`CREATE TABLE IF NOT EXISTS`, chave primária `(id, snapshot_date)`) antes de cada carga.

**6. Testar, rodar o pipeline e o dbt**
```bash
pytest
python main.py
dbt run
dbt test
```

## 🧪 Testes

Cobertura atual: testes unitários de `fetch_data` (extração), com `pytest-mock` simulando a resposta da API — nenhuma chamada real acontece durante o teste. A qualidade dos dados transformados é validada via `dbt test` (`unique`/`not_null` em `product_id` e `price`).
