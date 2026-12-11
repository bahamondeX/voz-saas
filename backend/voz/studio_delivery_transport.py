"""Wire-shaped fixture transport. The HTTP client can only use MockTransport."""

import base64
import json
from email.message import EmailMessage
from email.policy import SMTP

import httpx

from .studio_gmail_draft_fixture import FILES

GMAIL_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
SLACK_URL = "https://slack.com/api/chat.postMessage"


def request_for(provider, preview, identifier):
    if provider == "gmail":
        message = EmailMessage()
        message["From"] = "sender@fixture.invalid"
        message["To"] = preview["to"]
        message["Subject"] = preview["subject"]
        message["Message-ID"] = f"<{identifier}@fixture.invalid>"
        message.set_content(preview["body"], cte="quoted-printable")
        if "attachment" in preview:
            filename, mime, data = FILES[preview["attachmentId"]]
            message.add_attachment(data, *mime.split("/", 1), filename=filename)
        return GMAIL_URL, {"raw": base64.urlsafe_b64encode(message.as_bytes(policy=SMTP)).decode("ascii")}
    return SLACK_URL, {
        "channel": preview["channel"]["id"], "text": preview["text"],
        "mrkdwn": False, "parse": "none", "unfurl_links": False, "unfurl_media": False,
    }


def dispatch(provider, request_data, identifier, observe):
    url, payload = request_data

    def fixture(request):
        assert request.method == "POST" and str(request.url) == url
        assert json.loads(request.content) == payload
        observe()
        if provider == "gmail":
            return httpx.Response(200, json={"id": str(identifier)})
        return httpx.Response(200, json={"ok": True, "channel": payload["channel"], "ts": "100.000100"})

    with httpx.Client(transport=httpx.MockTransport(fixture), trust_env=False, follow_redirects=False) as client:
        return client.post(url, json=payload)
