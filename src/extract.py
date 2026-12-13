import logging
import os

import boto3
import requests
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

logger = logging.getLogger(__name__)

# A busca pública do Mercado Livre passou a exigir OAuth (403 sem token), então a
# fonte agora é a série de preços de combustíveis da ANP: dados abertos, sem
# autenticação, com o preço de cada posto e produto coletado semana a semana.
ANP_BASE_URL = (
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/arquivos/shpc/qus"
)
ANP_DATASETS = ("gasolina-etanol", "diesel-gnv", "glp")
MAX_ATTEMPTS = int(os.getenv("ANP_MAX_ATTEMPTS", "4"))


def build_url(dataset):
    """Nome de dataset vira a URL das últimas 4 semanas; URL completa passa direto.

    Aceitar URLs permite carregar os arquivos mensais da série histórica
    (backfill) com o mesmo pipeline.
    """
    if dataset.startswith(("http://", "https://")):
        return dataset
    return f"{ANP_BASE_URL}/ultimas-4-semanas-{dataset}.csv"


def get_datasets():
    """Lê ANP_DATASETS (lista separada por vírgula); o padrão são os três datasets."""
    configured = os.getenv("ANP_DATASETS", "")
    datasets = [item.strip() for item in configured.split(",") if item.strip()]
    return datasets or list(ANP_DATASETS)


def dataset_name(dataset):
    """Nome curto usado nos logs e na chave do Data Lake."""
    return dataset.rstrip("/").rsplit("/", 1)[-1].removesuffix(".csv")


def _is_retryable(exc):
    """Repete falhas transitórias: rede, timeout, 429 e 5xx. 4xx falha na hora."""
    if isinstance(exc, (requests.ConnectionError, requests.Timeout)):
        return True
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        status = exc.response.status_code
        return status == 429 or status >= 500
    return False


@retry(
    retry=retry_if_exception(_is_retryable),
    stop=stop_after_attempt(MAX_ATTEMPTS),
    wait=wait_exponential(multiplier=2, min=2, max=60),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True,
)
def _download(url):
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response


def fetch_data(dataset="gasolina-etanol"):
    url = build_url(dataset)
    try:
        response = _download(url)
    except requests.exceptions.RequestException as e:
        logger.error(f"Falha ao baixar o dataset {dataset} da ANP: {e}")
        raise

    # O CSV da ANP vem em UTF-8 com BOM e separado por ponto e vírgula.
    response.encoding = "utf-8-sig"
    text = response.text
    logger.info(f"Dataset {dataset_name(dataset)} extraído: {text.count(chr(10))} linhas.")
    return text


def upload_to_s3(data, dataset, extracted_at, bucket_name="bronze", file_prefix="anp_"):
    s3_client = boto3.client(
        "s3",
        endpoint_url=os.getenv("MINIO_ENDPOINT", "http://localhost:9000"),
        aws_access_key_id=os.getenv("MINIO_USER", "admin"),
        aws_secret_access_key=os.getenv("MINIO_PASS", "admin123"),
    )

    try:
        s3_client.create_bucket(Bucket=bucket_name)
    except s3_client.exceptions.BucketAlreadyOwnedByYou:
        pass

    stamp = extracted_at.strftime("%Y%m%dT%H%M%SZ")
    file_name = f"{file_prefix}{dataset_name(dataset)}_{stamp}.csv"

    try:
        s3_client.put_object(Bucket=bucket_name, Key=file_name, Body=data.encode("utf-8"))
        logger.info(f"Dados brutos salvos com sucesso no Data Lake: {bucket_name}/{file_name}")
    except Exception as e:
        logger.error(f"Erro ao salvar no Data Lake: {e}")
        raise
