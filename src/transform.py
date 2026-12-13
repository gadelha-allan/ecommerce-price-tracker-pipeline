import io
import logging
from datetime import datetime, timezone

import pandas as pd

logger = logging.getLogger(__name__)

# Colunas do CSV da ANP que o pipeline usa, já com o nome de destino. Endereço,
# CEP e valor de compra (sempre vazio na série atual) ficam só no Data Lake.
SOURCE_COLUMNS = {
    "Regiao - Sigla": "region",
    "Estado - Sigla": "state",
    "Municipio": "city",
    "Revenda": "station_name",
    "CNPJ da Revenda": "station_cnpj",
    "Produto": "product",
    "Data da Coleta": "snapshot_date",
    "Valor de Venda": "price",
    "Unidade de Medida": "unit",
    "Bandeira": "brand",
}

OUTPUT_COLUMNS = [
    "id",
    "snapshot_date",
    "product",
    "station_cnpj",
    "station_name",
    "brand",
    "city",
    "state",
    "region",
    "unit",
    "price",
    "currency_id",
    "extracted_at",
]

STRING_COLUMNS = [
    "id",
    "product",
    "station_cnpj",
    "station_name",
    "brand",
    "city",
    "state",
    "region",
    "unit",
    "currency_id",
]


def parse_price(values):
    """Converte '5,89' em 5.89; valores inválidos viram NaN, nunca zero."""
    return pd.to_numeric(values.str.replace(",", ".", regex=False), errors="coerce")


def transform_data(raw_csv, extracted_at=None):
    """Seleciona e tipa as colunas usadas a partir do CSV bruto da ANP.

    Cada linha de saída é um snapshot: o preço de um produto (posto x
    combustível) na data da coleta. extracted_at deve ser o mesmo para toda a
    execução e estar em UTC.
    """
    if extracted_at is None:
        extracted_at = datetime.now(timezone.utc)
    if extracted_at.tzinfo is None:
        raise ValueError("extracted_at precisa ter fuso horário (UTC)")

    try:
        raw = pd.read_csv(
            io.StringIO(raw_csv), sep=";", dtype=str, usecols=list(SOURCE_COLUMNS)
        )
        df = raw.rename(columns=SOURCE_COLUMNS).apply(lambda col: col.str.strip())

        df["station_cnpj"] = df["station_cnpj"].str.replace(r"\D", "", regex=True)
        df["id"] = df["station_cnpj"] + "-" + df["product"].str.replace(" ", "_")
        df["snapshot_date"] = pd.to_datetime(df["snapshot_date"], format="%d/%m/%Y").dt.date
        df["price"] = parse_price(df["price"]).round(3)
        df["currency_id"] = "BRL"
        df["extracted_at"] = pd.Timestamp(extracted_at).tz_convert("UTC")

        df = df[OUTPUT_COLUMNS].astype({col: "string" for col in STRING_COLUMNS})

        # A chave do histórico é (id, snapshot_date). Se a fonte repetir uma
        # coleta, fica a última linha, para o UPSERT não atingir a mesma
        # linha duas vezes.
        before = len(df)
        df = df.drop_duplicates(["id", "snapshot_date"], keep="last").reset_index(drop=True)
        if len(df) < before:
            logger.warning(f"{before - len(df)} coletas duplicadas descartadas.")

        invalid = int(df["price"].isna().sum())
        if invalid:
            logger.warning(f"{invalid} linhas com preço inválido mantidas como nulo.")

        logger.info(f"Transformação concluída: {len(df)} snapshots.")
        return df
    except Exception as e:
        logger.error(f"Erro ao converter dados: {e}")
        raise
