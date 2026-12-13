import os
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def anp_csv():
    """Amostra no formato real da ANP: 16 linhas, 1 coleta duplicada e 1 preço vazio."""
    return (FIXTURES / "anp_sample.csv").read_text(encoding="utf-8-sig")


def pytest_collection_modifyitems(config, items):
    if os.getenv("RUN_INTEGRATION_TESTS") == "1":
        return
    skip = pytest.mark.skip(
        reason="teste de integração: defina RUN_INTEGRATION_TESTS=1 com Postgres e MinIO no ar"
    )
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)
