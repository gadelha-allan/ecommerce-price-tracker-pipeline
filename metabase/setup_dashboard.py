"""Provisiona no Metabase as perguntas e o dashboard do Price Tracker.

Idempotente: na primeira execução faz o setup do Metabase (conta de admin a
partir de MB_ADMIN_EMAIL / MB_ADMIN_PASSWORD) e cadastra o warehouse; nas
seguintes, arquiva as perguntas e o dashboard da coleção e cria de novo.
No fim, publica um link público do dashboard (somente leitura).
"""

import logging
import os
import sys
import time

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("metabase")

METABASE_URL = os.getenv("METABASE_URL", "http://localhost:3000").rstrip("/")
DATABASE_NAME = "Price Tracker (ANP)"
COLLECTION_NAME = "Price Tracker"
DASHBOARD_NAME = "Preços de combustíveis — ANP"

AS_OF = "(select max(snapshot_date) from marts.mart_price_changes)"

QUESTIONS = [
    {
        "name": "Quais produtos caíram mais de 10% na última semana?",
        "display": "table",
        "size": (24, 8),
        "query": f"""
select
    product as "Combustível",
    drop_pct as "Queda (%)",
    previous_price as "Preço anterior",
    price as "Preço atual",
    snapshot_date as "Coleta",
    city || '/' || state as "Município",
    station_name as "Posto"
from marts.mart_price_drops
where is_significant
  and snapshot_date > {AS_OF} - 7
order by drop_pct desc
limit 30
""",
        "settings": {},
    },
    {
        "name": "Como evoluiu o preço médio semanal da gasolina e do etanol?",
        "display": "line",
        "size": (24, 6),
        "query": """
select
    week_start as "Semana",
    product as "Combustível",
    round(sum(avg_price * stations) / sum(stations), 3) as "Preço médio (R$/L)"
from marts.mart_weekly_avg_price
where product in ('GASOLINA', 'ETANOL')
group by 1, 2
order by 1, 2
""",
        "settings": {
            "graph.dimensions": ["Semana", "Combustível"],
            "graph.metrics": ["Preço médio (R$/L)"],
            "graph.y_axis.auto_range": False,
            "graph.y_axis.min": 4,
            "graph.y_axis.max": 7,
            "graph.show_values": True,
        },
    },
    {
        "name": "Quais os 10 estados com a gasolina mais cara?",
        "display": "row",
        "size": (12, 9),
        "query": """
select
    state as "UF",
    round(avg(latest_price), 3) as "Preço médio da gasolina (R$/L)"
from marts.mart_lowest_price_30d
where product = 'GASOLINA'
group by 1
order by 2 desc
limit 10
""",
        "settings": {
            "graph.dimensions": ["UF"],
            "graph.metrics": ["Preço médio da gasolina (R$/L)"],
            "graph.show_values": True,
        },
    },
    {
        "name": "Quantos postos estão no menor preço dos últimos 30 dias?",
        "display": "bar",
        "size": (12, 9),
        "query": """
select
    product as "Combustível",
    round(100.0 * avg(case when is_at_lowest then 1 else 0 end), 1)
        as "% no menor preço de 30 dias"
from marts.mart_lowest_price_30d
group by 1
order by 2 desc
""",
        "settings": {
            "graph.dimensions": ["Combustível"],
            "graph.metrics": ["% no menor preço de 30 dias"],
            "graph.show_values": True,
        },
    },
]


class Metabase:
    def __init__(self, url):
        self.url = url
        self.session = requests.Session()

    def call(self, method, path, **kwargs):
        response = self.session.request(method, f"{self.url}/api{path}", timeout=60, **kwargs)
        if not response.ok:
            raise RuntimeError(f"{method} {path}: {response.status_code} {response.text[:500]}")
        return response.json() if response.content else None

    def wait_until_healthy(self, timeout=300):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if self.session.get(f"{self.url}/api/health", timeout=5).ok:
                    return
            except requests.ConnectionError:
                pass
            time.sleep(5)
        raise TimeoutError(f"Metabase não respondeu em {timeout}s")

    def login(self, email, password):
        properties = self.call("GET", "/session/properties")
        if not properties.get("has-user-setup"):
            logger.info("Primeiro uso: criando a conta de administrador.")
            self.call(
                "POST",
                "/setup",
                json={
                    "token": properties["setup-token"],
                    "user": {
                        "email": email,
                        "password": password,
                        "first_name": "Price",
                        "last_name": "Tracker",
                        "site_name": "Price Tracker",
                    },
                    "prefs": {"site_name": "Price Tracker", "allow_tracking": False},
                },
            )
        session = self.call("POST", "/session", json={"username": email, "password": password})
        self.session.headers["X-Metabase-Session"] = session["id"]


