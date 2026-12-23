"""Small helpers for building HTTP responses that API Gateway understands."""

import json
from decimal import Decimal


class ApiError(Exception):
    """Raise this anywhere in the code to return a clean error to the browser."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _to_json(value):
    # DynamoDB returns every number as Decimal, which json cannot serialise.
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"Cannot serialise {type(value)}")


def json_response(status_code: int, body) -> dict:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body, default=_to_json),
    }
