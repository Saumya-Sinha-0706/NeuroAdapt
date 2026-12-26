from os import environ

import boto3
from botocore.config import Config

from neuroadapt.pdf import MAX_PDF_BYTES, InvalidPDF


def s3_client():
    endpoint = environ.get("S3_ENDPOINT_URL")
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        config=Config(s3={"addressing_style": "path"}) if endpoint else None,
    )


def get_object(key: str, etag: str | None = None):
    options = {"IfMatch": etag} if etag else {}
    return s3_client().get_object(Bucket=environ["S3_BUCKET"], Key=key, **options)


def put_object(key: str, content, content_type: str) -> str:
    result = s3_client().put_object(
        Bucket=environ["S3_BUCKET"], Key=key, Body=content, ContentType=content_type
    )
    return result["ETag"]


def source_bytes(key: str, etag: str | None) -> tuple[bytes, str]:
    response = get_object(key, etag)
    with response["Body"] as body:
        if response["ContentLength"] > MAX_PDF_BYTES:
            raise InvalidPDF("The source PDF exceeds the 50 MiB upload limit.")
        return body.read(), response["ETag"]
