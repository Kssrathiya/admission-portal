"""Lambda entry point for the web API. API Gateway calls handler() per request."""

import base64
import binascii
import json
import logging

from portal import applications
from portal.auth import current_user, require_admin
from portal.responses import ApiError, json_response

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def _body(event: dict) -> dict:
    raw = event.get("body") or "{}"
    try:
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw)
        body = json.loads(raw)
    except (ValueError, binascii.Error):
        raise ApiError(400, "The request body is not valid JSON.") from None
    if not isinstance(body, dict):
        raise ApiError(400, "The request body must be a JSON object.")
    return body


def _create(event, user, params):
    return 201, applications.create(user, _body(event))


def _list_mine(event, user, params):
    return 200, {"items": applications.list_mine(user)}


def _get(event, user, params):
    return 200, applications.get(user, params["id"])


def _update(event, user, params):
    return 200, applications.update_draft(user, params["id"], _body(event))


def _upload(event, user, params):
    return 200, applications.create_upload(user, params["id"], _body(event))


def _submit(event, user, params):
    return 200, applications.submit(user, params["id"])


def _download(event, user, params):
    return 200, applications.create_download(user, params["id"], params["doc_type"])


def _admin_list(event, user, params):
    require_admin(user)
    query = event.get("queryStringParameters") or {}
    return 200, applications.list_by_status(query.get("status", "SUBMITTED"), query.get("cursor"))


def _admin_status(event, user, params):
    require_admin(user)
    return 200, applications.change_status(user, params["id"], _body(event))


# These keys match the routes in infra/api.tf exactly.
ROUTES = {
    "POST /applications": _create,
    "GET /applications": _list_mine,
    "GET /applications/{id}": _get,
    "PUT /applications/{id}": _update,
    "POST /applications/{id}/documents": _upload,
    "GET /applications/{id}/documents/{doc_type}": _download,
    "POST /applications/{id}/submit": _submit,
    "GET /admin/applications": _admin_list,
    "POST /admin/applications/{id}/status": _admin_status,
}


def handler(event, context):
    route = event.get("routeKey")
    status_code = 500
    user_id = None
    try:
        action = ROUTES.get(route)
        if not action:
            raise ApiError(404, "Not found.")
        user = current_user(event)
        user_id = user.id
        status_code, result = action(event, user, event.get("pathParameters") or {})
        return json_response(status_code, result)
    except ApiError as error:
        status_code = error.status_code
        return json_response(status_code, {"error": error.message})
    except Exception:
        # Full details go to CloudWatch. The browser only gets a generic message.
        # The "unhandled_error" text is what the CloudWatch alarm looks for.
        logger.exception("unhandled_error")
        return json_response(500, {"error": "Something went wrong. Please try again."})
    finally:
        # Log ids, never names, phone numbers or statements.
        logger.info(json.dumps({"route": route, "status": status_code, "user_id": user_id}))
