"""Создаёт бакет landing-zone при старте. Повторный запуск безопасен."""
import os
import boto3
from botocore.exceptions import ClientError

s3 = boto3.client(
    "s3",
    endpoint_url=os.environ.get("S3_ENDPOINT", "http://minio:9000"),
    aws_access_key_id=os.environ["MINIO_ROOT_USER"],
    aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
)
bucket = os.environ.get("S3_BUCKET", "landing-zone")
try:
    s3.head_bucket(Bucket=bucket)
    print(f"Bucket exists: {bucket}")
except ClientError as e:
    if e.response["Error"]["Code"] not in ("404", "NoSuchBucket"):
        raise
    s3.create_bucket(Bucket=bucket)
    print(f"Bucket created: {bucket}")
print("Buckets:", [b["Name"] for b in s3.list_buckets()["Buckets"]])
