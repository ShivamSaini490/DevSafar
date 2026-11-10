import pytest
from httpx import AsyncClient

from tests.conftest import FakeEmailSender


async def _signup_and_login(client: AsyncClient, payload: dict[str, str]) -> None:
    assert (await client.post("/api/v1/auth/signup", json=payload)).status_code == 201
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    assert response.status_code == 200


def _csrf_headers(client: AsyncClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies["csrf_token"]}


@pytest.mark.asyncio
async def test_profile_name_password_and_verified_email_change(
    client: AsyncClient,
    valid_signup: dict[str, str],
    fake_email_sender: FakeEmailSender,
) -> None:
    await _signup_and_login(client, valid_signup)
    headers = _csrf_headers(client)

    renamed = await client.patch(
        "/api/v1/users/me", json={"name": "Updated Traveler"}, headers=headers
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Updated Traveler"

    direct_email = await client.patch(
        "/api/v1/users/me", json={"email": "bypass@example.com"}, headers=headers
    )
    assert direct_email.status_code == 422

    new_email = "updated@example.com"
    requested = await client.post(
        "/api/v1/users/me/email-change/request",
        json={"new_email": new_email, "current_password": valid_signup["password"]},
        headers=headers,
    )
    assert requested.status_code == 200, requested.text
    assert len(fake_email_sender.email_change_messages) == 1

    wrong = await client.post(
        "/api/v1/users/me/email-change/verify",
        json={"new_email": new_email, "code": "000000"},
        headers=headers,
    )
    assert wrong.status_code == 400
    verified = await client.post(
        "/api/v1/users/me/email-change/verify",
        json={
            "new_email": new_email,
            "code": fake_email_sender.latest_email_change_code(new_email),
        },
        headers=headers,
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["email"] == new_email

    changed_password = await client.post(
        "/api/v1/users/me/change-password",
        json={
            "current_password": valid_signup["password"],
            "new_password": "A-new-strong-password-99",
            "confirm_password": "A-new-strong-password-99",
        },
        headers=headers,
    )
    assert changed_password.status_code == 200, changed_password.text
    assert (await client.get("/api/v1/users/me")).status_code == 401


@pytest.mark.asyncio
async def test_current_password_can_be_verified_before_password_change(
    client: AsyncClient, valid_signup: dict[str, str]
) -> None:
    await _signup_and_login(client, valid_signup)
    headers = _csrf_headers(client)
    wrong = await client.post(
        "/api/v1/users/me/verify-password",
        json={"current_password": "wrong-password"},
        headers=headers,
    )
    assert wrong.status_code == 400
    verified = await client.post(
        "/api/v1/users/me/verify-password",
        json={"current_password": valid_signup["password"]},
        headers=headers,
    )
    assert verified.status_code == 200
    assert verified.json()["message"] == "Current password verified."


@pytest.mark.asyncio
async def test_email_change_requires_current_password_and_matching_email(
    client: AsyncClient,
    valid_signup: dict[str, str],
    fake_email_sender: FakeEmailSender,
) -> None:
    await _signup_and_login(client, valid_signup)
    headers = _csrf_headers(client)
    denied = await client.post(
        "/api/v1/users/me/email-change/request",
        json={"new_email": "new@example.com", "current_password": "wrong-password"},
        headers=headers,
    )
    assert denied.status_code == 400
    assert fake_email_sender.email_change_messages == []

    requested = await client.post(
        "/api/v1/users/me/email-change/request",
        json={
            "new_email": "new@example.com",
            "current_password": valid_signup["password"],
        },
        headers=headers,
    )
    assert requested.status_code == 200
    code = fake_email_sender.latest_email_change_code("new@example.com")
    mismatch = await client.post(
        "/api/v1/users/me/email-change/verify",
        json={"new_email": "other@example.com", "code": code},
        headers=headers,
    )
    assert mismatch.status_code == 400
    assert (await client.get("/api/v1/users/me")).json()["email"] == valid_signup["email"]
