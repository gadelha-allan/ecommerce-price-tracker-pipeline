import logging
from datetime import UTC, datetime

import pandas as pd

from src.extract import dataset_name, fetch_data, get_datasets, upload_to_s3
from src.load import load_to_postgres
from src.transform import transform_data

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


def run_pipeline():
    # Um único instante em UTC para toda a execução: todas as linhas e todos os
    # arquivos do Data Lake desta rodada carregam o mesmo extracted_at.
    extracted_at = datetime.now(UTC)
    try:
        frames = []
        for dataset in get_datasets():
            logging.info(f"--- Extração e Data Lake: {dataset_name(dataset)} ---")
            raw_csv = fetch_data(dataset)
            upload_to_s3(raw_csv, dataset, extracted_at)

            logging.info(f"--- Transformação: {dataset_name(dataset)} ---")
            frames.append(transform_data(raw_csv, extracted_at))

        logging.info("--- Carga Idempotente ---")
        snapshots = pd.concat(frames, ignore_index=True)
        stats = load_to_postgres(snapshots)

        logging.info("Pipeline finalizado com sucesso!")
        return {"snapshots": len(snapshots), **stats}

    except Exception as e:
        logging.error(f"Falha crítica na execução do pipeline: {e}")
        raise


if __name__ == "__main__":
    run_pipeline()
