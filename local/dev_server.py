"""Run the whole portal on your computer, with no AWS account and no cost.

    python local/dev_server.py      then open http://localhost:8000

It runs the real Lambda code against moto, an in-memory imitation of AWS.
Everything disappears when you stop it. It accepts any login, so it only ever
listens on your own machine and must never be deployed.
"""

import base64
import json
import logging
import os
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests")]

PORT = 8000
AWS_PORT = 5555
AWS_URL = f"http://localhost:{AWS_PORT}"
os.environ.update(
    AWS_ACCESS_KEY_ID="local",
    AWS_SECRET_ACCESS_KEY="local",  # noqa: S106 (not a real secret)
    AWS_REGION="ca-central-1",
    AWS_DEFAULT_REGION="ca-central-1",
    AWS_ENDPOINT_URL=AWS_URL,
    S3_ENDPOINT_URL=AWS_URL,
    S3_ADDRESSING_STYLE="path",
    TABLE_NAME="local-applications",
    DOCUMENTS_BUCKET="local-documents",
    SENDER_EMAIL="admissions@example.com",
)

import boto3  # noqa: E402
from boto3.dynamodb.types import TypeSerializer  # noqa: E402
from conftest import create_table  # noqa: E402
from moto.server import ThreadedMotoServer  # noqa: E402
from portal import api, notifier  # noqa: E402

# Turns "GET /applications/{id}" into a pattern that matches real addresses.
ROUTES = [
    (key, method, re.compile(re.sub(r"{(\w+)}", r"(?P<\1>[^/]+)", path) + "$"))
    for key in api.ROUTES
    for method, path in [key.split(" ")]
]


def all_items():
    table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
    return {item["application_id"]: item for item in table.scan()["Items"]}


def imitate_stream(before, after):
    """On AWS, DynamoDB Streams calls the notifier. Here we do it ourselves."""
    to_image = lambda item: {k: TypeSerializer().serialize(v) for k, v in item.items()}  # noqa: E731
    for key, item in after.items():
        if item != before.get(key):
            change = {"SequenceNumber": "1", "NewImage": to_image(item)}
            if key in before:
                change["OldImage"] = to_image(before[key])
                if item["status"] != before[key]["status"]:
                    print(f"  Email to {item['email']}: status is now {item['status']}")
            notifier.handler({"Records": [{"dynamodb": change}]}, None)


class Handler(SimpleHTTPRequestHandler):
    # Browsers refuse JavaScript modules sent with the wrong type.
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "frontend"), **kwargs)

    def translate_path(self, path):
        if urlsplit(path).path == "/local-login.html":
            return str(ROOT / "local" / "login.html")
        return super().translate_path(path)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        if self.path.startswith("/api/"):
            self.call_lambda()
        else:
            super().do_GET()

    def do_POST(self):
        self.call_lambda()

    do_PUT = do_POST

    def call_lambda(self):
        """Do API Gateway's job: match the route, read the token, call the handler."""
        address = urlsplit(self.path.removeprefix("/api"))
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        event = {"body": body, "queryStringParameters": dict(parse_qsl(address.query)) or None}
        for key, method, pattern in ROUTES:
            if method == self.command and (match := pattern.match(address.path)):
                event.update(routeKey=key, pathParameters=match.groupdict())
        try:
            payload = self.headers["Authorization"].split(".")[1]
            event["requestContext"] = {
                "authorizer": {"jwt": {"claims": json.loads(base64.b64decode(payload))}}
            }
        except (AttributeError, IndexError, ValueError):
            pass  # No token. The handler answers 401.

        before = all_items()
        response = api.handler(event, None)
        imitate_stream(before, all_items())

        data = response["body"].encode()
        self.send_response(response["statusCode"])
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # Hide the imitation AWS's own requests.
    ThreadedMotoServer(ip_address="127.0.0.1", port=AWS_PORT, verbose=False).start()
    create_table(os.environ["TABLE_NAME"])
    s3 = boto3.client("s3")
    s3.create_bucket(
        Bucket=os.environ["DOCUMENTS_BUCKET"],
        CreateBucketConfiguration={"LocationConstraint": os.environ["AWS_REGION"]},
    )
    s3.put_bucket_versioning(
        Bucket=os.environ["DOCUMENTS_BUCKET"], VersioningConfiguration={"Status": "Enabled"}
    )
    boto3.client("sesv2").create_email_identity(EmailIdentity=os.environ["SENDER_EMAIL"])
    print(f"Portal running at http://localhost:{PORT}  (press Ctrl+C to stop)")
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
