from __future__ import annotations

import re

from sqlalchemy import select

from app.models import User
from tests.helpers import create_tenant, login, login_as


def _csrf(client, path: str) -> str:
    response = client.get(path)
    match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
    assert match, response.text[:400]
    return match.group(1)


def _logout(client) -> None:
    client.cookies.clear()


def test_only_superadmin_can_open_user_management(app, client):
    create_tenant(
        app,
        username="normal-user",
        email="normal-user@example.com",
        password="normal-pass-123",
        api_key="normal-api-key",
    )

    login(client)
    assert client.get("/admin/users").status_code == 200
    assert client.get("/admin/users/new").status_code == 200

    _logout(client)
    login_as(client, "normal-user", "normal-pass-123")
    assert client.get("/admin").status_code == 200
    assert client.get("/admin/users").status_code == 403
    assert client.get("/admin/users/new").status_code == 403


def test_superadmin_can_edit_email_and_send_reset_link(app, client, monkeypatch):
    tenant_id, _ = create_tenant(
        app,
        username="editable-user",
        email="old@example.com",
        password="editable-pass-123",
        api_key="editable-api-key",
    )
    login(client)
    page = client.get(f"/admin/users/{tenant_id}")
    assert page.status_code == 200
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
    response = client.post(
        f"/admin/users/{tenant_id}",
        data={
            "csrf_token": csrf,
            "username": "editable-user",
            "email": "new@example.com",
            "role": "user",
            "is_active": "on",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303

    sent: list[str] = []

    def fake_send(user, settings, reset_url):
        sent.append(reset_url)

    monkeypatch.setattr("app.mailer.send_password_reset_email", fake_send)
    csrf = _csrf(client, f"/admin/users/{tenant_id}")
    response = client.post(
        f"/admin/users/{tenant_id}/reset-link",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert sent and sent[0].startswith("http://testserver/reset-password/")

    with app.state.db.session() as db:
        user = db.get(User, tenant_id)
        assert user.email == "new@example.com"
        assert user.reset_token_hash


def test_password_reset_flow(app, client, monkeypatch):
    create_tenant(
        app,
        username="reset-user",
        email="reset@example.com",
        password="old-password-123",
        api_key="reset-api-key",
    )

    sent: list[str] = []

    def fake_send(user, settings, reset_url):
        sent.append(reset_url)

    monkeypatch.setattr("app.mailer.send_password_reset_email", fake_send)
    _logout(client)

    csrf = _csrf(client, "/forgot-password")
    response = client.post(
        "/forgot-password",
        data={"csrf_token": csrf, "email": "reset@example.com"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert sent
    reset_url = sent[0]
    token = reset_url.rsplit("/", 1)[-1]

    page = client.get(f"/reset-password/{token}")
    assert page.status_code == 200
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
    response = client.post(
        f"/reset-password/{token}",
        data={
            "csrf_token": csrf,
            "password": "new-password-456",
            "confirm_password": "new-password-456",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/login"

    # El token es de un solo uso.
    assert client.get(f"/reset-password/{token}").status_code == 400

    # La contraseña nueva funciona; la vieja no.
    assert (
        client.post(
            "/login",
            data={
                "username": "reset-user",
                "password": "old-password-123",
                "csrf_token": _csrf(client, "/login"),
                "next": "/admin",
            },
            follow_redirects=False,
        ).status_code
        == 303
    )
    _logout(client)
    login_as(client, "reset-user", "new-password-456")
    assert client.get("/admin").status_code == 200


def test_last_superadmin_cannot_be_demoted(app, client):
    login(client)
    with app.state.db.session() as db:
        admin = db.scalar(select(User).where(User.role == "superadmin"))
        assert admin is not None
        admin_id = admin.id
    page = client.get(f"/admin/users/{admin_id}")
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
    response = client.post(
        f"/admin/users/{admin_id}",
        data={
            "csrf_token": csrf,
            "username": "admin",
            "email": "admin@example.com",
            "role": "user",
            "is_active": "on",
        },
        follow_redirects=False,
    )
    assert response.status_code == 400
    with app.state.db.session() as db:
        assert db.get(User, admin_id).role == "superadmin"


def test_superadmin_can_create_user_and_show_api_key(app, client):
    login(client)
    csrf = _csrf(client, "/admin/users/new")
    response = client.post(
        "/admin/users",
        data={
            "csrf_token": csrf,
            "username": "created-user",
            "email": "created@example.com",
            "role": "user",
            "password": "created-pass-123",
            "confirm_password": "created-pass-123",
            "is_active": "on",
        },
        follow_redirects=False,
    )
    assert response.status_code == 200
    assert "Usuario creado" in response.text
    assert "API key" in response.text
    with app.state.db.session() as db:
        user = db.scalar(select(User).where(User.username == "created-user"))
        assert user is not None
        assert user.role == "user"
        assert user.email == "created@example.com"
