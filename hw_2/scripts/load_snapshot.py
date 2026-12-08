"""Проверяем JSON-пакет с массивами продуктов, архивируем исходники, загружаем текстовые строки STG."""
import argparse
import hashlib
import json
import os
from datetime import date, datetime
from pathlib import Path

import boto3
import psycopg2
from botocore.exceptions import ClientError
from psycopg2.extras import Json, execute_values

TABLES = {
    'calendar': ['promo_id','product_id','promo_name','status','retailer_id','start_date','end_date',
                 'mechanic_id','discount_percent','bundle_size','last_modified_date'],
    'products': ['product_id','name','category','brand'],
    'retailers': ['retailer_id','name','region'],
    'mechanics': ['mechanic_id','name','min_products'],
}

def digest(blob):
    return hashlib.sha256(blob).hexdigest()

def connect():
    return psycopg2.connect(host=os.environ['POSTGRES_HOST'],user=os.environ['POSTGRES_USER'],
        password=os.environ['POSTGRES_PASSWORD'],dbname=os.environ['POSTGRES_DB'])

def validate(folder):
    blob=(folder/'manifest.json').read_bytes(); manifest=json.loads(blob)
    if manifest.get('mode')!='full' or manifest.get('complete') is not True:
        raise ValueError('Нужен полный пакет календаря')
    sid,stamp=manifest['snapshot_id'],manifest['as_of']
    if sid!=f'calendar_{folder.name[-3:]}':raise ValueError('Несогласованный snapshot_id')
    datetime.fromisoformat(stamp.replace('Z','+00:00'))
    if set(manifest['files'])!={f'{name}.json' for name in TABLES}:raise ValueError('Неполный набор файлов')
    blobs={'manifest.json':blob};docs={}
    for name,fields in TABLES.items():
        filename=f'{name}.json';data=(folder/filename).read_bytes();doc=json.loads(data);rows=doc['records']
        meta=manifest['files'][filename]
        if doc['snapshot_id']!=sid or doc['as_of']!=stamp or digest(data)!=meta['sha256'] or len(rows)!=meta['count']:
            raise ValueError(f'Проверка manifest не пройдена: {filename}')
        if name=='calendar':
            # Состав одного промо приходит массивом. Разворачиваем его обычным циклом Python.
            if not rows or len({r['promo_id'] for r in rows})!=len(rows):
                raise ValueError('Пустой календарь или дубли promo_id')
            flat=[]
            for promo in rows:
                items=promo.get('products')
                if not isinstance(items,list) or not items or any(not isinstance(v,str) or not v for v in items):
                    raise ValueError('products должен быть непустым массивом идентификаторов')
                if len(set(items))!=len(items):raise ValueError('Дубли продуктов внутри промо')
                for product_id in items:
                    flat.append({**{k:v for k,v in promo.items() if k!='products'},
                                 'product_id':product_id,'bundle_size':str(len(items))})
            rows=flat
        if not rows or any(any(not isinstance(row.get(f),str) or not row[f] for f in fields) for row in rows):
            raise ValueError(f'Ожидаются непустые текстовые поля: {filename}')
        keys=[(x['promo_id'],x['product_id']) if name=='calendar' else x[fields[0]] for x in rows]
        if len(set(keys))!=len(keys):raise ValueError(f'Дубли ключей: {filename}')
        blobs[filename]=data;docs[name]=rows
    products={x['product_id'] for x in docs['products']};retailers={x['retailer_id'] for x in docs['retailers']}
    mechanics={x['mechanic_id'] for x in docs['mechanics']};groups={}
    for row in docs['calendar']:
        if row['product_id'] not in products or row['retailer_id'] not in retailers or row['mechanic_id'] not in mechanics:
            raise ValueError('Нет ссылки в справочнике')
        if row['status'] not in {'planned','approved','cancelled'}:raise ValueError('Неизвестный статус')
        if date.fromisoformat(row['start_date'])>date.fromisoformat(row['end_date']):raise ValueError('Неверный период')
        if not 0<=float(row['discount_percent'])<=100:raise ValueError('Неверный процент')
        if datetime.fromisoformat(row['last_modified_date'].replace('Z','+00:00'))>datetime.fromisoformat(stamp.replace('Z','+00:00')):
            raise ValueError('Изменение источника позже as_of')
        groups.setdefault(row['promo_id'],[]).append(row)
    for rows in groups.values():
        header={tuple((k,v) for k,v in row.items() if k!='product_id') for row in rows}
        expected={'M01':3,'M02':2,'M03':1}[rows[0]['mechanic_id']]
        if len(header)!=1 or int(rows[0]['bundle_size'])!=len(rows) or len(rows)!=expected:
            raise ValueError('Несогласованный заголовок/размер механики промо')
    return manifest,blobs,docs

