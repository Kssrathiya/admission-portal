"""Lambda entry point that emails applicants when their status changes.

DynamoDB Streams calls this after a change is saved, so a slow or failing email
never slows down or breaks the web request that caused it.
"""

import logging
import os
from functools import cache

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MESSAGES = {
    "SUBMITTED": (
        "We received your application",
        "Thank you for applying. We have received your application.",
    ),
    "UNDER_REVIEW": (
        "Your application is being reviewed",
        "Our admissions team has started reviewing your application.",
    ),
    "ACCEPTED": ("Congratulations, you have been accepted", "We are happy to offer you a place."),
    "REJECTED": ("An update on your application", "We are sorry, but we cannot offer you a place this time."),
}


@cache
def _ses():
    return boto3.client("sesv2")


def _text(image: dict, field: str) -> str:
    # Stream records use DynamoDB's typed format: {"status": {"S": "SUBMITTED"}}
    return image.get(field, {}).get("S", "")


def _notify(record: dict) -> None:
    old = record["dynamodb"].get("OldImage", {})
    new = record["dynamodb"].get("NewImage", {})
    status = _text(new, "status")
    if status == _text(old, "status") or status not in MESSAGES:
        return

    subject, message = MESSAGES[status]
    lines = [f"Hi {_text(new, 'full_name')},", message]
    if _text(new, "note"):
        lines.append(f"Note from admissions: {_text(new, 'note')}")
    lines.append(f"Application reference: {_text(new, 'application_id')}")

    _ses().send_email(
        FromEmailAddress=os.environ["SENDER_EMAIL"],
        Destination={"ToAddresses": [_text(new, "email")]},
        Content={
            "Simple": {
                "Subject": {"Data": subject},
                "Body": {"Text": {"Data": "\n\n".join(lines)}},
            }
        },
    )
    logger.info("Emailed %s update for %s", status, _text(new, "application_id"))


def handler(event, context):
    for record in event["Records"]:
        try:
            _notify(record)
        except Exception:
            logger.exception("Could not send email")
            # Retry from this record on. Earlier ones already succeeded.
            return {"batchItemFailures": [{"itemIdentifier": record["dynamodb"]["SequenceNumber"]}]}
    return {"batchItemFailures": []}
