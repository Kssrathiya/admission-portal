"""The business rules: what an application is and what may happen to it."""

import base64
import binascii
import json
import os
import uuid
from datetime import UTC, datetime
from functools import cache

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.config import Config
from botocore.exceptions import ClientError

from portal.auth import User
from portal.responses import ApiError

PROGRAMS = {"computer-science", "data-science", "business", "engineering"}
REQUIRED_DOCUMENTS = {"transcript", "photo-id"}
ALLOWED_CONTENT_TYPES = {"application/pdf", "image/jpeg", "image/png"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
URL_LIFETIME_SECONDS = 300
PAGE_SIZE = 20

# Field name -> maximum length
TEXT_FIELDS = {"full_name": 100, "phone": 30, "statement": 2000}

# The only status changes staff may make. Anything else is refused.
ADMIN_TRANSITIONS = {
    "SUBMITTED": {"UNDER_REVIEW"},
    "UNDER_REVIEW": {"ACCEPTED", "REJECTED"},
}
STATUSES = {"DRAFT", "SUBMITTED", "UNDER_REVIEW", "ACCEPTED", "REJECTED"}


@cache
def _table():
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


@cache
def _s3():
    # The regional address matters: S3's global address answers with a redirect
    # for buckets outside us-east-1, and browsers refuse redirected uploads.
    region = os.environ["AWS_REGION"]
    return boto3.client(
        "s3",
        region_name=region,
        endpoint_url=os.environ.get("S3_ENDPOINT_URL", f"https://s3.{region}.amazonaws.com"),
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": os.environ.get("S3_ADDRESSING_STYLE", "virtual")},
        ),
    )


def _bucket() -> str:
    return os.environ["DOCUMENTS_BUCKET"]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


# ---------- validation ----------


def _validate_form(body: dict) -> dict:
    clean = {}
    for field, max_length in TEXT_FIELDS.items():
        value = body.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ApiError(400, f"{field} is required.")
        value = value.strip()
        if len(value) > max_length:
            raise ApiError(400, f"{field} must be {max_length} characters or fewer.")
        clean[field] = value
    program = body.get("program")
    if not isinstance(program, str) or program not in PROGRAMS:
        raise ApiError(400, f"program must be one of: {', '.join(sorted(PROGRAMS))}.")
    clean["program"] = program
    return clean


def _validate_document_type(doc_type) -> str:
    if not isinstance(doc_type, str) or doc_type not in REQUIRED_DOCUMENTS:
        raise ApiError(400, f"doc_type must be one of: {', '.join(sorted(REQUIRED_DOCUMENTS))}.")
    return doc_type


# ---------- loading ----------


def _load(application_id: str) -> dict:
    item = _table().get_item(Key={"application_id": application_id}, ConsistentRead=True).get("Item")
    if not item:
        raise ApiError(404, "Application not found.")
    return item


def _load_owned(user: User, application_id: str) -> dict:
    item = _load(application_id)
    # Answer 404, not 403, so nobody can probe which application ids exist.
    if item["applicant_id"] != user.id:
        raise ApiError(404, "Application not found.")
    return item


def _load_readable(user: User, application_id: str) -> dict:
    return _load(application_id) if user.is_admin else _load_owned(user, application_id)


def _update_if_status(application_id: str, expected_status: str, changes: dict) -> dict:
    """Save changes only if the status is still what we think it is.

    DynamoDB checks the condition and writes in one step, so two people clicking
    at the same moment cannot both succeed.
    """
    changes = {**changes, "updated_at": _now()}
    names = {f"#{i}": key for i, key in enumerate(changes)}
    values = {f":{i}": value for i, value in enumerate(changes.values())}
    try:
        return _table().update_item(
            Key={"application_id": application_id},
            UpdateExpression="SET " + ", ".join(f"#{i} = :{i}" for i in range(len(changes))),
            ConditionExpression=Attr("status").eq(expected_status),
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ReturnValues="ALL_NEW",
        )["Attributes"]
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise ApiError(409, "This application has changed. Refresh and try again.") from None
        raise


# ---------- applicant actions ----------


def create(user: User, body: dict) -> dict:
    now = _now()
    item = {
        **_validate_form(body),
        "application_id": str(uuid.uuid4()),
        "applicant_id": user.id,
        "email": user.email,
        "status": "DRAFT",
        "documents": {},
        "created_at": now,
        "updated_at": now,
    }
    _table().put_item(Item=item)
    return item


def list_mine(user: User) -> list[dict]:
    return _table().query(
        IndexName="by_applicant",
        KeyConditionExpression=Key("applicant_id").eq(user.id),
        ScanIndexForward=False,
        Limit=50,
    )["Items"]


