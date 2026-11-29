"""Start an owner-only acceptance copy. All state and credentials stay in the private lab directory."""

import argparse
import base64
import json
import os
import re
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path

import certifi

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OWNER = "oscar.bahamonde.dev@gmail.com"
APP = "http://127.0.0.1:19492"
ISSUER = "http://localhost:19491"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--ob-auth-package", required=True, type=Path)
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--workspace-acceptance", action="store_true",
                        help="Require a fresh, owner-approved Google Workspace grant in this private copy.")
    parser.add_argument("--gmail-thread-acceptance", action="store_true",
                        help="Opt into a fresh Gmail read-only grant for an inventoried synthetic thread.")
    parser.add_argument("--gmail-readonly", action="store_true",
                        help="Read the pinned Gmail thread without granting draft or send capability.")
    parser.add_argument("--gmail-mcp-draft", action="store_true",
                        help="Use only the standard Google MCP endpoint and draft-create Gmail scope.")
    parser.add_argument("--tasks-acceptance", action="store_true",
                        help="Request read-only Tasks access for an inventoried list.")
    parser.add_argument("--meet-acceptance", action="store_true",
                        help="Request access to create and verify a Meet test space.")
    args = parser.parse_args()
    if (args.tasks_acceptance or args.meet_acceptance) and not args.workspace_acceptance:
        parser.error("Tasks and Meet acceptance require --workspace-acceptance")
    if args.gmail_mcp_draft and (args.gmail_readonly or not args.gmail_thread_acceptance):
        parser.error("--gmail-mcp-draft requires --gmail-thread-acceptance without --gmail-readonly")
    if args.gmail_readonly and not args.gmail_thread_acceptance:
        parser.error("--gmail-readonly requires --gmail-thread-acceptance")
    if args.gmail_thread_acceptance and not args.workspace_acceptance:
        parser.error("--gmail-thread-acceptance also requires --workspace-acceptance")
    os.umask(0o077)
    state = args.state.resolve()
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if state.stat().st_mode & 0o077:
        raise SystemExit("The acceptance directory must be private.")
    if (state / ".env").exists():
        raise SystemExit("Use a dedicated directory without an inherited .env.")
    inventory = json.loads(args.inventory.read_text())
    if (
        inventory["propietario"] != OWNER
        or inventory["calendar"]["primary"]
        or not inventory["calendar"]["id"].endswith("@group.calendar.google.com")
    ):
        raise SystemExit("Lab inventory mismatch")
    if args.workspace_acceptance:
        for key in ("drive", "docs", "sheets", "slides"):
            resource = inventory[key]
            if resource.get("shared") is not False or not resource.get("id"):
                raise SystemExit("Workspace acceptance requires private inventoried resources.")
        if not isinstance(inventory["sheets"].get("sheetId"), int):
            raise SystemExit("Workspace acceptance requires the exact Sheets tab ID.")
    reg = state / "registration.json"
    if not reg.exists():
        with reg.open("x") as f:
            json.dump(
                {
                    "clientId": "ob-voz-studio-lab",
                    "owner": OWNER,
                    "subject": str(uuid.uuid4()),
                    "secret": secrets.token_urlsafe(32),
                    "sessionKey": secrets.token_urlsafe(32),
                    "encryption": base64.urlsafe_b64encode(
                        secrets.token_bytes(32)
                    ).decode(),
                },
                f,
            )
    private = json.loads(reg.read_text())
    if private["owner"] != OWNER:
        raise SystemExit("Wrong owner")
    # Services inherit no cloud profile, proxy, production client or default credentials.
    env = {
        "PATH": os.environ["PATH"],
        "LANG": "en_US.UTF-8",
        "PYTHONPATH": str(ROOT / "backend"),
    }
    backend = dict(
        env,
        SSL_CERT_FILE=certifi.where(),
        DATABASE_URL="sqlite:///" + str(state / "studio.sqlite"),
        APP_URL=APP,
        API_URL=APP,
        ACCEPTANCE_ENVIRONMENT="true",
        ACCEPTANCE_AVAILABILITY_ONLY=str(not args.workspace_acceptance).lower(),
        ACCEPTANCE_WORKSPACE_CONSENT=str(args.workspace_acceptance).lower(),
        ACCEPTANCE_SUBJECTS=private["subject"],
        ACCEPTANCE_CALENDAR_ID=inventory["calendar"]["id"],
        ACCEPTANCE_GOOGLE_FOLDER=inventory["drive"]["id"],
        ACCEPTANCE_GMAIL_RECIPIENT=OWNER,
        OB_AUTH_DOMAIN=ISSUER,
        OB_AUTH_CLIENT_ID=private["clientId"],
        OB_AUTH_ENABLED="true",
        OB_AUTH_NITRO_ORIGIN="http://127.0.0.1:19493",
        REGISTRATION_ENABLED="true",
        ENCRYPTION_KEY=private["encryption"],
    )
    if args.workspace_acceptance:
        backend.update(
            ACCEPTANCE_GOOGLE_DOC=inventory["docs"]["id"],
            ACCEPTANCE_GOOGLE_SHEET=inventory["sheets"]["id"],
            ACCEPTANCE_GOOGLE_SHEET_TAB=str(inventory["sheets"]["sheetId"]),
            ACCEPTANCE_GOOGLE_SLIDES=inventory["slides"]["id"],
        )
    if args.tasks_acceptance:
        tasks = inventory.get("tasks", {})
        list_id = tasks.get("id", "") if isinstance(tasks, dict) else ""
        if not isinstance(list_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", list_id):
            raise SystemExit("Tasks acceptance requires the authorized list ID.")
        backend["ACCEPTANCE_GOOGLE_TASKS_LIST"] = list_id
    if args.meet_acceptance:
        backend["ACCEPTANCE_GOOGLE_MEET"] = "true"
    if args.gmail_thread_acceptance:
        gmail = inventory.get("gmailThread", {})
        expected = {"threadId", "messageId", "case", "subject"}
        if (
            not isinstance(gmail, dict)
            or not expected <= gmail.keys()
            or any(not isinstance(gmail[key], str) or not gmail[key] for key in expected)
            or not all(re.fullmatch(r"[A-Za-z0-9_-]{1,128}", gmail[key]) for key in ("threadId", "messageId"))
            or not re.fullmatch(r"LAB-[A-Za-z0-9-]{3,45}", gmail["case"])
        ):
            raise SystemExit("Gmail acceptance requires the synthetic thread and message inventory.")
        backend.update(
            ACCEPTANCE_GMAIL_THREAD_CONSENT="true",
            ACCEPTANCE_GMAIL_READONLY=str(args.gmail_readonly).lower(),
            ACCEPTANCE_GMAIL_MCP_DRAFT=str(args.gmail_mcp_draft).lower(),
            ACCEPTANCE_GMAIL_THREAD=gmail["threadId"],
            ACCEPTANCE_GMAIL_ANCHOR=gmail["messageId"],
            ACCEPTANCE_GMAIL_CASE=gmail["case"],
            ACCEPTANCE_GMAIL_SUBJECT=gmail["subject"],
        )
    web_file = state / "google-web.json"
    if web_file.exists():
        if web_file.stat().st_mode & 0o077:
            raise SystemExit("Google client file must be private")
        web = json.loads(web_file.read_text())["web"]
        if not {
            ISSUER + "/google/callback",
            APP + "/api/v1/oauth/calendar/callback",
        } <= set(web.get("redirect_uris", [])):
            raise SystemExit("Missing exact laboratory redirects")
        backend.update(
            GOOGLE_CLIENT_ID=web["client_id"], GOOGLE_CLIENT_SECRET=web["client_secret"]
        )
    subprocess.run(
        [sys.executable, "-m", "voz.admin", "init-db"],
        cwd=state,
        env=backend,
        check=True,
    )
    with sqlite3.connect(state / "studio.sqlite") as db:
        owner = db.execute(
            """select w.id from workspaces w join users u on w.owner_id=u.id
            join ob_auth_identities i on i.user_id=u.id where i.issuer=? and i.subject=? and lower(u.email)=?""",
            (ISSUER, private["subject"], OWNER),
        ).fetchone()
    if args.workspace_acceptance and not owner:
        raise SystemExit("Sign in to the existing lab first; Workspace mode requires a pinned owner.")
    if owner:
        backend["ACCEPTANCE_GOOGLE_WORKSPACE"] = owner[0]
    nitro = dict(
        env,
        NITRO_HOST="127.0.0.1",
        NITRO_PORT="19493",
        NUXT_OB_AUTH_DOMAIN=ISSUER,
        NUXT_OB_AUTH_CLIENT_ID=private["clientId"],
        NUXT_OB_AUTH_CLIENT_SECRET=private["secret"],
        NUXT_OB_AUTH_SESSION_KEY=private["sessionKey"],
        NUXT_OB_AUTH_APP_ORIGIN=APP,
        NUXT_OB_AUTH_ENABLED="true",
    )
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node is required")
    jobs = [
        (
            [
                node,
                str(HERE / "issuer.mjs"),
                str(state),
                str(args.ob_auth_package.resolve()),
            ],
            env,
        ),
        ([node, str(ROOT / "frontend/.output/server/index.mjs")], nitro),
        (
            [
                sys.executable,
                "-m",
                "uvicorn",
                "voz.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "19494",
                "--no-access-log",
            ],
            backend,
        ),
        ([node, str(HERE / "proxy.mjs")], env),
    ]
    services = []

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        for cmd, settings in jobs:
            services.append(subprocess.Popen(cmd, env=settings, cwd=state))
        while all(s.poll() is None for s in services):
            time.sleep(0.5)
        raise SystemExit("A laboratory service stopped.")
    except KeyboardInterrupt:
        pass
    finally:
        for s in services:
            if s.poll() is None:
                s.terminate()
        for s in services:
            s.wait(timeout=10)


if __name__ == "__main__":
    main()
