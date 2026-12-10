"""Отмечаем успешный dbt build и освобождаем незавершённый запуск."""
import argparse
from load_snapshot import connect


def complete(conn, snapshot, owner=None):
    owner=owner or None
    sid=snapshot
    with conn:
        with conn.cursor() as cur:
            cur.execute('select snapshot_id,owner from stg.pipeline_state where singleton for update')
            row = cur.fetchone()
            sid = row[0]
            if owner is not None and row[1] != owner:
                raise ValueError('Завершить обработку может только владелец текущего запуска')
            cur.execute('select snapshot_id from stg.current_batch')
            if cur.fetchone()[0]!=sid:raise ValueError('Пакет уже не является текущим')
            cur.execute('update stg.batches set built_at=clock_timestamp() where snapshot_id=%s',(sid,))
            cur.execute('update stg.pipeline_state set snapshot_id=null,owner=null,started_at=null where singleton')
    print(f'{sid}: dbt build завершён, built_at заполнено, запуск освобождён')


def main():
    p=argparse.ArgumentParser();p.add_argument('snapshot')
    p.add_argument('--run-id');a=p.parse_args();conn=connect()
    try:
        conn.autocommit=True
        with conn.cursor() as cur:cur.execute('select pg_advisory_lock(30003)')
        conn.autocommit=False;complete(conn,a.snapshot,a.run_id)
    finally:conn.close()

if __name__=='__main__':main()



