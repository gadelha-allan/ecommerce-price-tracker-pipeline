from datetime import datetime, timezone

import pytest
import requests
from tenacity import wait_none

from src import extract
from src.extract import build_url, dataset_name, fetch_data, get_datasets


@pytest.fixture(autouse=True)
def sem_espera_no_retry(monkeypatch):
    monkeypatch.setattr(extract._download.retry, "wait", wait_none())


def _response(text="", status=200):
    response = requests.Response()
    response.status_code = status
    response._content = text.encode("utf-8")
    return response


def test_fetch_data_sucesso(mocker):
    mock_get = mocker.patch(
        "requests.get", return_value=_response("Produto;Valor de Venda\nGASOLINA;5,89\n")
    )

    data = fetch_data("gasolina-etanol")

    assert "GASOLINA;5,89" in data
    mock_get.assert_called_once_with(build_url("gasolina-etanol"), timeout=60)


def test_fetch_data_remove_bom(mocker):
    mocker.patch("requests.get", return_value=_response("﻿Produto\nGLP\n"))

    assert fetch_data("glp").startswith("Produto")


def test_fetch_data_nao_repete_erro_4xx(mocker):
    mock_get = mocker.patch("requests.get", return_value=_response(status=404))

    with pytest.raises(requests.exceptions.HTTPError):
        fetch_data("glp")
    assert mock_get.call_count == 1


def test_fetch_data_repete_5xx_ate_conseguir(mocker):
    mock_get = mocker.patch(
        "requests.get",
        side_effect=[_response(status=503), requests.ConnectionError("reset"), _response("ok")],
    )

    assert fetch_data("glp") == "ok"
    assert mock_get.call_count == 3


def test_fetch_data_desiste_depois_do_limite(mocker):
    mock_get = mocker.patch("requests.get", side_effect=requests.Timeout("lento"))

    with pytest.raises(requests.Timeout):
        fetch_data("glp")
    assert mock_get.call_count == extract.MAX_ATTEMPTS


def test_get_datasets_padrao(monkeypatch):
    monkeypatch.delenv("ANP_DATASETS", raising=False)

    assert get_datasets() == ["gasolina-etanol", "diesel-gnv", "glp"]


def test_get_datasets_configuravel(monkeypatch):
    monkeypatch.setenv("ANP_DATASETS", " glp , https://exemplo.gov.br/11-glp.csv ,")

    assert get_datasets() == ["glp", "https://exemplo.gov.br/11-glp.csv"]


def test_build_url_aceita_url_completa():
    url = "https://exemplo.gov.br/arquivos/2026/11-gasolina-etanol.csv"

    assert build_url(url) == url
    assert dataset_name(url) == "11-gasolina-etanol"
    assert build_url("glp").endswith("/ultimas-4-semanas-glp.csv")


def test_upload_to_s3_usa_endpoint_do_ambiente(mocker, monkeypatch):
    monkeypatch.setenv("MINIO_ENDPOINT", "http://minio:9000")
    client = mocker.patch("boto3.client")

    extract.upload_to_s3("a;b\n", "glp", datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc))

    assert client.call_args.kwargs["endpoint_url"] == "http://minio:9000"
    put = client.return_value.put_object.call_args.kwargs
    assert put["Bucket"] == "bronze"
    assert put["Key"] == "anp_glp_20261201T030000Z.csv"
