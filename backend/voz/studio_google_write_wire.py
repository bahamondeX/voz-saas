"""Exact Google write requests for local fixtures; no external HTTP transport."""

from urllib.parse import quote

import httpx

DRIVE_FILE = "https://www.googleapis.com/auth/drive.file"


def request(kind, target, change, transport: httpx.MockTransport):
    if not isinstance(transport, httpx.MockTransport):
        raise TypeError("Google fixture writes require MockTransport.")
    target = quote(target, safe="")
    if kind == "docs":
        start, end = change["start"], change["end"]
        method, url = "POST", f"https://docs.googleapis.com/v1/documents/{target}:batchUpdate"
        payload = {"writeControl": {"requiredRevisionId": change["revision"]}, "requests": [
            {"deleteContentRange": {"range": {"startIndex": start, "endIndex": end}}},
            {"insertText": {"location": {"index": start}, "text": change["after"]}},
        ]}
    elif kind == "drive":
        method, url = "PATCH", f"https://www.googleapis.com/drive/v3/files/{target}"
        payload = {"name": change["after"]}
    elif kind == "sheets":
        method, url = "POST", f"https://sheets.googleapis.com/v4/spreadsheets/{target}/values:batchUpdate"
        sheet = change["sheet"].replace("'", "''")
        payload = {"valueInputOption": "RAW", "data": [
            {"range": f"'{sheet}'!{cell['cell']}", "values": [[cell["after"]["value"]]]}
            for cell in change["changes"]
        ]}
    else:
        raise ValueError("Unknown Google fixture write.")
    with httpx.Client(transport=transport, trust_env=False, follow_redirects=False) as client:
        # Scope is a fixture contract, never a real credential or consent request.
        response = client.request(method, url, json=payload, headers={"X-VOZ-Fixture-Scope": DRIVE_FILE})
        response.raise_for_status()
        return response.json()


def fixture_response(request):
    path = request.url.path
    if request.url.host == "docs.googleapis.com" and path.endswith(":batchUpdate"):
        file = path.removeprefix("/v1/documents/").removesuffix(":batchUpdate")
        return httpx.Response(200, json={"fixture": True, "documentId": file, "replies": [{}, {}]})
    return httpx.Response(200, json={"fixture": True})


def fixture_transport():
    return httpx.MockTransport(fixture_response)
