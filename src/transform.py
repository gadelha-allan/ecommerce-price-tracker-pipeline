import io
import logging
from datetime import datetime

import pandas as pd

logger = logging.getLogger(__name__)


def transform_data(raw_csv):
    try:
        df = pd.read_csv(io.StringIO(raw_csv), sep=";", dtype=str)

        cnpj = df["CNPJ da Revenda"].str.replace(r"\D", "", regex=True)
        df["id"] = cnpj + "-" + df["Produto"].str.strip().str.replace(" ", "_")
        df["title"] = (
            df["Produto"].str.strip() + " - " + df["Revenda"].str.strip()
            + " (" + df["Municipio"].str.strip() + "/" + df["Estado - Sigla"].str.strip() + ")"
        )
        df["price"] = pd.to_numeric(df["Valor de Venda"].str.replace(",", "."), errors="coerce")
        df["currency_id"] = "BRL"
        df["permalink"] = None
        df["collected_at"] = pd.to_datetime(df["Data da Coleta"], format="%d/%m/%Y")

        # A tabela prices guarda só o preço atual de cada posto e produto:
        # fica a coleta mais recente de cada id.
        df = df.sort_values("collected_at").drop_duplicates("id", keep="last")
        df = df[["id", "title", "price", "currency_id", "permalink"]].copy()
        df["extracted_at"] = datetime.now()

        logger.info(f"Conversão para DataFrame concluída: {len(df)} produtos.")
        return df
    except Exception as e:
        logger.error(f"Erro ao converter dados: {e}")
        raise
