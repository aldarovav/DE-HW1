"""Переключаем отдельную учебную проверку, не меняя исходные JSON и историю."""
import argparse
from load_snapshot import connect
p=argparse.ArgumentParser();p.add_argument('mode',choices=['on','off','status']);a=p.parse_args()
conn=connect()
try:
    with conn:
        with conn.cursor() as cur:
            if a.mode!='status':
                cur.execute('update stg.demo_control set fail_dbt_check=%s where singleton',(a.mode=='on',))
            cur.execute('select fail_dbt_check from stg.demo_control');print('fail_dbt_check =',cur.fetchone()[0])
finally:conn.close()
