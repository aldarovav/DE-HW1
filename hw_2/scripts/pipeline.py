"""Последовательно публикуем срез и строим все модели/snapshots/data tests."""
import argparse
import subprocess
from pathlib import Path
from load_snapshot import connect, load
from mark_complete import complete

parser = argparse.ArgumentParser()
parser.add_argument("snapshot", choices=[f"snapshot_{i:03}" for i in range(1, 4)])
args = parser.parse_args()
conn = connect()
try:
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("select pg_try_advisory_lock(30003)")
        if not cur.fetchone()[0]:
            raise RuntimeError("Другой pipeline уже работает")
    conn.autocommit = False
    snapshot_id = load(Path("/app/data") / args.snapshot, conn)
    # ref/source задают зависимости: build выполняет модели, snapshots и проверки.
    subprocess.run(["dbt", "build", "--profiles-dir", "/app/dbt"], check=True)
    complete(conn,args.snapshot)
    print(f"ГОТОВО: {args.snapshot}. STG → ODS → DDS → DM построены и проверены.")
finally:
    conn.close()  # Освобождаем session-level блокировку даже при ошибке dbt.
