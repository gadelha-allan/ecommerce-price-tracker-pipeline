from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from src.transform import OUTPUT_COLUMNS, transform_data

EXTRACTED_AT = datetime(2026, 12, 13, 15, 0, tzinfo=UTC)


@pytest.fixture
def df(anp_csv):
    return transform_data(anp_csv, EXTRACTED_AT)


def test_seleciona_so_as_colunas_usadas(df):
    assert list(df.columns) == OUTPUT_COLUMNS
    assert "Nome da Rua" not in df.columns


def test_tipa_as_colunas(df):
    assert df["price"].dtype == "float64"
    assert df["id"].dtype == "string"
    assert isinstance(df.loc[0, "snapshot_date"], date)
    assert str(df["extracted_at"].dtype) == "datetime64[us, UTC]"


def test_monta_id_com_cnpj_e_produto(df):
    ids = set(df["id"])
    assert "11111111000111-GASOLINA" in ids
    assert "22222222000122-DIESEL_S10" in ids
    assert set(df["station_cnpj"]) == {"11111111000111", "22222222000122", "33333333000133"}


def test_converte_preco_com_virgula(df):
    row = df[(df["id"] == "33333333000133-GLP") & (df["snapshot_date"] == date(2026, 11, 19))]
    assert row["price"].item() == 115.0
    assert row["unit"].item() == "R$ / 13 kg"
    assert row["currency_id"].item() == "BRL"


def test_preco_vazio_vira_nulo_e_nao_zero(df):
    etanol_beta = df[df["id"] == "22222222000122-ETANOL"]
    assert etanol_beta["price"].isna().all()
    assert (df["price"] != 0).all()


def test_descarta_coleta_duplicada_mantendo_a_ultima(df):
    assert len(df) == 15
    assert not df.duplicated(["id", "snapshot_date"]).any()
    glp = df[(df["id"] == "33333333000133-GLP") & (df["snapshot_date"] == date(2026, 12, 3))]
    assert glp["price"].item() == 109.9


def test_extracted_at_unico_em_utc(df):
    assert df["extracted_at"].nunique() == 1
    assert df.loc[0, "extracted_at"] == pd.Timestamp(EXTRACTED_AT)


def test_extracted_at_sem_fuso_e_rejeitado(anp_csv):
    with pytest.raises(ValueError, match="UTC"):
        transform_data(anp_csv, datetime(2026, 12, 13, 15, 0))


def test_converte_outro_fuso_para_utc(anp_csv):
    local = datetime(2026, 12, 13, 12, 0, tzinfo=ZoneInfo("America/Fortaleza"))

    df = transform_data(anp_csv, local)

    assert df.loc[0, "extracted_at"] == pd.Timestamp("2026-12-13 15:00", tz="UTC")
