"""Carga contra um Postgres de verdade (CI ou banco descartável)."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import text

from src.load import get_engine, load_to_postgres
from src.transform import transform_data

pytestmark = pytest.mark.integration

TABLE = "price_snapshots_load_test"


@pytest.fixture
def engine():
    engine = get_engine()
    with engine.begin() as connection:
        connection.execute(text(f"DROP TABLE IF EXISTS {TABLE}"))
    yield engine
    with engine.begin() as connection:
        connection.execute(text(f"DROP TABLE IF EXISTS {TABLE}"))
    engine.dispose()


@pytest.fixture
def snapshots(anp_csv):
    return transform_data(anp_csv, datetime(2026, 12, 13, 15, 0, tzinfo=UTC))


def _count(engine, where="true"):
    with engine.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {TABLE} WHERE {where}")).scalar()


def test_cria_a_tabela_e_insere(engine, snapshots):
    stats = load_to_postgres(snapshots, engine=engine, table_name=TABLE)

    assert stats == {"inserted": 15, "updated": 0}
    assert _count(engine) == 15


def test_rodar_duas_vezes_nao_duplica(engine, snapshots):
    load_to_postgres(snapshots, engine=engine, table_name=TABLE)
    stats = load_to_postgres(snapshots, engine=engine, table_name=TABLE)

    assert stats == {"inserted": 0, "updated": 15}
    assert _count(engine) == 15
    with engine.connect() as connection:
        duplicated = connection.execute(
            text(
                f"SELECT count(*) FROM (SELECT id, snapshot_date FROM {TABLE} "
                "GROUP BY 1, 2 HAVING count(*) > 1) d"
            )
        ).scalar()
    assert duplicated == 0


def test_reprocessar_atualiza_o_preco_do_mesmo_dia(engine, snapshots):
    load_to_postgres(snapshots, engine=engine, table_name=TABLE)
    corrigido = snapshots.copy()
    corrigido.loc[corrigido["id"] == "11111111000111-GASOLINA", "price"] = 5.99

    load_to_postgres(corrigido, engine=engine, table_name=TABLE)

    assert _count(engine, "id = '11111111000111-GASOLINA' AND price = 5.99") == 3
    assert _count(engine) == 15


def test_nova_coleta_preserva_o_historico(engine, snapshots):
    load_to_postgres(snapshots, engine=engine, table_name=TABLE)
    semana_seguinte = snapshots[snapshots["snapshot_date"] == date(2026, 12, 1)].copy()
    semana_seguinte["snapshot_date"] = date(2026, 12, 8)

    stats = load_to_postgres(semana_seguinte, engine=engine, table_name=TABLE)

    assert stats == {"inserted": 2, "updated": 0}
    assert _count(engine) == 17
    assert _count(engine, "id = '11111111000111-GASOLINA'") == 4


def test_preco_nulo_e_gravado_como_nulo(engine, snapshots):
    load_to_postgres(snapshots, engine=engine, table_name=TABLE)

    assert _count(engine, "price IS NULL") == 1
    assert _count(engine, "price = 0") == 0
