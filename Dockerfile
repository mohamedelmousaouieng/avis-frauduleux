# Une seule image pour le générateur, Spark, Airflow, MLflow et l'entraînement :
# la version de scikit-learn est donc la même à l'entraînement et en production.
FROM python:3.12-slim-trixie

RUN apt-get update \
 && apt-get install -y --no-install-recommends openjdk-21-jre-headless git procps curl \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir uv \
 && uv pip install --system --no-cache -r /tmp/requirements.txt

# Sans fichiers .pyc, chaque commande recompile MLflow, Evidently et Airflow : 11 s au lieu de 3 pour un import.
RUN python -m compileall -q -j 0 /usr/local/lib/python3.12/site-packages || true

# Connecteur Kafka résolu à la construction, jamais au lancement.
# Seuls les jars absents de pyspark sont copiés.
ARG CONNECTEUR=org.apache.spark:spark-sql-kafka-0-10_2.13:4.2.1
RUN JARS="$(python -c 'import pyspark, os; print(os.path.join(os.path.dirname(pyspark.__file__), "jars"))')" \
 && echo 'print("connecteur résolu")' > /tmp/vide.py \
 && spark-submit --packages "$CONNECTEUR" --conf spark.jars.ivy=/tmp/ivy /tmp/vide.py \
 && cp /tmp/ivy/jars/*kafka* /tmp/ivy/jars/*commons-pool2* "$JARS"/ \
 && rm -rf /tmp/ivy /tmp/vide.py

# Même identifiant que l'utilisateur de l'hôte : les fichiers écrits dans /app lui appartiennent.
ARG UID=1000
RUN useradd --uid "$UID" --create-home avis \
 && mkdir -p /etat /stockage /artefacts /opt/airflow \
 && chown avis /etat /stockage /artefacts /opt/airflow \
 && git config --system --add safe.directory /app

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app TZ=UTC \
    PYSPARK_PYTHON=/usr/local/bin/python PYSPARK_DRIVER_PYTHON=/usr/local/bin/python \
    AIRFLOW_HOME=/opt/airflow GIT_PYTHON_REFRESH=quiet
USER avis
WORKDIR /app
