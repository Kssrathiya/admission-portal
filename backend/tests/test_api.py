import base64
import json
from urllib.parse import parse_qs, urlparse

import pytest
from conftest import BUCKET, FORM
from portal import applications
from portal.api import handler

# ---------- creating and reading ----------


def test_create_starts_as_draft_owned_by_caller(call):
    status, application = call("POST /applications", body=FORM)
    assert status == 201
    assert application["status"] == "DRAFT"
    assert application["applicant_id"] == "student-1"
    assert application["email"] == "student-1@example.com"


def test_caller_cannot_set_protected_fields(call):
    body = {**FORM, "status": "ACCEPTED", "applicant_id": "someone-else"}
    _, application = call("POST /applications", body=body)
    assert application["status"] == "DRAFT"
    assert application["applicant_id"] == "student-1"


@pytest.mark.parametrize(
    "change",
    [
        {"full_name": ""},
        {"full_name": "   "},
        {"full_name": 42},
        {"phone": None},
        {"statement": "x" * 2001},
        {"program": "wizardry"},
        {"program": ["computer-science"]},
    ],
)
def test_bad_form_is_rejected(call, change):
    status, body = call("POST /applications", body={**FORM, **change})
    assert status == 400
    assert body["error"]


@pytest.mark.parametrize("body", ["{not json", "[]", '"text"'])
def test_bad_json_is_rejected(call, body):
    assert call("POST /applications", body=body)[0] == 400


def test_list_returns_only_my_applications(call):
    call("POST /applications", body=FORM)
    call("POST /applications", user="student-2", body=FORM)
    _, result = call("GET /applications")
    assert [a["applicant_id"] for a in result["items"]] == ["student-1"]


@pytest.mark.parametrize(
    "route, body",
    [
        ("GET /applications/{id}", None),
        ("PUT /applications/{id}", FORM),
        ("POST /applications/{id}/submit", None),
        ("POST /applications/{id}/documents", {"doc_type": "transcript", "content_type": "application/pdf"}),
    ],
)
def test_other_students_cannot_touch_my_application(call, route, body):
    _, mine = call("POST /applications", body=FORM)
    assert call(route, user="student-2", body=body, id=mine["application_id"])[0] == 404


def test_draft_can_be_edited_but_submitted_cannot(call, submitted):
    _, draft = call("POST /applications", body=FORM)
    edit = {**FORM, "program": "business"}
    status, updated = call("PUT /applications/{id}", id=draft["application_id"], body=edit)
    assert (status, updated["program"]) == (200, "business")
    assert call("PUT /applications/{id}", id=submitted["application_id"], body=edit)[0] == 409


# ---------- documents ----------


def test_upload_slip_limits_size_type_and_location(call):
    _, application = call("POST /applications", body=FORM)
    status, slip = call(
        "POST /applications/{id}/documents",
        id=application["application_id"],
        body={"doc_type": "transcript", "content_type": "application/pdf"},
    )
    assert status == 200
    assert slip["url"] == f"https://{BUCKET}.s3.ca-central-1.amazonaws.com/"
    conditions = json.loads(base64.b64decode(slip["fields"]["policy"]))["conditions"]
    assert ["content-length-range", 1, 5 * 1024 * 1024] in conditions
    assert {"Content-Type": "application/pdf"} in conditions
    assert {"key": f"student-1/{application['application_id']}/transcript"} in conditions


@pytest.mark.parametrize(
    "body",
    [
        {"doc_type": "../secrets", "content_type": "application/pdf"},
        {"doc_type": "transcript", "content_type": "text/html"},
        {},
    ],
)
def test_bad_upload_request_is_rejected(call, body):
    _, application = call("POST /applications", body=FORM)
    assert call("POST /applications/{id}/documents", id=application["application_id"], body=body)[0] == 400


def test_cannot_upload_after_submitting(call, submitted):
    body = {"doc_type": "transcript", "content_type": "application/pdf"}
    assert call("POST /applications/{id}/documents", id=submitted["application_id"], body=body)[0] == 409


