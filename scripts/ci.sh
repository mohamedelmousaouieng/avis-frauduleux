#!/usr/bin/env bash
# Les contrôles de GitHub Actions, rejoués à l'identique par « make test ».
set -euo pipefail
export AIRFLOW_HOME=$(mktemp -d) AIRFLOW__CORE__LOAD_EXAMPLES=false PYTHONPATH="$PWD" PYTHONWARNINGS=ignore
echo "== ruff" && ruff check .
echo "== données : Pandera sur l'échantillon" && python -m avis.schema tests/echantillon.parquet
echo "== tests et import des DAG" && pytest -q
echo "== quality gate sur 3 000 avis" && python -m avis.gate --ci
