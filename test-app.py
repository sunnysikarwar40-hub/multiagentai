import sqlite3

import pytest

from app import create_app


STRONG_PASSWORD = "TaskManager!Pass2026"


@pytest.fixture()
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "unit-test-secret-key-not-for-production",
        "DATABASE": str(tmp_path / "test.sqlite3"),
        "ENABLE_DEMO": True,
        "SESSION_COOKIE_SECURE": False,
    })


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf(client):
    response = client.get("/api/auth/csrf")
    assert response.status_code == 200
    return response.json["csrfToken"]


def register(client, email="owner@example.test", name="Test Owner", seed_demo=True):
    token = csrf(client)
    return client.post(
        "/api/auth/register",
        json={
            "displayName": name,
            "email": email,
            "password": STRONG_PASSWORD,
            "timeZone": "Asia/Kolkata",
            "seedDemo": seed_demo,
        },
        headers={"X-CSRF-Token": token},
    )


def test_register_login_bootstrap_and_password_hash(app, client):
    response = register(client)
    assert response.status_code == 201
    assert "user" in response.json
    assert "password" not in response.json

    bootstrap = client.get("/api/bootstrap")
    assert bootstrap.status_code == 200
    assert len(bootstrap.json["state"]["companies"]) == 3
    assert len(bootstrap.json["state"]["tasks"]) == 7
    assert len(bootstrap.json["state"]["notes"]) == 4

    conn = sqlite3.connect(app.config["DATABASE"])
    stored_hash = conn.execute("SELECT password_hash FROM users WHERE email = ?", ("owner@example.test",)).fetchone()[0]
    conn.close()
    assert stored_hash.startswith("scrypt:")
    assert STRONG_PASSWORD not in stored_hash

    token = bootstrap.json["csrfToken"]
    logout = client.post("/api/auth/logout", json={}, headers={"X-CSRF-Token": token})
    assert logout.status_code == 200
    assert client.get("/api/bootstrap").status_code == 401

    login = client.post(
        "/api/auth/login",
        json={"email": "owner@example.test", "password": STRONG_PASSWORD},
        headers={"X-CSRF-Token": logout.json["csrfToken"]},
    )
    assert login.status_code == 200
    assert client.get("/api/bootstrap").status_code == 200


def test_csrf_is_required_for_writes(client):
    assert register(client).status_code == 201
    missing_token = client.put("/api/workspace", json={"companies": [], "tasks": [], "notes": []})
    assert missing_token.status_code == 403
    assert missing_token.json["code"] == "csrf_failed"


def test_two_owner_accounts_are_isolated(client):
    first = register(client, "first@example.test", "First Owner")
    assert first.status_code == 201
    first_workspace = client.get("/api/bootstrap").json["state"]
    first_company_ids = {company["id"] for company in first_workspace["companies"]}

    second_client = client.application.test_client()
    second = register(second_client, "second@example.test", "Second Owner")
    assert second.status_code == 201
    second_workspace = second_client.get("/api/bootstrap").json["state"]
    second_company_ids = {company["id"] for company in second_workspace["companies"]}
    assert first_company_ids.isdisjoint(second_company_ids)

    # Attempt to inject another owner's company into this owner's snapshot.
    forged = dict(first_workspace)
    foreign_company = dict(second_workspace["companies"][0])
    foreign_company["name"] = "Foreign workspace with unique name"
    forged["companies"] = first_workspace["companies"] + [foreign_company]
    response = client.put(
        "/api/workspace",
        json=forged,
        headers={"X-CSRF-Token": first.json["csrfToken"]},
    )
    assert response.status_code == 400
    assert "another account" in response.json["error"]

    # The second account's data remains unaffected.
    assert len(second_client.get("/api/bootstrap").json["state"]["companies"]) == 3


def test_workspace_save_validation_and_note_conversion(client):
    register(client)
    payload = client.get("/api/bootstrap").json
    workspace = payload["state"]
    task = workspace["tasks"][0]
    task_id = task["id"]
    task["title"] = "Saved by the API"

    # Model the note conversion as a single submitted workspace transaction.
    note = workspace["notes"][0]
    linked_task = {
        "id": "task_linked_note_test",
        "companyId": note["companyId"],
        "title": "Follow up from note",
        "description": note["content"],
        "dueDate": None,
        "dueTime": None,
        "priority": "medium",
        "status": "todo",
        "pinned": False,
        "deleted": False,
        "sourceNoteId": note["id"],
    }
    note["convertedTaskId"] = linked_task["id"]
    note["convertedAt"] = "2026-12-16T00:00:00Z"
    workspace["tasks"].append(linked_task)
    saved = client.put(
        "/api/workspace",
        json=workspace,
        headers={"X-CSRF-Token": payload["csrfToken"]},
    )
    assert saved.status_code == 200
    updated = client.get("/api/bootstrap").json["state"]
    assert next(t for t in updated["tasks"] if t["id"] == task_id)["title"] == "Saved by the API"
    assert next(n for n in updated["notes"] if n["id"] == note["id"])["convertedTaskId"] == linked_task["id"]

    forged = updated.copy()
    forged["tasks"] = [dict(t) for t in updated["tasks"]]
    forged["tasks"][0]["companyId"] = {"not": "an id"}
    token = client.get("/api/bootstrap").json["csrfToken"]
    invalid = client.put("/api/workspace", json=forged, headers={"X-CSRF-Token": token})
    assert invalid.status_code == 400
    assert "must belong to a company" in invalid.json["error"]


def test_duplicate_registration_and_generic_bad_login(client):
    assert register(client).status_code == 201
    duplicate = register(client)
    assert duplicate.status_code == 409

    other = client.application.test_client()
    token = csrf(other)
    response = other.post(
        "/api/auth/login",
        json={"email": "owner@example.test", "password": "DefinitelyWrong!123"},
        headers={"X-CSRF-Token": token},
    )
    assert response.status_code == 401
    assert response.json["error"] == "Invalid email or password."
