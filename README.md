# Serverless Admission Portal

Students apply to a program, upload their documents and follow their status. Admissions staff review
applications and record decisions, and applicants get an email at each step.

This is a rebuild of a static admission form I first hosted on S3. That version had no login, no database
and a public bucket. This one is a full application with no servers to manage.

**Built with:** Python 3.13, AWS Lambda, API Gateway, DynamoDB, Cognito, S3, CloudFront, SES, Terraform, GitLab CI/CD

## Architecture

```mermaid
flowchart LR
    B[Browser] -->|web pages| CF[CloudFront] --> W[(S3: website)]
    B -->|sign in| C[Cognito]
    B -->|API call with token| G[API Gateway]
    G -->|token checked| L[Lambda: API]
    L --> D[(DynamoDB)]
    B -->|direct upload| S[(S3: documents)]
    L -.->|short-lived permission| S
    D -->|stream of changes| N[Lambda: notifier]
    N --> E[SES email]
    N -.->|after 3 retries| Q[SQS: failed emails]
```

## Design decisions

| Decision | Why |
|---|---|
| Files go straight from the browser to S3 using presigned POSTs | Avoids API Gateway's payload limit and paying Lambda to pass bytes along. S3 enforces the 5 MB limit and file type. |
| The S3 version id of each document is saved on submit | An upload permission can outlive the submit click by a few minutes. Staff always open the version that was submitted. |
| Status changes use DynamoDB conditional writes | Two reviewers acting at the same moment cannot both succeed. |
| Email is sent from a DynamoDB stream, not the API | A slow or broken email service never blocks an application. Failures are retried, then parked in a queue. |
| Requests for someone else's application return 404, not 403 | The API does not reveal which application ids exist. |
| GitLab signs in to AWS with OIDC | No AWS keys are stored in GitLab. Only the `main` branch can deploy. |

## Run it on your computer

You need Python 3.11 or newer. You do not need an AWS account.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r backend/requirements-dev.txt
python local/dev_server.py
```

Open <http://localhost:8000>. It runs the real Lambda code against [moto](https://docs.getmoto.org), an
in-memory imitation of AWS. Use a normal window for the student and a private window for staff
(<http://localhost:8000/admin.html>).

## Run the tests

```bash
cd backend
pytest --cov=portal
```

## Deploy it

Follow [docs/SETUP.md](docs/SETUP.md). After the first setup, every push to `main` is tested and planned
automatically, and one click in GitLab deploys it.

## Project layout

```
backend/portal/   Lambda code (api.py and notifier.py are the entry points)
backend/tests/    Automated tests
frontend/         Web pages: plain HTML, CSS and JavaScript with no build step (see fonts-license.txt and image-credits.txt)
infra/            Terraform for everything on AWS
bootstrap/        One-time Terraform that lets GitLab deploy to AWS
local/            Runs the portal on a laptop
```

## Known limits

- SES starts in a sandbox, where it only sends to addresses you have verified.
- An email can very occasionally arrive twice, because DynamoDB Streams delivers at least once.
- Uploads are limited by declared type and size, but not scanned for viruses.
- Sessions last one hour, then the user signs in again.
