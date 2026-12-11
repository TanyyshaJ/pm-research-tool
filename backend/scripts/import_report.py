"""Load a hand-made research report (JSON) into a workspace as a finished run.

Used to review real reports in the app without API credits. New workspaces already get the
bundled samples when SAMPLE_REPORTS is on (the default with the demo model). Usage:

    cd backend
    python -m scripts.import_report app/sample_reports/voice-ai.json --email you@example.com
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from sqlalchemy import select

from app.db import init_db, session_scope
from app.models import Membership, User
from app.samples import import_report_data


def import_report(path: Path, email: str) -> str:
    data = json.loads(path.read_text())
    with session_scope() as s:
        user = s.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            raise SystemExit(f"No account for {email}. Sign up in the app first.")
        ws_id = s.scalar(select(Membership.workspace_id).where(Membership.user_id == user.id))
        return import_report_data(s, data, ws_id, user.id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    init_db()
    print("run id:", import_report(args.path, args.email))
