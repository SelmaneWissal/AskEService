from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipeline.indexing.indexer import embed_and_index
from pipeline.scraping.scraper import scrape
from pipeline.storage.database import init_db
from pipeline.transform.chunker import chunk_all
from pipeline.transform.cleaner import clean_all

with DAG(
    dag_id="askeservice_pipeline",
    description="Collecte, nettoyage et découpage des pages de l'e-service cible.",
    schedule="@weekly",
    start_date=datetime(2026, 11, 15),
    catchup=False,
    max_active_runs=1,
    tags=["askeservice", "pipeline"],
) as dag:
    scrape_pages = PythonOperator(task_id="scrape_pages", python_callable=scrape)
    init_database = PythonOperator(task_id="init_database", python_callable=init_db)
    clean_pages = PythonOperator(task_id="clean_pages", python_callable=clean_all)
    chunk_pages = PythonOperator(task_id="chunk_text", python_callable=chunk_all)
    embed_pages = PythonOperator(task_id="embed_and_index", python_callable=embed_and_index)

    scrape_pages >> init_database >> clean_pages >> chunk_pages >> embed_pages
