"""Copy the Airflow task logs of one DAG run into results/airflow_logs/ (raw JSON + readable text).

    python scripts/export_airflow_logs.py scheduled__2026-12-13T00:00:00+00:00
"""
import json
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_ROOT = PROJECT_ROOT / "airflow_home" / "logs" / "dag_id=jamendo_albums_pipeline"
OUT_DIR = PROJECT_ROOT / "results" / "airflow_logs"
TASKS = ["scrape_albums", "clean_albums", "load_to_sqlite"]


def readable(line: str) -> str:
    try:
        record = json.loads(line)
    except json.JSONDecodeError:
        return line.rstrip()
    return f"{record.get('timestamp', '')[:19]} | {record.get('level', ''):<7} | {record.get('logger', '')} | {record.get('event', '')}"


def main(run_id: str) -> None:
    safe_run = run_id.replace(":", "-").replace("+", "_")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for number, task in enumerate(TASKS, start=1):
        attempts = sorted((LOG_ROOT / f"run_id={run_id}" / f"task_id={task}").glob("attempt=*.log"))
        for log_file in attempts:
            stem = f"{safe_run}__{number}_{task}__{log_file.stem}"
            shutil.copy(log_file, OUT_DIR / f"{stem}.json.log")
            lines = [readable(line) for line in log_file.read_text().splitlines()]
            (OUT_DIR / f"{stem}.txt").write_text("\n".join(lines) + "\n")
            print("exported", stem)


if __name__ == "__main__":
    main(sys.argv[1])
