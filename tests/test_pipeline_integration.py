"""Pipeline de ponta a ponta: CSV da ANP (fixture) -> MinIO -> Postgres.

O download é simulado; MinIO e Postgres são reais. Depois deste teste o CI roda
dbt build sobre a tabela price_snapshots carregada aqui.
"""

import os

import boto3
import pytest
from sqlalchemy import text

import main
from src.load import get_engine

pytestmark = pytest.mark.integration


def test_run_pipeline_grava_bronze_e_snapshots(mocker, monkeypatch, anp_csv):
    monkeypatch.setenv("ANP_DATASETS", "amostra")
    response = mocker.Mock(text=anp_csv, status_code=200)
    response.raise_for_status.return_value = None
    mocker.patch("requests.get", return_value=response)

    stats = main.run_pipeline()

    assert stats["snapshots"] == 15
    assert stats["inserted"] + stats["updated"] == 15

    s3 = boto3.client(
        "s3",
        endpoint_url=os.getenv("MINIO_ENDPOINT", "http://localhost:9000"),
        aws_access_key_id=os.getenv("MINIO_USER", "admin"),
        aws_secret_access_key=os.getenv("MINIO_PASS", "admin123"),
    )
    keys = [obj["Key"] for obj in s3.list_objects_v2(Bucket="bronze")["Contents"]]
    assert any(key.startswith("anp_amostra_") for key in keys)

    with get_engine().connect() as connection:
        total = connection.execute(
            text("SELECT count(*) FROM price_snapshots WHERE station_cnpj LIKE '1111%'")
        ).scalar()
    assert total == 6