def get(user: User, application_id: str) -> dict:
    return _load_readable(user, application_id)


def update_draft(user: User, application_id: str, body: dict) -> dict:
    _load_owned(user, application_id)
    return _update_if_status(application_id, "DRAFT", _validate_form(body))


def _document_key(item: dict, doc_type: str) -> str:
    return f"{item['applicant_id']}/{item['application_id']}/{doc_type}"


def create_upload(user: User, application_id: str, body: dict) -> dict:
    """Give the browser a short-lived permission slip to upload one file to S3."""
    item = _load_owned(user, application_id)
    if item["status"] != "DRAFT":
        raise ApiError(409, "Documents cannot be changed after submitting.")
    doc_type = _validate_document_type(body.get("doc_type"))
    content_type = body.get("content_type")
    if not isinstance(content_type, str) or content_type not in ALLOWED_CONTENT_TYPES:
        raise ApiError(400, "Only PDF, JPEG and PNG files are allowed.")

    # S3 itself enforces these conditions, so a modified browser cannot skip them.
    return _s3().generate_presigned_post(
        Bucket=_bucket(),
        Key=_document_key(item, doc_type),
        Fields={"Content-Type": content_type},
        Conditions=[
            {"Content-Type": content_type},
            ["content-length-range", 1, MAX_UPLOAD_BYTES],
        ],
        ExpiresIn=URL_LIFETIME_SECONDS,
    )


def submit(user: User, application_id: str) -> dict:
    item = _load_owned(user, application_id)
    if item["status"] != "DRAFT":
        raise ApiError(409, "This application was already submitted.")

    documents = {}
    for doc_type in sorted(REQUIRED_DOCUMENTS):
        try:
            head = _s3().head_object(Bucket=_bucket(), Key=_document_key(item, doc_type))
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                raise ApiError(400, f"Please upload your {doc_type} first.") from None
            raise
        # Remember the exact version. An upload slip can outlive the submit click
        # by a few minutes, and staff must review the file that was submitted.
        documents[doc_type] = {
            "version_id": head["VersionId"],
            "content_type": head["ContentType"],
            "size": head["ContentLength"],
        }
    return _update_if_status(
        application_id,
        "DRAFT",
        {"status": "SUBMITTED", "documents": documents, "submitted_at": _now()},
    )


def create_download(user: User, application_id: str, doc_type: str) -> dict:
    item = _load_readable(user, application_id)
    document = item["documents"].get(_validate_document_type(doc_type))
    if not document:
        raise ApiError(404, "Document not found.")
    extension = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}[document["content_type"]]
    url = _s3().generate_presigned_url(
        "get_object",
        Params={
            "Bucket": _bucket(),
            "Key": _document_key(item, doc_type),
            "VersionId": document["version_id"],
            # "attachment" downloads the file instead of opening untrusted content.
            "ResponseContentDisposition": f'attachment; filename="{doc_type}.{extension}"',
        },
        ExpiresIn=URL_LIFETIME_SECONDS,
    )
    return {"url": url}


# ---------- staff actions ----------


def _decode_cursor(cursor: str) -> dict:
    try:
        key = json.loads(base64.urlsafe_b64decode(cursor))
        if set(key) != {"application_id", "status", "updated_at"}:
            raise ValueError
        return key
    except (ValueError, TypeError, binascii.Error):
        raise ApiError(400, "Invalid cursor.") from None


def list_by_status(status: str, cursor: str | None = None) -> dict:
    # Drafts are private to the applicant until they submit.
    if status not in STATUSES - {"DRAFT"}:
        raise ApiError(400, "Unknown status.")
    query = {
        "IndexName": "by_status",
        "KeyConditionExpression": Key("status").eq(status),
        "Limit": PAGE_SIZE,
    }
    if cursor:
        query["ExclusiveStartKey"] = _decode_cursor(cursor)
    page = _table().query(**query)
    last_key = page.get("LastEvaluatedKey")
    next_cursor = base64.urlsafe_b64encode(json.dumps(last_key).encode()).decode() if last_key else None
    return {"items": page["Items"], "next_cursor": next_cursor}


def change_status(admin: User, application_id: str, body: dict) -> dict:
    item = _load(application_id)
    new_status = body.get("status")
    note = body.get("note", "")
    if not isinstance(note, str) or len(note) > 500:
        raise ApiError(400, "note must be text of 500 characters or fewer.")
    if not isinstance(new_status, str) or new_status not in ADMIN_TRANSITIONS.get(item["status"], set()):
        raise ApiError(409, f"Cannot move from {item['status']} to {new_status}.")
    return _update_if_status(
        application_id,
        item["status"],
        {"status": new_status, "note": note.strip(), "reviewed_by": admin.email},
    )
