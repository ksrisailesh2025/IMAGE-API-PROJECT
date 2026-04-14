"""
Shared pytest fixtures. Uses moto to mock S3 + DynamoDB so tests run
without LocalStack.
"""

import os

import boto3
import pytest
from moto import mock_dynamodb, mock_s3

# Force config to NOT hit LocalStack — moto intercepts boto3 calls instead.
os.environ["IS_LOCAL"] = "false"
os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
os.environ["AWS_ACCESS_KEY_ID"] = "testing"
os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
os.environ["S3_BUCKET"] = "image-store"
os.environ["DYNAMODB_TABLE"] = "images"

BUCKET = "image-store"
TABLE = "images"
REGION = "us-east-1"


@pytest.fixture
def aws_credentials():
    os.environ["AWS_ACCESS_KEY_ID"] = "testing"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
    os.environ["AWS_SECURITY_TOKEN"] = "testing"
    os.environ["AWS_SESSION_TOKEN"] = "testing"


@pytest.fixture
def aws(aws_credentials):
    """Spin up mocked S3 + DynamoDB, seed the bucket and table."""
    with mock_s3(), mock_dynamodb():
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(Bucket=BUCKET)

        dynamodb = boto3.resource("dynamodb", region_name=REGION)
        dynamodb.create_table(
            TableName=TABLE,
            KeySchema=[{"AttributeName": "image_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "image_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )

        yield {"s3": s3, "dynamodb": dynamodb}
