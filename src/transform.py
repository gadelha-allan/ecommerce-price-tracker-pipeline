import io
import logging
from datetime import datetime, timezone

import pandas as pd

logger = logging.getLogger(__name__)

# Colunas do CSV da ANP que o pipeline usa. Endereço, CEP e valor de compra
# (sempre vazio na série atual) ficam só no dado bruto do Data Lake.
SOURCE_COLUMNS = [
    "Estado - Sigla",
    "Municipio",
    "Revenda",
    "CNPJ da Revenda",
    "Produto",
    "Data da Coleta",
    "Valor de Venda",
    "Bandeira",
]

OUTPUT_DTYPES = {
    "id": "string",
    "title": "string",
    "price": "float64",
    "currency_id": "string",
}


def parse_price(values):
    """Converte '5,89' em 5.89; valores inválidos viram NaN, nunca zero."""
    return pd.to_numeric(values.str.strip().str.replace(",", ".", regex=False), errors="coerce")


def transform_data(raw_csv, extracted_at=None):
    """Seleciona e tipa as colunas usadas a partir do CSV bruto da ANP.

    extracted_at deve ser o mesmo para toda a execução e estar em UTC.
    """
    if extracted_at is None:
        extracted_at = datetime.now(timezone.utc)
    if extracted_at.tzinfo is None:
        raise ValueError("extracted_at precisa ter fuso horário (UTC)")

    try:
        raw = pd.read_csv(io.StringIO(raw_csv), sep=";", dtype=str, usecols=SOURCE_COLUMNS)
        raw = raw.apply(lambda col: col.str.strip())

        cnpj = raw["CNPJ da Revenda"].str.replace(r"\D", "", regex=True)
        df = pd.DataFrame(
            {
                "id": cnpj + "-" + raw["Produto"].str.replace(" ", "_"),
                "title": raw["Produto"] + " - " + raw["Revenda"]
                + " (" + raw["Municipio"] + "/" + raw["Estado - Sigla"] + ")",
                "price": parse_price(raw["Valor de Venda"]),
                "currency_id": "BRL",
            }
        ).astype(OUTPUT_DTYPES)
        collected_at = pd.to_datetime(raw["Data da Coleta"], format="%d/%m/%Y")

        # A tabela prices guarda só o preço atual de cada posto e produto:
        # fica a coleta mais recente de cada id.
        df = df.loc[collected_at.sort_values(kind="stable").index]
        df = df.drop_duplicates("id", keep="last").reset_index(drop=True)
        df["extracted_at"] = pd.Timestamp(extracted_at).tz_convert("UTC")

        logger.info(f"Transformação concluída: {len(df)} produtos.")
        return df
    except Exception as e:
        logger.error(f"Erro ao converter dados: {e}")
        raise
