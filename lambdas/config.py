import logging
import os

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
LOCALSTACK_ENDPOINT = os.environ.get("LOCALSTACK_ENDPOINT", "http://localhost:4566")

S3_BUCKET = os.environ.get("S3_BUCKET", "image-store")
DYNAMODB_TABLE = os.environ.get("DYNAMODB_TABLE", "images")

# IS_LOCAL=true  → point at LocalStack (tests set this to false so moto intercepts)
IS_LOCAL = os.environ.get("IS_LOCAL", "true").lower() == "true"
ENDPOINT_URL = LOCALSTACK_ENDPOINT if IS_LOCAL else None

LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()


def get_logger(name):
    logger = logging.getLogger(name)
    if not logger.handlers:
        # Lambda runtime already configures a root handler, but locally and in
        # tests we need our own so messages actually show up.
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s - %(message)s")
        )
        logger.addHandler(handler)
    logger.setLevel(LOG_LEVEL)
    logger.propagate = False
    return logger
