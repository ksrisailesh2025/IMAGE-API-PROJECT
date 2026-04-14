import boto3
from lambdas.config import AWS_REGION, ENDPOINT_URL


def get_s3_client():
    return boto3.client("s3", region_name=AWS_REGION, endpoint_url=ENDPOINT_URL)


def get_dynamodb_resource():
    return boto3.resource("dynamodb", region_name=AWS_REGION, endpoint_url=ENDPOINT_URL)


def get_dynamodb_table(table_name):
    return get_dynamodb_resource().Table(table_name)