def get_or_create_database(mb):
    for database in mb.call("GET", "/database")["data"]:
        if database["name"] == DATABASE_NAME:
            return database["id"]

    logger.info("Cadastrando o warehouse no Metabase.")
    database = mb.call(
        "POST",
        "/database",
        json={
            "engine": "postgres",
            "name": DATABASE_NAME,
            "details": {
                "host": os.getenv("MB_WAREHOUSE_HOST", os.getenv("DB_HOST", "db")),
                "port": int(os.getenv("MB_WAREHOUSE_PORT", os.getenv("DB_PORT", "5432"))),
                "dbname": os.environ["DB_NAME"],
                "user": os.environ["DB_USER"],
                "password": os.environ["DB_PASS"],
                "ssl": False,
            },
        },
    )
    return database["id"]


def reset_collection(mb):
    """Devolve a coleção do projeto vazia, arquivando o que sobrou da última execução."""
    for collection in mb.call("GET", "/collection"):
        if collection.get("name") == COLLECTION_NAME and not collection.get("archived"):
            items = mb.call("GET", f"/collection/{collection['id']}/items")["data"]
            for item in items:
                if item["model"] in ("card", "dashboard"):
                    mb.call("PUT", f"/{item['model']}/{item['id']}", json={"archived": True})
            return collection["id"]
    return mb.call("POST", "/collection", json={"name": COLLECTION_NAME, "color": "#509EE3"})["id"]


def create_dashboard(mb, database_id, collection_id):
    cards = []
    for question in QUESTIONS:
        card = mb.call(
            "POST",
            "/card",
            json={
                "name": question["name"],
                "collection_id": collection_id,
                "display": question["display"],
                "visualization_settings": question["settings"],
                "dataset_query": {
                    "type": "native",
                    "database": database_id,
                    "native": {"query": question["query"].strip()},
                },
            },
        )
        cards.append((card, question["size"]))
        logger.info(f"Pergunta criada: {question['name']}")

    dashboard = mb.call(
        "POST",
        "/dashboard",
        json={
            "name": DASHBOARD_NAME,
            "collection_id": collection_id,
            "description": "Série de preços de combustíveis da ANP, modelada com dbt.",
        },
    )

    dashcards, row, col = [], 0, 0
    for index, (card, (width, height)) in enumerate(cards):
        if col + width > 24:
            row, col = row + height, 0
        dashcards.append(
            {
                "id": -(index + 1),
                "card_id": card["id"],
                "row": row,
                "col": col,
                "size_x": width,
                "size_y": height,
            }
        )
        col += width
    mb.call("PUT", f"/dashboard/{dashboard['id']}", json={"dashcards": dashcards})
    return dashboard["id"]


def configure(mb):
    # Datas e números no formato brasileiro (1.234,56; 3 de dez. de 2026).
    mb.call("PUT", "/setting/site-locale", json={"value": "pt_BR"})
    mb.call("PUT", "/setting/report-timezone", json={"value": "America/Sao_Paulo"})


def publish(mb, dashboard_id):
    mb.call("PUT", "/setting/enable-public-sharing", json={"value": True})
    uuid = mb.call("POST", f"/dashboard/{dashboard_id}/public_link")["uuid"]
    return f"/public/dashboard/{uuid}"


def main():
    email = os.getenv("MB_ADMIN_EMAIL")
    password = os.getenv("MB_ADMIN_PASSWORD")
    if not email or not password:
        sys.exit("Defina MB_ADMIN_EMAIL e MB_ADMIN_PASSWORD no .env.")

    mb = Metabase(METABASE_URL)
    mb.wait_until_healthy()
    mb.login(email, password)

    configure(mb)
    database_id = get_or_create_database(mb)
    mb.call("POST", f"/database/{database_id}/sync_schema")
    collection_id = reset_collection(mb)
    dashboard_id = create_dashboard(mb, database_id, collection_id)
    public_path = publish(mb, dashboard_id)

    logger.info(f"Dashboard: http://localhost:3000/dashboard/{dashboard_id}")
    logger.info(f"Link público (somente leitura): http://localhost:3000{public_path}")


if __name__ == "__main__":
    main()