def archive(blobs,sid):
    # Подключаемся к MinIO и сохраняем неизменяемые исходные файлы.
    s3=boto3.client('s3',endpoint_url=os.environ['S3_ENDPOINT'],aws_access_key_id=os.environ['MINIO_ROOT_USER'],aws_secret_access_key=os.environ['MINIO_ROOT_PASSWORD'])
    bucket=os.environ['S3_BUCKET']
    try:s3.head_bucket(Bucket=bucket)
    except ClientError as e:
        if str(e.response['Error']['Code']) not in {'404','NoSuchBucket'}:raise
        s3.create_bucket(Bucket=bucket)
    objects={f'marketing/{sid}/{n}':b for n,b in blobs.items()}
    for key,data in objects.items():
        try:old=s3.get_object(Bucket=bucket,Key=key)['Body'].read()
        except ClientError as e:
            if e.response['Error']['Code']!='NoSuchKey':raise
            old=None
        if old is not None and old!=data:raise ValueError(f'Архив {key} уже имеет другое содержимое')
        if old is None:s3.put_object(Bucket=bucket,Key=key,Body=data)

def load(folder,conn,owner=None):
    manifest,blobs,docs=validate(folder);sid=manifest['snapshot_id'];sha=digest(blobs['manifest.json'])
    owner=owner or f'manual:{folder.name}'
    with conn:
        with conn.cursor() as cur:
            # Блокируем управляющую строку до завершения транзакции приёма.
            cur.execute('select owner from stg.pipeline_state where singleton for update')
            active=cur.fetchone()[0]
            if active is not None and active!=owner:
                raise ValueError(f'Незавершён запуск {active}. Исправьте его и повторите задачи, не запускайте следующий пакет')
            cur.execute('select snapshot_id from stg.current_batch');current=cur.fetchone()
            if current and current[0]!=sid:
                cur.execute('select built_at from stg.batches where snapshot_id=%s',(current[0],))
                if cur.fetchone()[0] is None:raise ValueError('Сначала завершите pipeline текущего пакета')
            cur.execute('select manifest_sha256 from stg.batches where snapshot_id=%s',(sid,));existing=cur.fetchone()
            if existing and (existing[0]!=sha or not current or current[0]!=sid):raise ValueError('Изменённый/устаревший пакет запрещён')
            if not existing:
                expected=f"calendar_{(int(current[0][-3:])+1) if current else 1:03}"
                if sid!=expected:raise ValueError(f'Следующий пакет должен быть {expected}, получен {sid}')
                cur.execute('select max(as_of) from stg.batches');latest=cur.fetchone()[0]
                if latest and datetime.fromisoformat(manifest['as_of'].replace('Z','+00:00'))<=latest:raise ValueError('Нарушен порядок as_of')
            # Архив публикуем до указателя STG. Ошибка SQL может оставить только безопасную архивную копию.
            archive(blobs,sid)
            if existing:
                cur.execute('update stg.batches set built_at=null where snapshot_id=%s',(sid,))
                cur.execute('update stg.pipeline_state set snapshot_id=%s,owner=%s,started_at=clock_timestamp() where singleton',(sid,owner))
                print(f'{sid}: повтор, вход STG сохранён');return sid
            cur.execute('insert into stg.batches(snapshot_id,as_of,manifest_sha256) values(%s,%s,%s)',(sid,manifest['as_of'],sha))
            for name,fields in TABLES.items():
                cur.execute('insert into stg.documents values(%s,%s,%s)',(sid,name+'.json',Json(json.loads(blobs[name+'.json']))))
                values=[(sid,)+tuple(row[k] for k in fields) for row in docs[name]]
                execute_values(cur,f"insert into stg.{name} (snapshot_id,{','.join(fields)}) values %s",values,page_size=1000)
            cur.execute('insert into stg.current_batch values(true,%s) on conflict(singleton) do update set snapshot_id=excluded.snapshot_id',(sid,))
            cur.execute('update stg.pipeline_state set snapshot_id=%s,owner=%s,started_at=clock_timestamp() where singleton',(sid,owner))
            # Обновляем статистику PostgreSQL после пакетной вставки.
            for table in ['batches','calendar','products','retailers','mechanics']:
                cur.execute(f'analyze stg.{table}')
    print(f'{sid}: {len(docs["calendar"])} плоских строк календаря загружено в STG')
    return sid

def main():
    p=argparse.ArgumentParser();p.add_argument('snapshot',choices=[f'snapshot_{i:03}' for i in range(1,4)]);p.add_argument('--run-id');a=p.parse_args();conn=connect()
    try:
        conn.autocommit=True
        with conn.cursor() as cur:cur.execute('select pg_advisory_lock(30003)')
        conn.autocommit=False;load(Path('/app/data')/a.snapshot,conn,owner=a.run_id)
    finally:conn.close()
if __name__=='__main__':main()
