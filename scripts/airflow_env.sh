# Environment for running Airflow from this project.
# Usage (from the project folder):   source scripts/airflow_env.sh
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"

export AIRFLOW_HOME="$PROJECT_DIR/airflow_home"          # airflow.cfg, airflow.db, logs/
export AIRFLOW__CORE__DAGS_FOLDER="$PROJECT_DIR"          # airflow_dag.py lives in the project root
export AIRFLOW__CORE__LOAD_EXAMPLES=False                 # hide the ~50 example DAGs
export AIRFLOW__CORE__DAGS_ARE_PAUSED_AT_CREATION=False
export AIRFLOW__API__PORT=8080
# use the project virtualenv (standalone starts its components as separate "airflow" processes)
export PATH="$PROJECT_DIR/.venv/bin:$PATH"
export PYTHONPATH="$PROJECT_DIR${PYTHONPATH:+:$PYTHONPATH}"  # so "from src import ..." works in tasks

# macOS only: Airflow forks worker processes; without these two variables
# forked processes can crash (Objective-C fork safety) or hang on proxy lookup.
export OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES
export no_proxy="*"

echo "AIRFLOW_HOME=$AIRFLOW_HOME"
echo "DAGS_FOLDER=$AIRFLOW__CORE__DAGS_FOLDER"
