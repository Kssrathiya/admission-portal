import json

import boto3
import pytest
from moto import mock_aws

REGION = "ca-central-1"
TABLE = "test-applications"
BUCKET = "test-documents"

FORM = {
    "full_name": "Asha Patel",
    "phone": "+1 902 555 0100",
    "program": "computer-science",
    "statement": "I enjoy building things.",
}


def create_table(name=TABLE):
    """The same table and indexes as infra/database.tf."""
    text = lambda n: {"AttributeName": n, "AttributeType": "S"}  # noqa: E731
    index = lambda name, key: {  # noqa: E731
        "IndexName": name,
        "KeySchema": [
            {"AttributeName": key[0], "KeyType": "HASH"},
            {"AttributeName": key[1], "KeyType": "RANGE"},
        ],
        "Projection": {"ProjectionType": "ALL"},
    }
    boto3.client("dynamodb", region_name=REGION).create_table(
        TableName=name,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            text(n) for n in ("application_id", "applicant_id", "status", "created_at", "updated_at")
        ],
        KeySchema=[{"AttributeName": "application_id", "KeyType": "HASH"}],
        GlobalSecondaryIndexes=[
            index("by_applicant", ("applicant_id", "created_at")),
            index("by_status", ("status", "updated_at")),
        ],
    )


@pytest.fixture
def aws(monkeypatch):
    """A fake AWS that lives in memory. No real account is touched."""
    for key, value in {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_REGION": REGION,
        "AWS_DEFAULT_REGION": REGION,
        "TABLE_NAME": TABLE,
        "DOCUMENTS_BUCKET": BUCKET,
        "SENDER_EMAIL": "admissions@example.com",
    }.items():
        monkeypatch.setenv(key, value)

    from portal import applications, notifier

    caches = (applications._table, applications._s3, notifier._ses)
    with mock_aws():
        for cached in caches:
            cached.cache_clear()
        create_table()
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
        s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
        boto3.client("sesv2", region_name=REGION).create_email_identity(
            EmailIdentity="admissions@example.com"
        )
        yield s3
    for cached in caches:
        cached.cache_clear()


@pytest.fixture
def call(aws):
    """Call the API as a given user, the way API Gateway would."""
    from portal.api import handler

    def _call(route, user="student-1", groups=None, body=None, query=None, **params):
        claims = {"sub": user, "email": f"{user}@example.com"}
        if groups:
            claims["cognito:groups"] = groups
        event = {
            "routeKey": route,
            "pathParameters": params,
            "queryStringParameters": query,
            "body": body if isinstance(body, str) else json.dumps(body) if body is not None else None,
            "requestContext": {"authorizer": {"jwt": {"claims": claims}}},
        }
        response = handler(event, None)
        return response["statusCode"], json.loads(response["body"])

    return _call


@pytest.fixture
def admin(call):
    return lambda route, **kwargs: call(route, user="staff-1", groups="[admins]", **kwargs)


@pytest.fixture
def upload(aws):
    def _upload(application, *doc_types, body=b"%PDF-1.4 test"):
        for doc_type in doc_types or ("transcript", "photo-id"):
            key = f"{application['applicant_id']}/{application['application_id']}/{doc_type}"
            aws.put_object(Bucket=BUCKET, Key=key, Body=body, ContentType="application/pdf")

    return _upload


@pytest.fixture
def submitted(call, upload):
    _, application = call("POST /applications", body=FORM)
    upload(application)
    status, application = call("POST /applications/{id}/submit", id=application["application_id"])
    assert status == 200
    return application