def test_staff_get_the_version_that_was_submitted(admin, upload, submitted):
    upload(submitted, "transcript", body=b"swapped after submitting")
    status, result = admin(
        "GET /applications/{id}/documents/{doc_type}",
        id=submitted["application_id"],
        doc_type="transcript",
    )
    assert status == 200
    version = parse_qs(urlparse(result["url"]).query)["versionId"][0]
    assert version == submitted["documents"]["transcript"]["version_id"]


def test_other_students_cannot_download_my_documents(call, submitted):
    route = "GET /applications/{id}/documents/{doc_type}"
    args = {"id": submitted["application_id"], "doc_type": "transcript"}
    assert call(route, user="student-2", **args)[0] == 404


# ---------- submitting ----------


def test_submit_needs_every_document(call, upload):
    _, application = call("POST /applications", body=FORM)
    upload(application, "transcript")
    status, body = call("POST /applications/{id}/submit", id=application["application_id"])
    assert status == 400
    assert "photo-id" in body["error"]


def test_submit_twice_is_refused(call, submitted):
    assert submitted["status"] == "SUBMITTED"
    assert call("POST /applications/{id}/submit", id=submitted["application_id"])[0] == 409


# ---------- staff ----------


def test_students_cannot_use_staff_routes(call, submitted):
    assert call("GET /admin/applications")[0] == 403
    body = {"status": "ACCEPTED"}
    assert call("POST /admin/applications/{id}/status", id=submitted["application_id"], body=body)[0] == 403


def test_staff_review_flow(call, admin, submitted):
    route = "POST /admin/applications/{id}/status"
    args = {"id": submitted["application_id"]}
    assert admin(route, body={"status": "ACCEPTED"}, **args)[0] == 409  # must be reviewed first
    assert admin(route, body={"status": "UNDER_REVIEW"}, **args)[0] == 200
    status, result = admin(route, body={"status": "ACCEPTED", "note": "Welcome!"}, **args)
    assert (status, result["status"], result["reviewed_by"]) == (200, "ACCEPTED", "staff-1@example.com")
    assert admin(route, body={"status": "REJECTED"}, **args)[0] == 409  # decisions are final
    assert call("GET /applications/{id}", **args)[1]["note"] == "Welcome!"


def test_staff_cannot_list_drafts(admin):
    assert admin("GET /admin/applications", query={"status": "DRAFT"})[0] == 400


def test_staff_list_has_pages(call, admin, upload, monkeypatch):
    monkeypatch.setattr(applications, "PAGE_SIZE", 2)
    for _ in range(3):
        _, application = call("POST /applications", body=FORM)
        upload(application)
        call("POST /applications/{id}/submit", id=application["application_id"])
    _, first = admin("GET /admin/applications")
    _, second = admin(
        "GET /admin/applications", query={"status": "SUBMITTED", "cursor": first["next_cursor"]}
    )
    ids = {a["application_id"] for a in first["items"] + second["items"]}
    assert (len(first["items"]), len(second["items"]), len(ids)) == (2, 1, 3)
    assert second["next_cursor"] is None


@pytest.mark.parametrize("cursor", ["nonsense", "bnVsbA==", "e30="])
def test_bad_cursor_is_rejected(admin, cursor):
    assert admin("GET /admin/applications", query={"status": "SUBMITTED", "cursor": cursor})[0] == 400


def test_two_reviewers_cannot_both_decide(aws, submitted):
    applications._update_if_status(submitted["application_id"], "SUBMITTED", {"status": "UNDER_REVIEW"})
    with pytest.raises(applications.ApiError) as error:
        applications._update_if_status(submitted["application_id"], "SUBMITTED", {"status": "UNDER_REVIEW"})
    assert error.value.status_code == 409


# ---------- the handler itself ----------


def test_missing_token_is_401(aws):
    assert handler({"routeKey": "GET /applications"}, None)["statusCode"] == 401


def test_unknown_route_is_404(call):
    assert call("DELETE /everything")[0] == 404


def test_crashes_do_not_leak_details(call, monkeypatch):
    def explode(user):
        raise RuntimeError("secret database detail")

    monkeypatch.setattr(applications, "list_mine", explode)
    status, body = call("GET /applications")
    assert status == 500
    assert "secret" not in json.dumps(body)
