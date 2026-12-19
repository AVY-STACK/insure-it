"""Local stack only: create the files bucket on the S3 stand-in (what `mc` did for MinIO). Safe to rerun."""

import os
import time

import boto3
from botocore.exceptions import BotoCoreError, ClientError

ENDPOINT = os.environ.get("S3_ENDPOINT", "http://minio:9000")
BUCKET = os.environ.get("S3_BUCKET", "insureit-files")
ORIGIN = os.environ.get("APP_ORIGIN", "http://localhost:5173")

s3 = boto3.client(
    "s3", endpoint_url=ENDPOINT, region_name="ap-south-1", aws_access_key_id="local", aws_secret_access_key="local"
)
for _ in range(30):
    try:
        s3.list_buckets()
        break
    except (BotoCoreError, ClientError):
        time.sleep(2)
else:
    raise SystemExit("S3 stand-in did not answer")
try:
    s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
except ClientError as exc:
    if exc.response["Error"]["Code"] not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
        raise
s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
s3.put_bucket_cors(
    Bucket=BUCKET,
    CORSConfiguration={
        "CORSRules": [
            {"AllowedOrigins": [ORIGIN], "AllowedMethods": ["GET", "PUT"], "AllowedHeaders": ["*"], "ExposeHeaders": ["ETag"]}
        ]
    },
)
s3.put_bucket_lifecycle_configuration(
    Bucket=BUCKET,
    LifecycleConfiguration={
        "Rules": [{"ID": "quarantine-expiry", "Status": "Enabled", "Filter": {"Prefix": "quarantine/"}, "Expiration": {"Days": 1}}]
    },
)
print(f"bucket {BUCKET} ready")
