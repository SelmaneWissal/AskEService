FROM apache/airflow:2.10.4-python3.11

USER airflow

COPY --chown=airflow:root requirements/pipeline.txt requirements/rag.txt /tmp/requirements/
RUN pip install --no-cache-dir -r /tmp/requirements/pipeline.txt \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.4/constraints-3.11.txt"
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir -r /tmp/requirements/rag.txt
