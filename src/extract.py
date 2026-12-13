import logging
import os
from datetime import datetime

import boto3
import requests

logger = logging.getLogger(__name__)

# A busca pública do Mercado Livre passou a exigir OAuth (403 sem token), então a
# fonte agora é a série de preços de combustíveis da ANP: dados abertos, sem
# autenticação, com o preço de cada posto e produto coletado semana a semana.
ANP_BASE_URL = (
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/shpc/qus"
)
ANP_DATASETS = ("gasolina-etanol", "diesel-gnv", "glp")


def build_url(dataset):
    return f"{ANP_BASE_URL}/ultimas-4-semanas-{dataset}.csv"


def fetch_data(dataset="gasolina-etanol"):
    url = build_url(dataset)
    try:
        response = requests.get(url, timeout=60)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        logger.error(f"Falha ao baixar o dataset {dataset} da ANP: {e}")
        raise

    # O CSV da ANP vem em UTF-8 com BOM e separado por ponto e vírgula.
    response.encoding = "utf-8-sig"
    text = response.text
    logger.info(f"Dataset {dataset} extraído: {text.count(chr(10))} linhas.")
    return text


def upload_to_s3(data, dataset, bucket_name="bronze", file_prefix="anp_"):
    s3_client = boto3.client(
        "s3",
        endpoint_url="http://localhost:9000",
        aws_access_key_id=os.getenv("MINIO_USER", "admin"),
        aws_secret_access_key=os.getenv("MINIO_PASS", "admin123"),
    )

    try:
        s3_client.create_bucket(Bucket=bucket_name)
    except s3_client.exceptions.BucketAlreadyOwnedByYou:
        pass

    file_name = f"{file_prefix}{dataset}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

    try:
        s3_client.put_object(Bucket=bucket_name, Key=file_name, Body=data.encode("utf-8"))
        logger.info(f"Dados brutos salvos com sucesso no Data Lake: {bucket_name}/{file_name}")
    except Exception as e:
        logger.error(f"Erro ao salvar no Data Lake: {e}")
        raise
