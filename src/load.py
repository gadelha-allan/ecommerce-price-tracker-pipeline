import io
import logging
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from src.transform import OUTPUT_COLUMNS

load_dotenv()
logger = logging.getLogger(__name__)

TABLE_NAME = "price_snapshots"

# Uma linha por produto (posto x combustível) e data de coleta. O histórico
# nunca é apagado: rodar de novo só atualiza os snapshots já existentes.
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS {table_name} (
    id            VARCHAR(64)    NOT NULL,
    snapshot_date DATE           NOT NULL,
    product       VARCHAR(40)    NOT NULL,
    station_cnpj  VARCHAR(14)    NOT NULL,
    station_name  TEXT,
    brand         TEXT,
    city          TEXT,
    state         CHAR(2),
    region        VARCHAR(2),
    unit          VARCHAR(20),
    price         NUMERIC(10, 3),
    currency_id   CHAR(3)        NOT NULL DEFAULT 'BRL',
    extracted_at  TIMESTAMPTZ    NOT NULL,
    PRIMARY KEY (id, snapshot_date)
);
"""

UPDATE_COLUMNS = [c for c in OUTPUT_COLUMNS if c not in ("id", "snapshot_date")]


def get_engine():
    url = URL.create(
        "postgresql+psycopg2",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASS"),
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME"),
    )
    return create_engine(url)


def ensure_schema(connection, table_name=TABLE_NAME):
    connection.execute(text(CREATE_TABLE_SQL.format(table_name=table_name)))


def _copy_to_stage(connection, df, stage):
    buffer = io.StringIO()
    df[OUTPUT_COLUMNS].to_csv(buffer, index=False, header=False)
    buffer.seek(0)
    cursor = connection.connection.cursor()
    cursor.copy_expert(
        f"COPY {stage} ({', '.join(OUTPUT_COLUMNS)}) FROM STDIN WITH (FORMAT csv)", buffer
    )


def load_to_postgres(df, engine=None, table_name=TABLE_NAME):
    """Carrega os snapshots com UPSERT em (id, snapshot_date).

    Retorna quantas linhas foram inseridas e quantas foram atualizadas.
    """
    engine = engine or get_engine()
    stage = f"{table_name}_stage"
    columns = ", ".join(OUTPUT_COLUMNS)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in UPDATE_COLUMNS)

    try:
        with engine.begin() as connection:
            ensure_schema(connection, table_name)
            connection.execute(
                text(
                    f"CREATE TEMP TABLE {stage} (LIKE {table_name} INCLUDING DEFAULTS) "
                    "ON COMMIT DROP"
                )
            )
            _copy_to_stage(connection, df, stage)

            result = connection.execute(
                text(f"""
                    INSERT INTO {table_name} ({columns})
                    SELECT DISTINCT ON (id, snapshot_date) {columns}
                    FROM {stage}
                    ORDER BY id, snapshot_date
                    ON CONFLICT (id, snapshot_date) DO UPDATE SET {updates}
                    RETURNING (xmax = 0) AS inserted
                """)
            )
            flags = [row.inserted for row in result]

        stats = {"inserted": sum(flags), "updated": len(flags) - sum(flags)}
        logger.info(
            f"UPSERT em {table_name} concluído: {stats['inserted']} snapshots novos, "
            f"{stats['updated']} atualizados."
        )
        return stats

    except Exception as e:
        logger.error(f"Erro crítico na carga de dados: {e}")
        raise
