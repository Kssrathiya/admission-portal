import pytest
from portal import notifier


class FakeSes:
    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    def send_email(self, **kwargs):
        if self.fail:
            raise RuntimeError("SES is down")
        self.sent.append(kwargs)


@pytest.fixture
def ses(aws, monkeypatch):
    fake = FakeSes()
    monkeypatch.setattr(notifier, "_ses", lambda: fake)
    return fake


def record(old, new, sequence="1", note=""):
    image = lambda status: {  # noqa: E731
        "status": {"S": status},
        "email": {"S": "asha@example.com"},
        "full_name": {"S": "Asha"},
        "application_id": {"S": "app-1"},
        "note": {"S": note},
    }
    change = {"SequenceNumber": sequence, "NewImage": image(new)}
    if old:
        change["OldImage"] = image(old)
    return {"dynamodb": change}


def test_emails_the_applicant_on_status_change(ses):
    notifier.handler({"Records": [record("UNDER_REVIEW", "ACCEPTED", note="See you in May")]}, None)
    (email,) = ses.sent
    assert email["Destination"]["ToAddresses"] == ["asha@example.com"]
    assert "Congratulations" in email["Content"]["Simple"]["Subject"]["Data"]
    assert "See you in May" in email["Content"]["Simple"]["Body"]["Text"]["Data"]


@pytest.mark.parametrize("old, new", [(None, "DRAFT"), ("DRAFT", "DRAFT"), ("SUBMITTED", "SUBMITTED")])
def test_no_email_when_nothing_to_say(ses, old, new):
    notifier.handler({"Records": [record(old, new)]}, None)
    assert ses.sent == []


def test_deleted_records_are_ignored(ses):
    deleted = {"dynamodb": {"SequenceNumber": "1", "OldImage": {"status": {"S": "SUBMITTED"}}}}
    assert notifier.handler({"Records": [deleted]}, None) == {"batchItemFailures": []}
    assert ses.sent == []


def test_failure_asks_for_a_retry_of_that_record(aws, monkeypatch):
    monkeypatch.setattr(notifier, "_ses", lambda: FakeSes(fail=True))
    records = [record("SUBMITTED", "SUBMITTED", "1"), record("DRAFT", "SUBMITTED", "2")]
    result = notifier.handler({"Records": records}, None)
    assert result == {"batchItemFailures": [{"itemIdentifier": "2"}]}


def test_works_with_the_real_ses_client(aws):
    result = notifier.handler({"Records": [record("DRAFT", "SUBMITTED")]}, None)
    assert result == {"batchItemFailures": []}
