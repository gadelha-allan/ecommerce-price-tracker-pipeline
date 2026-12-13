import pytest
import requests

from src.extract import build_url, fetch_data


def test_fetch_data_sucesso(mocker):
    mock_response = mocker.Mock()
    mock_response.text = "Produto;Valor de Venda\nGASOLINA;5,89\n"
    mock_response.raise_for_status.return_value = None
    mock_get = mocker.patch("requests.get", return_value=mock_response)

    data = fetch_data("gasolina-etanol")

    assert "GASOLINA;5,89" in data
    mock_get.assert_called_once_with(build_url("gasolina-etanol"), timeout=60)


def test_fetch_data_propaga_erro_http(mocker):
    mock_response = mocker.Mock()
    mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError("404")
    mocker.patch("requests.get", return_value=mock_response)

    with pytest.raises(requests.exceptions.HTTPError):
        fetch_data("glp")
