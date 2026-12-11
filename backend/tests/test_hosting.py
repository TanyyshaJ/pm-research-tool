"""Hosting behaviour: sample reports for new workspaces, runs executed inside the request."""

import dataclasses

from app.config import _database_url, _jwt_secret, settings
from tests.conftest import signup

BRIEF = {"industry": "Voice AI", "depth": "quick", "modules": ["market_research", "competitors"]}


def test_new_workspace_gets_sample_reports(client, monkeypatch):
    monkeypatch.setattr("app.api.auth.settings", dataclasses.replace(settings, sample_reports=True))
    headers = signup(client)
    runs = client.get("/api/runs", headers=headers).json()
    assert sorted(r["brief"]["industry"] for r in runs) == ["Test management platforms", "Voice AI"]
    assert all(r["status"] == "done" for r in runs)
    report = client.get(f"/api/runs/{runs[0]['id']}/report", headers=headers).json()
    summary = next(r for r in report["reports"] if r["module"] == "summary")
    assert len(summary["data"]["refs"]) == len(report["findings"]) > 50
    # Another workspace gets its own copy, not a view of the first.
    other = signup(client, email="other@example.com")
    assert {r["id"] for r in client.get("/api/runs", headers=other).json()}.isdisjoint({r["id"] for r in runs})


def test_run_in_request_finishes_before_responding(client, monkeypatch):
    monkeypatch.setattr("app.api.runs.settings", dataclasses.replace(settings, run_in_request=True))
    headers = signup(client)
    run = client.post("/api/runs", json={"brief": BRIEF, "checkpoint": True}, headers=headers).json()
    assert run["status"] == "awaiting_approval"
    names = [c["name"] for c in run["competitor_candidates"]][:2]
    run = client.post(f"/api/runs/{run['id']}/approve", json={"competitors": names}, headers=headers).json()
    assert run["status"] == "done"
    assert client.get(f"/api/runs/{run['id']}/report", headers=headers).status_code == 200


def test_hosted_postgres_urls_and_derived_secret(monkeypatch):
    monkeypatch.delenv("JWT_SECRET")
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@db.example.com/pmr?sslmode=require")
    assert _database_url() == "postgresql+psycopg://u:p@db.example.com/pmr?sslmode=require"
    secret = _jwt_secret()
    assert len(secret) == 64 and secret == _jwt_secret()
    monkeypatch.setenv("JWT_SECRET", "explicit-secret")
    assert _jwt_secret() == "explicit-secret"
