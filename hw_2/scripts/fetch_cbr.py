import argparse
import hashlib
import json
import os

import boto3
import requests
from psycopg2.extras import execute_values

from load_snapshot import connect

CBR_URL = "https://www.cbr-xml-daily.ru/daily_json.js"
SAMPLE_DIR = "/app/sample_data"

def load_payload(batch_date: str) -> dict:
    sample = os.path.join(SAMPLE_DIR, f"cbr_{batch_date}.json")
    if os.path.exists(sample):
        with open(sample, encoding="utf-8") as f:
            return json.load(f)
    return requests.get(CBR_URL, timeout=30).json()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("batch_date")
    p.add_argument("--run-id", default=None)
    args = p.parse_args()

    payload = load_payload(args.batch_date)
    record_date = payload["Date"][:10]
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    sha = hashlib.sha256(body).hexdigest()

    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
    )
    s3.put_object(Bucket=os.environ["S3_BUCKET"], Key=f"cbr/{record_date}.json", Body=body)

    rows = [
        (record_date, v["CharCode"], v["Name"], str(v["Nominal"]), str(v["Value"]))
        for v in payload["Valute"].values()
    ]
    owner = args.run_id or f"manual:{args.batch_date}"

    conn = connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("select owner from stg.pipeline_state where singleton for update")
            active = cur.fetchone()[0]
            if active and active != owner:
                raise ValueError(f"Незавершён {active}")

            cur.execute(
                """
                insert into stg.batches(snapshot_id, as_of, manifest_sha256)
                values (%s, now(), %s)
                on conflict (snapshot_id) do nothing
                """,
                (record_date, sha),
            )

            execute_values(
                cur,
                """
                insert into stg.cbr_rates
                    (snapshot_id, record_date, currency_code, currency_name, nominal, value)
                values %s
                on conflict (snapshot_id, record_date, currency_code) do update
                set value = excluded.value, nominal = excluded.nominal
                """,
                [(record_date,) + r for r in rows],
            )

            cur.execute(
                """
                insert into stg.current_batch(singleton, snapshot_id) values (true, %s)
                on conflict (singleton) do update set snapshot_id = excluded.snapshot_id
                """,
                (record_date,),
            )

            cur.execute(
                """
                update stg.pipeline_state
                set snapshot_id=%s, owner=%s, started_at=now() where singleton
                """,
                (record_date, owner),
            )
        print(f"{record_date}: {len(rows)} валют в stg.cbr_rates")
    finally:
        conn.close()

if __name__ == "__main__":
    main()
