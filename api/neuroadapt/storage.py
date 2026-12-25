from os import environ

import boto3
from botocore.config import Config


def s3_client():
    endpoint = environ.get("S3_ENDPOINT_URL")
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        config=Config(s3={"addressing_style": "path"}) if endpoint else None,
    )
